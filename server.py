"""
STUMAT — Full-Stack Tornado Backend Server
Serves the REST API, authenticated file storage (upload/preview/download),
and the responsive SPA frontend from ./public.

Run with:
    python server.py
"""

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import smtplib
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import tornado.ioloop
import tornado.web
from tornado.httpserver import HTTPServer

from db import (
    BASE_DIR,
    UPLOAD_DIR,
    create_notification,
    get_conn,
    init_db,
    log_activity,
    new_id,
    row_to_dict,
    rows_to_list,
    utc_now,
)

# ---------------------------------------------------------------------------
# Environment loader (no external dependency required)
# ---------------------------------------------------------------------------
def load_dotenv_file():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


load_dotenv_file()

PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "127.0.0.1")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "7"))
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "25"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
UPLOAD_RATE_LIMIT = int(os.environ.get("UPLOAD_RATE_LIMIT_PER_HOUR", "15"))
APP_BASE_URL = os.environ.get("APP_BASE_URL", f"http://{HOST}:{PORT}").rstrip("/")
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", "no-reply@onedaybatters.edu").strip()
SESSION_COOKIE = "odb_session"

PUBLIC_DIR = BASE_DIR / "public"
ph = PasswordHasher()

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

ALLOWED_BRANCHES = [
    "CSE",
    "ECE",
    "EEE",
    "Mechanical Engineering",
    "Civil Engineering",
    "Information Technology",
    "AI & ML",
    "Data Science",
    "Other",
]

ALLOWED_YEARS = ["1st Year", "2nd Year", "3rd Year", "4th Year", "Other"]
ALLOWED_UNITS = ["Unit 1", "Unit 2", "Unit 3", "Unit 4", "Unit 5", "All Units", "Other"]
ALLOWED_TYPES = [
    "Class Notes",
    "Important Questions",
    "Previous Question Papers",
    "Assignments",
    "Laboratory Materials",
    "PPT Presentations",
    "Reference Books (authorised)",
    "Study Guides",
    "Other",
]

AVATAR_COLORS = [
    "#dc2626", "#991b1b", "#b91c1c", "#e11d48", "#be123c",
    "#27272a", "#3f3f46", "#7f1d1d", "#ef4444", "#18181b",
]

# Simple in-memory sliding-window rate limiter
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(key: str, limit: int, window_seconds: int = 3600) -> bool:
    now = time.time()
    bucket = [t for t in _rate_buckets[key] if now - t < window_seconds]
    if len(bucket) >= limit:
        _rate_buckets[key] = bucket
        return False
    bucket.append(now)
    _rate_buckets[key] = bucket
    return True


def hash_token(raw_token: str) -> str:
    return hmac.new(SECRET_KEY.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or ""))


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name or "document"))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:160] or "document"


def validate_file_magic(ext: str, content: bytes) -> bool:
    if not content:
        return False
    if ext == ".pdf":
        return content.startswith(b"%PDF-") or b"%PDF-" in content[:1024]
    if ext in (".docx", ".pptx"):
        return content.startswith(b"PK\x03\x04") or content.startswith(b"PK\x05\x06")
    if ext in (".doc", ".ppt"):
        # Legacy OLE2 compound binary signature
        return content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    return False


def send_email_if_configured(to_email: str, subject: str, body_text: str) -> bool:
    if not SMTP_HOST:
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM
        msg["To"] = to_email
        msg.set_content(body_text)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            if SMTP_USER and SMTP_PASSWORD:
                server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:
        print(f"[WARN] Failed to send email to {to_email}: {exc}")
        return False


def safe_user_dict(user_row: dict, conn) -> dict:
    admin_row = conn.execute(
        "SELECT role FROM admin_roles WHERE user_id = ?", (user_row["id"],)
    ).fetchone()
    unread_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
        (user_row["id"],),
    ).fetchone()
    return {
        "id": user_row["id"],
        "full_name": user_row["full_name"],
        "email": user_row["email"],
        "college_name": user_row["college_name"],
        "branch": user_row["branch"],
        "year_of_study": user_row["year_of_study"],
        "bio": user_row["bio"],
        "favorite_subjects": user_row["favorite_subjects"],
        "avatar_color": user_row["avatar_color"],
        "email_verified": bool(user_row["email_verified"]),
        "is_active": bool(user_row["is_active"]),
        "notify_downloads": bool(user_row["notify_downloads"]),
        "notify_new_materials": bool(user_row["notify_new_materials"]),
        "created_at": user_row["created_at"],
        "is_admin": admin_row is not None,
        "admin_role": admin_row["role"] if admin_row else None,
        "unread_notifications": unread_row["cnt"] if unread_row else 0,
    }


def enrich_material(row: dict, conn, current_user_id: Optional[str] = None) -> dict:
    mat = dict(row)
    # Never leak file_path internals unnecessarily — keep safe filename & URLs
    mat.pop("file_path", None)
    r_row = conn.execute(
        "SELECT ROUND(AVG(score), 1) AS avg_rating, COUNT(*) AS rating_count FROM ratings WHERE material_id = ?",
        (mat["id"],),
    ).fetchone()
    mat["avg_rating"] = float(r_row["avg_rating"]) if r_row and r_row["avg_rating"] is not None else 0.0
    mat["rating_count"] = int(r_row["rating_count"]) if r_row else 0

    c_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM comments WHERE material_id = ?", (mat["id"],)
    ).fetchone()
    mat["comment_count"] = int(c_row["cnt"]) if c_row else 0

    u_row = conn.execute(
        "SELECT avatar_color FROM profiles WHERE id = ?", (mat["user_id"],)
    ).fetchone()
    mat["contributor_color"] = u_row["avatar_color"] if u_row else "#4f46e5"

    if current_user_id:
        bm = conn.execute(
            "SELECT 1 FROM bookmarks WHERE user_id = ? AND material_id = ?",
            (current_user_id, mat["id"]),
        ).fetchone()
        mat["is_bookmarked"] = bm is not None
    else:
        mat["is_bookmarked"] = False

    ext = Path(mat.get("file_name") or "").suffix.lower()
    mat["file_ext"] = ext.lstrip(".").upper() or "FILE"
    mat["can_preview"] = ext == ".pdf"
    mat["download_url"] = f"/api/materials/{mat['id']}/download"
    mat["preview_url"] = f"/api/materials/{mat['id']}/preview" if ext == ".pdf" else ""
    return mat


def ensure_college_record(conn, college_name: str):
    name = (college_name or "").strip()
    if not name:
        return
    exists = conn.execute(
        "SELECT id FROM colleges WHERE LOWER(name) = LOWER(?)", (name,)
    ).fetchone()
    if not exists:
        code = "".join(w[0] for w in re.findall(r"[A-Za-z]+", name)[:4]).upper()
        conn.execute(
            "INSERT OR IGNORE INTO colleges (id, name, code, city, state, is_active, created_at) VALUES (?, ?, ?, '', '', 1, ?)",
            (new_id(), name, code, utc_now()),
        )


def resolve_user_from_request(handler: tornado.web.RequestHandler) -> Optional[dict]:
    token = handler.get_cookie(SESSION_COOKIE)
    if not token:
        auth_header = handler.request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not token:
        return None
    token_h = hash_token(token)
    conn = get_conn()
    try:
        sess = conn.execute(
            "SELECT user_id, expires_at FROM auth_sessions WHERE token_hash = ?", (token_h,)
        ).fetchone()
        if not sess:
            return None
        if sess["expires_at"] < utc_now():
            conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_h,))
            conn.commit()
            return None
        user = conn.execute(
            "SELECT * FROM profiles WHERE id = ?", (sess["user_id"],)
        ).fetchone()
        if not user or not user["is_active"]:
            return None
        return safe_user_dict(dict(user), conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Base Handler
# ---------------------------------------------------------------------------
class BaseAPIHandler(tornado.web.RequestHandler):
    def set_default_headers(self):
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("X-Frame-Options", "SAMEORIGIN")
        self.set_header("Referrer-Policy", "strict-origin-when-cross-origin")

    def get_json_body(self) -> dict:
        if not self.request.body:
            return {}
        try:
            data = json.loads(self.request.body.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def send_json(self, payload: Any, status: int = 200):
        self.set_status(status)
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.finish(json.dumps(payload, default=str))

    def send_error_json(self, message: str, status: int = 400):
        self.send_json({"error": message}, status=status)

    def current_user_dict(self) -> Optional[dict]:
        if not hasattr(self, "_cached_user"):
            self._cached_user = resolve_user_from_request(self)
        return self._cached_user

    def require_auth(self) -> Optional[dict]:
        user = self.current_user_dict()
        if not user:
            self.send_error_json("Please sign in to continue.", 401)
            return None
        return user

    def require_admin(self) -> Optional[dict]:
        user = self.require_auth()
        if not user:
            return None
        if not user.get("is_admin"):
            self.send_error_json("Administrator privileges are required.", 403)
            return None
        return user

    def create_session(self, conn, user_id: str) -> str:
        raw_token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        ua = self.request.headers.get("User-Agent", "")[:250]
        ip = self.request.remote_ip or ""
        conn.execute(
            """
            INSERT INTO auth_sessions (token_hash, user_id, user_agent, ip_address, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (hash_token(raw_token), user_id, ua, ip, expires, utc_now()),
        )
        self.set_cookie(
            SESSION_COOKIE,
            raw_token,
            expires_days=SESSION_DAYS,
            httponly=True,
            samesite="Lax",
            path="/",
            secure=self.request.protocol == "https",
        )
        return raw_token


# ---------------------------------------------------------------------------
# Public Config, Stats & Home
# ---------------------------------------------------------------------------
class IntroSoundHandler(BaseAPIHandler):
    def get(self):
        audio_dir = PUBLIC_DIR / "assets" / "audio"
        if audio_dir.exists():
            # Prefer intro.* first, then any supported audio file dropped into assets/audio/
            preferred = ["intro.mp3", "intro.wav", "intro.ogg", "intro.m4a"]
            for name in preferred:
                if (audio_dir / name).is_file():
                    return self.send_json({"url": f"/assets/audio/{name}", "filename": name})
            for f in sorted(audio_dir.iterdir()):
                if f.is_file() and f.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a", ".webm"):
                    return self.send_json({"url": f"/assets/audio/{f.name}", "filename": f.name})
        self.send_json({"url": None, "filename": None})


class PublicConfigHandler(BaseAPIHandler):
    def get(self):
        self.send_json({
            "app_name": "STUMAT",
            "tagline": "Learn Together. Share Knowledge. Grow Together.",
            "max_upload_mb": MAX_UPLOAD_MB,
            "allowed_extensions": sorted(ALLOWED_EXTENSIONS.keys()),
            "smtp_configured": bool(SMTP_HOST),
            "supabase_configured": bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_ANON_KEY")),
            "branches": ALLOWED_BRANCHES,
            "years": ALLOWED_YEARS,
            "units": ALLOWED_UNITS,
            "material_types": ALLOWED_TYPES,
            "current_year": datetime.now().year,
        })


class StatsHandler(BaseAPIHandler):
    def get(self):
        conn = get_conn()
        try:
            students = conn.execute("SELECT COUNT(*) AS c FROM profiles WHERE is_active = 1").fetchone()["c"]
            approved = conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'approved'").fetchone()["c"]
            pending = conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'pending'").fetchone()["c"]
            colleges = conn.execute("SELECT COUNT(*) AS c FROM colleges WHERE is_active = 1").fetchone()["c"]
            departments = conn.execute("SELECT COUNT(*) AS c FROM departments WHERE is_active = 1").fetchone()["c"]
            downloads = conn.execute("SELECT COUNT(*) AS c FROM downloads").fetchone()["c"]
            # Use total download_count sum if higher (covers seeded historical downloads cleanly from DB)
            dl_sum = conn.execute("SELECT COALESCE(SUM(download_count), 0) AS s FROM materials WHERE approval_status = 'approved'").fetchone()["s"]
            self.send_json({
                "total_students": students,
                "total_materials": approved,
                "pending_materials": pending,
                "total_colleges": colleges,
                "total_departments": departments,
                "total_downloads": max(downloads, dl_sum),
            })
        finally:
            conn.close()


class CatalogHandler(BaseAPIHandler):
    def get(self):
        conn = get_conn()
        try:
            colleges = rows_to_list(conn.execute("SELECT * FROM colleges WHERE is_active = 1 ORDER BY name").fetchall())
            departments = rows_to_list(conn.execute("SELECT * FROM departments WHERE is_active = 1 ORDER BY name").fetchall())
            subjects = rows_to_list(conn.execute("SELECT * FROM subjects WHERE is_active = 1 ORDER BY name").fetchall())
            years_rows = conn.execute(
                "SELECT DISTINCT upload_year FROM materials WHERE approval_status = 'approved' ORDER BY upload_year DESC"
            ).fetchall()
            upload_years = [r["upload_year"] for r in years_rows]
            cur_y = datetime.now().year
            if cur_y not in upload_years:
                upload_years.insert(0, cur_y)
            self.send_json({
                "colleges": colleges,
                "departments": departments,
                "subjects": subjects,
                "upload_years": upload_years,
                "branches": ALLOWED_BRANCHES,
                "years": ALLOWED_YEARS,
                "units": ALLOWED_UNITS,
                "material_types": ALLOWED_TYPES,
            })
        finally:
            conn.close()


class HomeHandler(BaseAPIHandler):
    def get(self):
        user = self.current_user_dict()
        uid = user["id"] if user else None
        conn = get_conn()
        try:
            students = conn.execute("SELECT COUNT(*) AS c FROM profiles WHERE is_active = 1").fetchone()["c"]
            approved = conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'approved'").fetchone()["c"]
            colleges = conn.execute("SELECT COUNT(*) AS c FROM colleges WHERE is_active = 1").fetchone()["c"]
            dl_sum = conn.execute("SELECT COALESCE(SUM(download_count), 0) AS s FROM materials WHERE approval_status = 'approved'").fetchone()["s"]
            dl_rows = conn.execute("SELECT COUNT(*) AS c FROM downloads").fetchone()["c"]

            recent_rows = conn.execute(
                "SELECT * FROM materials WHERE approval_status = 'approved' ORDER BY created_at DESC LIMIT 6"
            ).fetchall()
            recent = [enrich_material(dict(r), conn, uid) for r in recent_rows]

            top_dl_rows = conn.execute(
                "SELECT * FROM materials WHERE approval_status = 'approved' ORDER BY download_count DESC, created_at DESC LIMIT 6"
            ).fetchall()
            most_downloaded = [enrich_material(dict(r), conn, uid) for r in top_dl_rows]

            popular_subjects = rows_to_list(conn.execute(
                """
                SELECT subject_name, branch, COUNT(*) AS material_count, COALESCE(SUM(download_count), 0) AS total_downloads
                FROM materials
                WHERE approval_status = 'approved'
                GROUP BY subject_name, branch
                ORDER BY total_downloads DESC, material_count DESC
                LIMIT 8
                """
            ).fetchall())

            dept_rows = rows_to_list(conn.execute(
                """
                SELECT d.name, d.code, d.description,
                       (SELECT COUNT(*) FROM materials m WHERE m.approval_status = 'approved' AND m.branch = d.name) AS material_count
                FROM departments d
                WHERE d.is_active = 1
                ORDER BY material_count DESC, d.name ASC
                """
            ).fetchall())

            top_contributors = rows_to_list(conn.execute(
                """
                SELECT p.id, p.full_name, p.college_name, p.branch, p.year_of_study, p.avatar_color,
                       COUNT(m.id) AS upload_count,
                       COALESCE(SUM(m.download_count), 0) AS total_downloads
                FROM profiles p
                JOIN materials m ON m.user_id = p.id AND m.approval_status = 'approved'
                WHERE p.is_active = 1
                GROUP BY p.id
                ORDER BY upload_count DESC, total_downloads DESC
                LIMIT 5
                """
            ).fetchall())

            self.send_json({
                "stats": {
                    "total_students": students,
                    "total_materials": approved,
                    "total_colleges": colleges,
                    "total_downloads": max(dl_sum, dl_rows),
                },
                "recent_materials": recent,
                "most_downloaded": most_downloaded,
                "popular_subjects": popular_subjects,
                "departments": dept_rows,
                "top_contributors": top_contributors,
            })
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Auth Handlers
# ---------------------------------------------------------------------------
class RegisterHandler(BaseAPIHandler):
    def post(self):
        ip = self.request.remote_ip or "local"
        if not check_rate_limit(f"reg:{ip}", 20, 3600):
            return self.send_error_json("Too many registration attempts. Please try again later.", 429)

        data = self.get_json_body()
        full_name = (data.get("full_name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        confirm = data.get("confirm_password") or ""
        college_name = (data.get("college_name") or "").strip()
        branch = (data.get("branch") or "Other").strip()
        year_of_study = (data.get("year_of_study") or "1st Year").strip()

        if len(full_name) < 2:
            return self.send_error_json("Please enter your full name (at least 2 characters).")
        if not is_valid_email(email):
            return self.send_error_json("Please enter a valid email address.")
        if len(password) < 8:
            return self.send_error_json("Password must be at least 8 characters long.")
        if password != confirm:
            return self.send_error_json("Passwords do not match.")
        if len(college_name) < 2:
            return self.send_error_json("Please enter your college or university name.")
        if branch not in ALLOWED_BRANCHES:
            branch = "Other"
        if year_of_study not in ALLOWED_YEARS:
            year_of_study = "Other"

        conn = get_conn()
        try:
            existing = conn.execute("SELECT id FROM profiles WHERE LOWER(email) = ?", (email,)).fetchone()
            if existing:
                return self.send_error_json("An account with this email already exists.", 409)

            uid = new_id()
            now = utc_now()
            color = AVATAR_COLORS[sum(ord(c) for c in email) % len(AVATAR_COLORS)]
            pw_hash = ph.hash(password)

            conn.execute(
                """
                INSERT INTO profiles
                    (id, full_name, email, password_hash, college_name, branch, year_of_study,
                     avatar_color, email_verified, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
                """,
                (uid, full_name, email, pw_hash, college_name, branch, year_of_study, color, now, now),
            )
            ensure_college_record(conn, college_name)

            # Create email verification token
            raw_token = secrets.token_urlsafe(24)
            expires = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(timespec="seconds")
            conn.execute(
                """
                INSERT INTO auth_tokens (token_hash, user_id, purpose, expires_at, created_at)
                VALUES (?, ?, 'email_verify', ?, ?)
                """,
                (hash_token(raw_token), uid, expires, now),
            )

            create_notification(
                conn,
                uid,
                "welcome",
                "Welcome to STUMAT!",
                "Your student account is ready. Verify your email, explore notes, and share materials to help fellow students.",
                "#/dashboard",
            )
            log_activity(conn, uid, full_name, "register", "user", uid, f"{full_name} joined from {college_name} ({branch})")

            # Start session immediately so student can verify smoothly and use the platform
            self.create_session(conn, uid)
            user_row = conn.execute("SELECT * FROM profiles WHERE id = ?", (uid,)).fetchone()
            user_safe = safe_user_dict(dict(user_row), conn)
            conn.commit()

            verify_url = f"{APP_BASE_URL}/#/verify-email?token={raw_token}"
            sent = send_email_if_configured(
                email,
                "Verify your STUMAT email",
                f"Hi {full_name},\n\nClick the link below to verify your email address:\n{verify_url}\n\nThis link expires in 24 hours.",
            )

            resp: dict[str, Any] = {
                "message": "Account created! Please verify your email address.",
                "user": user_safe,
                "email_sent": sent,
            }
            if not sent:
                resp["dev_verification_link"] = f"#/verify-email?token={raw_token}"
            self.send_json(resp, status=201)
        finally:
            conn.close()


class VerifyEmailHandler(BaseAPIHandler):
    def post(self):
        data = self.get_json_body()
        raw_token = (data.get("token") or "").strip()
        if not raw_token:
            return self.send_error_json("Verification token is required.")

        token_h = hash_token(raw_token)
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM auth_tokens WHERE token_hash = ? AND purpose = 'email_verify'",
                (token_h,),
            ).fetchone()
            if not row:
                return self.send_error_json("Invalid verification link.", 400)
            if row["used_at"]:
                return self.send_json({"message": "Email is already verified."})
            if row["expires_at"] < utc_now():
                return self.send_error_json("Verification link has expired. Please request a new one.", 400)

            now = utc_now()
            conn.execute("UPDATE profiles SET email_verified = 1, updated_at = ? WHERE id = ?", (now, row["user_id"]))
            conn.execute("UPDATE auth_tokens SET used_at = ? WHERE token_hash = ?", (now, token_h))
            user_row = conn.execute("SELECT * FROM profiles WHERE id = ?", (row["user_id"],)).fetchone()
            create_notification(
                conn,
                row["user_id"],
                "success",
                "Email Verified",
                "Your email address has been verified successfully.",
                "#/profile",
            )
            conn.commit()
            user_safe = safe_user_dict(dict(user_row), conn) if user_row else None
            self.send_json({"message": "Email verified successfully!", "user": user_safe})
        finally:
            conn.close()


class ResendVerificationHandler(BaseAPIHandler):
    def post(self):
        user = self.require_auth()
        if not user:
            return
        if user["email_verified"]:
            return self.send_json({"message": "Your email is already verified."})
        if not check_rate_limit(f"verify:{user['id']}", 5, 3600):
            return self.send_error_json("Too many verification requests. Please wait a bit.", 429)

        conn = get_conn()
        try:
            raw_token = secrets.token_urlsafe(24)
            expires = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO auth_tokens (token_hash, user_id, purpose, expires_at, created_at) VALUES (?, ?, 'email_verify', ?, ?)",
                (hash_token(raw_token), user["id"], expires, utc_now()),
            )
            conn.commit()
        finally:
            conn.close()

        verify_url = f"{APP_BASE_URL}/#/verify-email?token={raw_token}"
        sent = send_email_if_configured(
            user["email"],
            "Verify your One_-day-_Batters email",
            f"Hi {user['full_name']},\n\nClick the link below to verify your email:\n{verify_url}",
        )
        resp: dict[str, Any] = {
            "message": "Verification email sent." if sent else "Verification link generated (SMTP not configured — local mode).",
            "email_sent": sent,
        }
        if not sent:
            resp["dev_verification_link"] = f"#/verify-email?token={raw_token}"
        self.send_json(resp)


class LoginHandler(BaseAPIHandler):
    def post(self):
        ip = self.request.remote_ip or "local"
        if not check_rate_limit(f"login:{ip}", 40, 900):
            return self.send_error_json("Too many login attempts. Please wait a few minutes.", 429)

        data = self.get_json_body()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not email or not password:
            return self.send_error_json("Email and password are required.")

        conn = get_conn()
        try:
            user = conn.execute("SELECT * FROM profiles WHERE LOWER(email) = ?", (email,)).fetchone()
            if not user:
                return self.send_error_json("Invalid email or password.", 401)
            try:
                ph.verify(user["password_hash"], password)
            except (VerifyMismatchError, InvalidHashError):
                return self.send_error_json("Invalid email or password.", 401)
            if not user["is_active"]:
                return self.send_error_json("Your account has been suspended. Please contact an administrator.", 403)

            if ph.check_needs_rehash(user["password_hash"]):
                conn.execute("UPDATE profiles SET password_hash = ? WHERE id = ?", (ph.hash(password), user["id"]))

            self.create_session(conn, user["id"])
            user_safe = safe_user_dict(dict(user), conn)
            conn.commit()
            self.send_json({"message": f"Welcome back, {user['full_name']}!", "user": user_safe})
        finally:
            conn.close()


class LogoutHandler(BaseAPIHandler):
    def post(self):
        token = self.get_cookie(SESSION_COOKIE)
        if token:
            conn = get_conn()
            try:
                conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (hash_token(token),))
                conn.commit()
            finally:
                conn.close()
        self.clear_cookie(SESSION_COOKIE, path="/")
        self.send_json({"message": "Logged out successfully."})


class ForgotPasswordHandler(BaseAPIHandler):
    def post(self):
        data = self.get_json_body()
        email = (data.get("email") or "").strip().lower()
        if not is_valid_email(email):
            return self.send_error_json("Please enter a valid email address.")
        if not check_rate_limit(f"fp:{email}", 5, 3600):
            return self.send_error_json("Too many reset requests. Please try again later.", 429)

        conn = get_conn()
        try:
            user = conn.execute("SELECT id, full_name, email FROM profiles WHERE LOWER(email) = ?", (email,)).fetchone()
            resp: dict[str, Any] = {
                "message": "If an account exists for that email, a password reset link has been generated."
            }
            if user:
                raw_token = secrets.token_urlsafe(24)
                expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds")
                conn.execute(
                    "INSERT INTO auth_tokens (token_hash, user_id, purpose, expires_at, created_at) VALUES (?, ?, 'password_reset', ?, ?)",
                    (hash_token(raw_token), user["id"], expires, utc_now()),
                )
                conn.commit()
                reset_url = f"{APP_BASE_URL}/#/reset-password?token={raw_token}"
                sent = send_email_if_configured(
                    user["email"],
                    "Reset your STUMAT password",
                    f"Hi {user['full_name']},\n\nClick the link below to reset your password:\n{reset_url}\n\nThis link expires in 1 hour.",
                )
                if not sent:
                    resp["dev_reset_link"] = f"#/reset-password?token={raw_token}"
                    resp["email_sent"] = False
                else:
                    resp["email_sent"] = True
            self.send_json(resp)
        finally:
            conn.close()


class ResetPasswordHandler(BaseAPIHandler):
    def post(self):
        data = self.get_json_body()
        raw_token = (data.get("token") or "").strip()
        password = data.get("password") or ""
        confirm = data.get("confirm_password") or ""
        if not raw_token:
            return self.send_error_json("Reset token is required.")
        if len(password) < 8:
            return self.send_error_json("New password must be at least 8 characters.")
        if password != confirm:
            return self.send_error_json("Passwords do not match.")

        token_h = hash_token(raw_token)
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM auth_tokens WHERE token_hash = ? AND purpose = 'password_reset'",
                (token_h,),
            ).fetchone()
            if not row or row["used_at"] or row["expires_at"] < utc_now():
                return self.send_error_json("Invalid or expired password reset link.", 400)

            now = utc_now()
            conn.execute("UPDATE profiles SET password_hash = ?, updated_at = ? WHERE id = ?", (ph.hash(password), now, row["user_id"]))
            conn.execute("UPDATE auth_tokens SET used_at = ? WHERE token_hash = ?", (now, token_h))
            conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (row["user_id"],))
            conn.commit()
            self.send_json({"message": "Password reset successfully! Please sign in with your new password."})
        finally:
            conn.close()


class MeHandler(BaseAPIHandler):
    def get(self):
        user = self.current_user_dict()
        if not user:
            return self.send_json({"user": None})
        self.send_json({"user": user})


class ProfileHandler(BaseAPIHandler):
    def put(self):
        user = self.require_auth()
        if not user:
            return
        data = self.get_json_body()
        full_name = (data.get("full_name") or user["full_name"]).strip()
        college_name = (data.get("college_name") or user["college_name"]).strip()
        branch = (data.get("branch") or user["branch"]).strip()
        year_of_study = (data.get("year_of_study") or user["year_of_study"]).strip()
        bio = (data.get("bio") if "bio" in data else user["bio"]).strip()[:400]
        favorite_subjects = (data.get("favorite_subjects") if "favorite_subjects" in data else user["favorite_subjects"]).strip()[:300]
        notify_downloads = 1 if data.get("notify_downloads", user["notify_downloads"]) else 0
        notify_new_materials = 1 if data.get("notify_new_materials", user["notify_new_materials"]) else 0

        if len(full_name) < 2:
            return self.send_error_json("Full name must be at least 2 characters.")
        if branch not in ALLOWED_BRANCHES:
            branch = "Other"
        if year_of_study not in ALLOWED_YEARS:
            year_of_study = "Other"

        conn = get_conn()
        try:
            conn.execute(
                """
                UPDATE profiles
                SET full_name = ?, college_name = ?, branch = ?, year_of_study = ?,
                    bio = ?, favorite_subjects = ?, notify_downloads = ?, notify_new_materials = ?, updated_at = ?
                WHERE id = ?
                """,
                (full_name, college_name, branch, year_of_study, bio, favorite_subjects, notify_downloads, notify_new_materials, utc_now(), user["id"]),
            )
            ensure_college_record(conn, college_name)
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user["id"],)).fetchone()
            conn.commit()
            self.send_json({"message": "Profile updated successfully.", "user": safe_user_dict(dict(row), conn)})
        finally:
            conn.close()


class ProfilePasswordHandler(BaseAPIHandler):
    def put(self):
        user = self.require_auth()
        if not user:
            return
        data = self.get_json_body()
        current_pw = data.get("current_password") or ""
        new_pw = data.get("new_password") or ""
        confirm_pw = data.get("confirm_password") or ""
        if len(new_pw) < 8:
            return self.send_error_json("New password must be at least 8 characters.")
        if new_pw != confirm_pw:
            return self.send_error_json("New passwords do not match.")

        conn = get_conn()
        try:
            row = conn.execute("SELECT password_hash FROM profiles WHERE id = ?", (user["id"],)).fetchone()
            try:
                ph.verify(row["password_hash"], current_pw)
            except (VerifyMismatchError, InvalidHashError):
                return self.send_error_json("Current password is incorrect.", 400)
            conn.execute("UPDATE profiles SET password_hash = ?, updated_at = ? WHERE id = ?", (ph.hash(new_pw), utc_now(), user["id"]))
            conn.commit()
            self.send_json({"message": "Password changed successfully."})
        finally:
            conn.close()


class ProfileHistoryHandler(BaseAPIHandler):
    def get(self):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            dl_rows = conn.execute(
                """
                SELECT m.*, d.created_at AS downloaded_at
                FROM downloads d
                JOIN materials m ON m.id = d.material_id
                WHERE d.user_id = ?
                ORDER BY d.created_at DESC
                LIMIT 25
                """,
                (user["id"],),
            ).fetchall()
            downloads = [enrich_material(dict(r), conn, user["id"]) for r in dl_rows]

            view_rows = conn.execute(
                """
                SELECT m.*, v.viewed_at
                FROM user_views v
                JOIN materials m ON m.id = v.material_id
                WHERE v.user_id = ? AND (m.approval_status = 'approved' OR m.user_id = ?)
                ORDER BY v.viewed_at DESC
                LIMIT 12
                """,
                (user["id"], user["id"]),
            ).fetchall()
            recently_viewed = [enrich_material(dict(r), conn, user["id"]) for r in view_rows]

            self.send_json({"downloads": downloads, "recently_viewed": recently_viewed})
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Student Dashboard
# ---------------------------------------------------------------------------
class DashboardHandler(BaseAPIHandler):
    def get(self):
        user = self.require_auth()
        if not user:
            return
        uid = user["id"]
        conn = get_conn()
        try:
            stats_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_uploads,
                    COALESCE(SUM(CASE WHEN approval_status = 'approved' THEN 1 ELSE 0 END), 0) AS approved_uploads,
                    COALESCE(SUM(CASE WHEN approval_status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_uploads,
                    COALESCE(SUM(CASE WHEN approval_status = 'rejected' THEN 1 ELSE 0 END), 0) AS rejected_uploads,
                    COALESCE(SUM(download_count), 0) AS total_downloads
                FROM materials
                WHERE user_id = ?
                """,
                (uid,),
            ).fetchone()
            bm_count = conn.execute("SELECT COUNT(*) AS c FROM bookmarks WHERE user_id = ?", (uid,)).fetchone()["c"]
            unread_count = conn.execute("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0", (uid,)).fetchone()["c"]

            recent_rows = conn.execute(
                "SELECT * FROM materials WHERE approval_status = 'approved' ORDER BY created_at DESC LIMIT 6"
            ).fetchall()
            recent_materials = [enrich_material(dict(r), conn, uid) for r in recent_rows]

            my_rows = conn.execute(
                "SELECT * FROM materials WHERE user_id = ? ORDER BY created_at DESC LIMIT 5", (uid,)
            ).fetchall()
            my_recent = [enrich_material(dict(r), conn, uid) for r in my_rows]

            bm_rows = conn.execute(
                """
                SELECT m.* FROM bookmarks b
                JOIN materials m ON m.id = b.material_id
                WHERE b.user_id = ? AND m.approval_status = 'approved'
                ORDER BY b.created_at DESC
                LIMIT 4
                """,
                (uid,),
            ).fetchall()
            bookmarks = [enrich_material(dict(r), conn, uid) for r in bm_rows]

            notifs = rows_to_list(conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 6", (uid,)
            ).fetchall())

            # Recommendations matching student branch
            rec_rows = conn.execute(
                """
                SELECT * FROM materials
                WHERE approval_status = 'approved' AND branch = ? AND user_id != ?
                ORDER BY download_count DESC, created_at DESC
                LIMIT 4
                """,
                (user["branch"], uid),
            ).fetchall()
            recommended = [enrich_material(dict(r), conn, uid) for r in rec_rows]

            self.send_json({
                "stats": {
                    **dict(stats_row),
                    "bookmarks_count": bm_count,
                    "unread_notifications": unread_count,
                },
                "recent_materials": recent_materials,
                "my_recent_uploads": my_recent,
                "bookmarks": bookmarks,
                "notifications": notifs,
                "recommended": recommended,
            })
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Materials Search, Details, Upload, Edit, Delete, Download, Preview
# ---------------------------------------------------------------------------
class MaterialsListCreateHandler(BaseAPIHandler):
    def get(self):
        user = self.current_user_dict()
        uid = user["id"] if user else None

        q = (self.get_argument("q", "") or "").strip()
        subject = (self.get_argument("subject", "") or "").strip()
        subject_code = (self.get_argument("subject_code", "") or "").strip()
        college = (self.get_argument("college", "") or "").strip()
        branch = (self.get_argument("branch", "") or "").strip()
        year_of_study = (self.get_argument("year_of_study", "") or "").strip()
        semester = (self.get_argument("semester", "") or "").strip()
        unit = (self.get_argument("unit", "") or "").strip()
        material_type = (self.get_argument("material_type", "") or "").strip()
        upload_year = (self.get_argument("upload_year", "") or "").strip()
        collection = (self.get_argument("collection", "") or "").strip()
        sort = (self.get_argument("sort", "latest") or "latest").strip()
        try:
            page = max(1, int(self.get_argument("page", "1")))
        except ValueError:
            page = 1
        try:
            limit = min(48, max(1, int(self.get_argument("limit", "12"))))
        except ValueError:
            limit = 12

        where = ["m.approval_status = 'approved'"]
        params: list[Any] = []

        if q:
            like = f"%{q}%"
            where.append(
                "(m.material_title LIKE ? OR m.subject_name LIKE ? OR m.subject_code LIKE ? OR m.college_name LIKE ? OR m.description LIKE ? OR m.branch LIKE ? OR m.student_name LIKE ?)"
            )
            params.extend([like] * 7)
        if subject:
            where.append("m.subject_name LIKE ?")
            params.append(f"%{subject}%")
        if subject_code:
            where.append("m.subject_code LIKE ?")
            params.append(f"%{subject_code}%")
        if college:
            where.append("m.college_name LIKE ?")
            params.append(f"%{college}%")
        if branch:
            where.append("m.branch = ?")
            params.append(branch)
        if year_of_study:
            where.append("m.year_of_study = ?")
            params.append(year_of_study)
        if semester:
            where.append("m.semester = ?")
            params.append(semester)
        if unit:
            where.append("m.unit_number = ?")
            params.append(unit)
        if material_type:
            where.append("m.material_type = ?")
            params.append(material_type)
        if upload_year:
            try:
                where.append("m.upload_year = ?")
                params.append(int(upload_year))
            except ValueError:
                pass
        if collection == "exam_prep":
            where.append("m.material_type IN ('Important Questions', 'Previous Question Papers', 'Study Guides')")

        order_sql = {
            "latest": "m.created_at DESC",
            "downloads": "m.download_count DESC, m.created_at DESC",
            "rating": "COALESCE(r.avg_score, 0) DESC, m.download_count DESC, m.created_at DESC",
        }.get(sort, "m.created_at DESC")

        where_sql = " AND ".join(where)
        offset = (page - 1) * limit

        conn = get_conn()
        try:
            count_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM materials m WHERE {where_sql}", params
            ).fetchone()
            total = int(count_row["total"]) if count_row else 0

            rows = conn.execute(
                f"""
                SELECT m.*
                FROM materials m
                LEFT JOIN (
                    SELECT material_id, AVG(score) AS avg_score
                    FROM ratings
                    GROUP BY material_id
                ) r ON r.material_id = m.id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

            items = [enrich_material(dict(r), conn, uid) for r in rows]
            self.send_json({
                "items": items,
                "total": total,
                "page": page,
                "limit": limit,
                "total_pages": max(1, (total + limit - 1) // limit),
            })
        finally:
            conn.close()

    def post(self):
        user = self.require_auth()
        if not user:
            return
        if not check_rate_limit(f"upload:{user['id']}", UPLOAD_RATE_LIMIT, 3600):
            return self.send_error_json(
                f"Upload limit reached ({UPLOAD_RATE_LIMIT} per hour). Please try again later.", 429
            )

        # Collect multipart form fields
        def field(name: str, default: str = "") -> str:
            vals = self.request.arguments.get(name)
            if not vals:
                return default
            return vals[0].decode("utf-8", errors="ignore").strip()

        student_name = field("student_name") or user["full_name"]
        college_name = field("college_name") or user["college_name"]
        branch = field("branch") or user["branch"]
        year_of_study = field("year_of_study") or user["year_of_study"]
        subject_name = field("subject_name")
        subject_code = field("subject_code")
        semester = field("semester") or "Semester 1"
        unit_number = field("unit_number")
        material_type = field("material_type")
        material_title = field("material_title")
        description = field("description")
        upload_year_raw = field("upload_year") or str(datetime.now().year)
        permission_confirmed = field("permission_confirmed")

        if not all([student_name, college_name, branch, year_of_study, subject_name, unit_number, material_type, material_title]):
            return self.send_error_json("Please fill in all mandatory fields across Sections A, B, and C.")
        if permission_confirmed not in ("true", "1", "yes", "on"):
            return self.send_error_json("Please confirm that you own or have permission to share this material.")
        if branch not in ALLOWED_BRANCHES:
            branch = "Other"
        if year_of_study not in ALLOWED_YEARS:
            year_of_study = "Other"
        if unit_number not in ALLOWED_UNITS:
            unit_number = "Other"
        if material_type not in ALLOWED_TYPES:
            material_type = "Other"
        try:
            upload_year = int(upload_year_raw)
            if upload_year < 2000 or upload_year > datetime.now().year + 1:
                upload_year = datetime.now().year
        except ValueError:
            upload_year = datetime.now().year

        files = self.request.files.get("file")
        if not files:
            return self.send_error_json("Please attach a study document (PDF, DOC, DOCX, PPT, or PPTX).")

        upload = files[0]
        raw_name = upload.get("filename") or "document.pdf"
        body: bytes = upload.get("body") or b""
        ext = Path(raw_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return self.send_error_json("Unsupported file format. Allowed formats: PDF, DOC, DOCX, PPT, PPTX.")
        if len(body) == 0:
            return self.send_error_json("The uploaded file appears to be empty.")
        if len(body) > MAX_UPLOAD_BYTES:
            return self.send_error_json(f"File exceeds the maximum allowed size of {MAX_UPLOAD_MB} MB.")
        if not validate_file_magic(ext, body):
            return self.send_error_json("File contents do not match the declared file type. Please upload a valid document.")

        safe_name = sanitize_filename(raw_name)
        stored_rel = f"{user['id']}/{new_id()}{ext}"
        stored_abs = UPLOAD_DIR / stored_rel
        stored_abs.parent.mkdir(parents=True, exist_ok=True)
        stored_abs.write_bytes(body)

        mat_id = new_id()
        now = utc_now()
        conn = get_conn()
        try:
            conn.execute(
                """
                INSERT INTO materials (
                    id, user_id, student_name, college_name, branch, year_of_study,
                    subject_name, subject_code, semester, unit_number, material_type,
                    material_title, description, upload_year, file_path, file_name,
                    file_size, mime_type, approval_status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?)
                """,
                (
                    mat_id, user["id"], student_name, college_name, branch, year_of_study,
                    subject_name, subject_code, semester, unit_number, material_type,
                    material_title, description[:1500], upload_year, stored_rel, safe_name,
                    len(body), ALLOWED_EXTENSIONS[ext], now, now,
                ),
            )
            ensure_college_record(conn, college_name)
            # Ensure subject exists in catalog
            conn.execute(
                "INSERT OR IGNORE INTO subjects (id, name, code, department_name, semester, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (new_id(), subject_name, subject_code, branch, semester, now),
            )

            create_notification(
                conn,
                user["id"],
                "approved",
                "Material Published!",
                f"\"{material_title}\" is now live and available to all students.",
                f"#/material/{mat_id}",
            )
            # Notify students following this subject
            interested = conn.execute(
                """
                SELECT id FROM profiles
                WHERE is_active = 1 AND notify_new_materials = 1 AND id != ?
                  AND favorite_subjects != '' AND LOWER(favorite_subjects) LIKE ?
                LIMIT 50
                """,
                (user["id"], f"%{subject_name.lower()}%"),
            ).fetchall()
            for stu in interested:
                create_notification(
                    conn,
                    stu["id"],
                    "new_material",
                    f"New {subject_name} Material",
                    f"\"{material_title}\" ({unit_number} · {material_type}) is now available.",
                    f"#/material/{mat_id}",
                )
            # Notify all admins for awareness
            admins = conn.execute("SELECT user_id FROM admin_roles").fetchall()
            for adm in admins:
                if adm["user_id"] != user["id"]:
                    create_notification(
                        conn,
                        adm["user_id"],
                        "admin",
                        "New Material Published",
                        f"{student_name} published \"{material_title}\" ({branch} · {subject_name}).",
                        f"#/material/{mat_id}",
                    )
            log_activity(conn, user["id"], student_name, "upload_published", "material", mat_id, f"Published \"{material_title}\" to public library")
            row = conn.execute("SELECT * FROM materials WHERE id = ?", (mat_id,)).fetchone()
            enriched = enrich_material(dict(row), conn, user["id"])
            conn.commit()
            self.send_json({
                "message": "Material published! It is now live for all students.",
                "material": enriched,
            }, status=201)
        except Exception:
            if stored_abs.exists():
                stored_abs.unlink(missing_ok=True)
            raise
        finally:
            conn.close()


class MaterialSuggestionsHandler(BaseAPIHandler):
    def get(self):
        q = (self.get_argument("q", "") or "").strip()
        if len(q) < 1:
            return self.send_json({"suggestions": []})
        like = f"%{q}%"
        conn = get_conn()
        try:
            suggestions = []
            seen = set()

            for r in conn.execute(
                "SELECT DISTINCT subject_name AS text, 'Subject' AS kind FROM materials WHERE approval_status = 'approved' AND subject_name LIKE ? LIMIT 4",
                (like,),
            ).fetchall():
                key = ("Subject", r["text"].lower())
                if key not in seen:
                    seen.add(key)
                    suggestions.append(dict(r))

            for r in conn.execute(
                "SELECT DISTINCT material_title AS text, 'Title' AS kind FROM materials WHERE approval_status = 'approved' AND material_title LIKE ? LIMIT 4",
                (like,),
            ).fetchall():
                key = ("Title", r["text"].lower())
                if key not in seen:
                    seen.add(key)
                    suggestions.append(dict(r))

            for r in conn.execute(
                "SELECT DISTINCT subject_code AS text, 'Code' AS kind FROM materials WHERE approval_status = 'approved' AND subject_code != '' AND subject_code LIKE ? LIMIT 3",
                (like,),
            ).fetchall():
                key = ("Code", r["text"].lower())
                if key not in seen:
                    seen.add(key)
                    suggestions.append(dict(r))

            for r in conn.execute(
                "SELECT DISTINCT college_name AS text, 'College' AS kind FROM materials WHERE approval_status = 'approved' AND college_name LIKE ? LIMIT 3",
                (like,),
            ).fetchall():
                key = ("College", r["text"].lower())
                if key not in seen:
                    seen.add(key)
                    suggestions.append(dict(r))

            self.send_json({"suggestions": suggestions[:10]})
        finally:
            conn.close()


class MyUploadsHandler(BaseAPIHandler):
    def get(self):
        user = self.require_auth()
        if not user:
            return
        status_filter = (self.get_argument("status", "") or "").strip()
        where = "user_id = ?"
        params: list[Any] = [user["id"]]
        if status_filter in ("pending", "approved", "rejected"):
            where += " AND approval_status = ?"
            params.append(status_filter)

        conn = get_conn()
        try:
            rows = conn.execute(
                f"SELECT * FROM materials WHERE {where} ORDER BY created_at DESC", params
            ).fetchall()
            items = [enrich_material(dict(r), conn, user["id"]) for r in rows]
            summary = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN approval_status = 'approved' THEN 1 ELSE 0 END), 0) AS approved,
                    COALESCE(SUM(CASE WHEN approval_status = 'pending' THEN 1 ELSE 0 END), 0) AS pending,
                    COALESCE(SUM(CASE WHEN approval_status = 'rejected' THEN 1 ELSE 0 END), 0) AS rejected,
                    COALESCE(SUM(download_count), 0) AS total_downloads
                FROM materials WHERE user_id = ?
                """,
                (user["id"],),
            ).fetchone()
            self.send_json({"items": items, "summary": dict(summary)})
        finally:
            conn.close()


class MaterialDetailHandler(BaseAPIHandler):
    def get(self, material_id: str):
        user = self.current_user_dict()
        uid = user["id"] if user else None
        is_admin = bool(user and user.get("is_admin"))

        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not row:
                return self.send_error_json("Material not found.", 404)
            if row["approval_status"] != "approved" and row["user_id"] != uid and not is_admin:
                return self.send_error_json("This material is not publicly available.", 403)

            # Record view count & recently viewed history
            if row["approval_status"] == "approved":
                conn.execute("UPDATE materials SET view_count = view_count + 1 WHERE id = ?", (material_id,))
                if uid:
                    conn.execute(
                        """
                        INSERT INTO user_views (id, user_id, material_id, viewed_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id, material_id) DO UPDATE SET viewed_at = excluded.viewed_at
                        """,
                        (new_id(), uid, material_id, utc_now()),
                    )

            mat = enrich_material(dict(row), conn, uid)
            mat["can_manage"] = bool(uid and (row["user_id"] == uid or is_admin))
            mat["can_access_file"] = bool(uid)

            # User's own rating
            user_rating = 0
            if uid:
                ur = conn.execute(
                    "SELECT score FROM ratings WHERE material_id = ? AND user_id = ?", (material_id, uid)
                ).fetchone()
                user_rating = ur["score"] if ur else 0
            mat["user_rating"] = user_rating

            # Comments (NO email exposed!)
            comments_rows = conn.execute(
                """
                SELECT c.id, c.material_id, c.user_id, c.content, c.helpful_count, c.created_at,
                       p.full_name, p.college_name, p.branch, p.year_of_study, p.avatar_color
                FROM comments c
                JOIN profiles p ON p.id = c.user_id
                WHERE c.material_id = ?
                ORDER BY c.helpful_count DESC, c.created_at DESC
                """,
                (material_id,),
            ).fetchall()
            comments = []
            for cr in comments_rows:
                cd = dict(cr)
                if uid:
                    vh = conn.execute(
                        "SELECT 1 FROM comment_helpful_votes WHERE comment_id = ? AND user_id = ?",
                        (cd["id"], uid),
                    ).fetchone()
                    cd["user_helpful"] = vh is not None
                else:
                    cd["user_helpful"] = False
                cd["can_delete"] = bool(uid and (cd["user_id"] == uid or is_admin))
                comments.append(cd)

            # Related recommendations
            rel_rows = conn.execute(
                """
                SELECT * FROM materials
                WHERE approval_status = 'approved' AND id != ?
                  AND (subject_name = ? OR branch = ?)
                ORDER BY CASE WHEN subject_name = ? THEN 0 ELSE 1 END, download_count DESC
                LIMIT 4
                """,
                (material_id, row["subject_name"], row["branch"], row["subject_name"]),
            ).fetchall()
            related = [enrich_material(dict(r), conn, uid) for r in rel_rows]

            conn.commit()
            self.send_json({"material": mat, "comments": comments, "related": related})
        finally:
            conn.close()

    def put(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not row:
                return self.send_error_json("Material not found.", 404)
            if row["user_id"] != user["id"] and not user.get("is_admin"):
                return self.send_error_json("You can only edit your own materials.", 403)

            content_type = self.request.headers.get("Content-Type", "")
            is_multipart = "multipart/form-data" in content_type

            if is_multipart:
                def getf(name, default=""):
                    vals = self.request.arguments.get(name)
                    return vals[0].decode("utf-8", errors="ignore").strip() if vals else default
                data = {
                    "material_title": getf("material_title", row["material_title"]),
                    "subject_name": getf("subject_name", row["subject_name"]),
                    "subject_code": getf("subject_code", row["subject_code"]),
                    "semester": getf("semester", row["semester"]),
                    "unit_number": getf("unit_number", row["unit_number"]),
                    "material_type": getf("material_type", row["material_type"]),
                    "branch": getf("branch", row["branch"]),
                    "year_of_study": getf("year_of_study", row["year_of_study"]),
                    "college_name": getf("college_name", row["college_name"]),
                    "description": getf("description", row["description"]),
                }
            else:
                data = self.get_json_body()

            title = (data.get("material_title") or row["material_title"]).strip()
            subject_name = (data.get("subject_name") or row["subject_name"]).strip()
            subject_code = (data.get("subject_code") if "subject_code" in data else row["subject_code"]).strip()
            semester = (data.get("semester") or row["semester"]).strip()
            unit_number = (data.get("unit_number") or row["unit_number"]).strip()
            material_type = (data.get("material_type") or row["material_type"]).strip()
            branch = (data.get("branch") or row["branch"]).strip()
            year_of_study = (data.get("year_of_study") or row["year_of_study"]).strip()
            college_name = (data.get("college_name") or row["college_name"]).strip()
            description = (data.get("description") if "description" in data else row["description"]).strip()[:1500]

            if not title or not subject_name:
                return self.send_error_json("Material title and subject name are required.")

            new_file_path = row["file_path"]
            new_file_name = row["file_name"]
            new_file_size = row["file_size"]
            new_mime = row["mime_type"]
            file_replaced = False

            if is_multipart and self.request.files.get("file"):
                up = self.request.files["file"][0]
                raw_name = up.get("filename") or "document.pdf"
                body = up.get("body") or b""
                ext = Path(raw_name).suffix.lower()
                if ext not in ALLOWED_EXTENSIONS:
                    return self.send_error_json("Unsupported file format.")
                if len(body) == 0 or len(body) > MAX_UPLOAD_BYTES:
                    return self.send_error_json(f"File must be between 1 byte and {MAX_UPLOAD_MB} MB.")
                if not validate_file_magic(ext, body):
                    return self.send_error_json("Invalid file contents for the chosen file extension.")

                rel = f"{row['user_id']}/{new_id()}{ext}"
                target = UPLOAD_DIR / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                old_abs = UPLOAD_DIR / row["file_path"]
                if old_abs.exists():
                    old_abs.unlink(missing_ok=True)
                new_file_path = rel
                new_file_name = sanitize_filename(raw_name)
                new_file_size = len(body)
                new_mime = ALLOWED_EXTENSIONS[ext]
                file_replaced = True

            # Keep already-approved materials live; rejected items re-publish when revised
            new_status = row["approval_status"]
            rejection_reason = row["rejection_reason"]
            if not user.get("is_admin") and row["approval_status"] == "rejected":
                new_status = "approved"
                rejection_reason = ""

            conn.execute(
                """
                UPDATE materials
                SET material_title = ?, subject_name = ?, subject_code = ?, semester = ?,
                    unit_number = ?, material_type = ?, branch = ?, year_of_study = ?,
                    college_name = ?, description = ?, file_path = ?, file_name = ?,
                    file_size = ?, mime_type = ?, approval_status = ?, rejection_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    title, subject_name, subject_code, semester, unit_number, material_type,
                    branch, year_of_study, college_name, description, new_file_path,
                    new_file_name, new_file_size, new_mime, new_status, rejection_reason,
                    utc_now(), material_id,
                ),
            )
            log_activity(conn, user["id"], user["full_name"], "edit_material", "material", material_id, f"Updated \"{title}\"")
            updated = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            enriched = enrich_material(dict(updated), conn, user["id"])
            conn.commit()
            self.send_json({
                "message": "Material updated successfully." + (" Sent back for admin review." if new_status == "pending" and row["approval_status"] != "pending" else ""),
                "material": enriched,
            })
        finally:
            conn.close()

    def delete(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not row:
                return self.send_error_json("Material not found.", 404)
            if row["user_id"] != user["id"] and not user.get("is_admin"):
                return self.send_error_json("You can only delete your own materials.", 403)

            file_abs = UPLOAD_DIR / row["file_path"]
            conn.execute("DELETE FROM materials WHERE id = ?", (material_id,))
            log_activity(conn, user["id"], user["full_name"], "delete_material", "material", material_id, f"Deleted \"{row['material_title']}\"")
            conn.commit()
            if file_abs.exists():
                file_abs.unlink(missing_ok=True)
            self.send_json({"message": "Material deleted successfully."})
        finally:
            conn.close()


class MaterialFileHandler(BaseAPIHandler):
    def get(self, material_id: str, action: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not row:
                return self.send_error_json("Material not found.", 404)
            if row["approval_status"] != "approved" and row["user_id"] != user["id"] and not user.get("is_admin"):
                return self.send_error_json("You do not have permission to access this file.", 403)

            # Safe path resolution inside UPLOAD_DIR
            target = (UPLOAD_DIR / row["file_path"]).resolve()
            if not str(target).startswith(str(UPLOAD_DIR.resolve())) or not target.exists():
                return self.send_error_json("Document file is missing on server.", 404)

            if action == "download":
                conn.execute(
                    "INSERT INTO downloads (id, material_id, user_id, created_at) VALUES (?, ?, ?, ?)",
                    (new_id(), material_id, user["id"], utc_now()),
                )
                conn.execute("UPDATE materials SET download_count = download_count + 1 WHERE id = ?", (material_id,))
                # Notify uploader if enabled and different user
                if row["user_id"] != user["id"]:
                    uploader = conn.execute(
                        "SELECT notify_downloads FROM profiles WHERE id = ?", (row["user_id"],)
                    ).fetchone()
                    if uploader and uploader["notify_downloads"]:
                        create_notification(
                            conn,
                            row["user_id"],
                            "download",
                            "Someone Downloaded Your Material",
                            f"A student downloaded \"{row['material_title']}\".",
                            f"#/material/{material_id}",
                        )
                log_activity(conn, user["id"], user["full_name"], "download", "material", material_id, f"Downloaded \"{row['material_title']}\"")
                conn.commit()
                disposition = "attachment"
            else:
                disposition = "inline"

            safe_dl_name = sanitize_filename(row["file_name"]).replace('"', "")
            mime = row["mime_type"] or mimetypes.guess_type(safe_dl_name)[0] or "application/octet-stream"
            data = target.read_bytes()
            self.set_header("Content-Type", mime)
            self.set_header("Content-Disposition", f'{disposition}; filename="{safe_dl_name}"')
            self.set_header("Content-Length", str(len(data)))
            self.set_header("X-Content-Type-Options", "nosniff")
            self.set_header("Cache-Control", "private, max-age=60")
            self.finish(data)
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Bookmarks, Ratings, Comments, Reports
# ---------------------------------------------------------------------------
class BookmarksListHandler(BaseAPIHandler):
    def get(self):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            rows = conn.execute(
                """
                SELECT m.*, b.created_at AS bookmarked_at
                FROM bookmarks b
                JOIN materials m ON m.id = b.material_id
                WHERE b.user_id = ? AND (m.approval_status = 'approved' OR m.user_id = ?)
                ORDER BY b.created_at DESC
                """,
                (user["id"], user["id"]),
            ).fetchall()
            items = [enrich_material(dict(r), conn, user["id"]) for r in rows]
            self.send_json({"items": items})
        finally:
            conn.close()


class BookmarkToggleHandler(BaseAPIHandler):
    def post(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            mat = conn.execute("SELECT id, approval_status FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not mat or mat["approval_status"] != "approved":
                return self.send_error_json("Material not found.", 404)
            existing = conn.execute(
                "SELECT id FROM bookmarks WHERE user_id = ? AND material_id = ?", (user["id"], material_id)
            ).fetchone()
            if existing:
                conn.execute("DELETE FROM bookmarks WHERE id = ?", (existing["id"],))
                conn.commit()
                return self.send_json({"bookmarked": False, "message": "Removed from bookmarks."})
            conn.execute(
                "INSERT INTO bookmarks (id, user_id, material_id, created_at) VALUES (?, ?, ?, ?)",
                (new_id(), user["id"], material_id, utc_now()),
            )
            conn.commit()
            self.send_json({"bookmarked": True, "message": "Saved to your bookmarks!"})
        finally:
            conn.close()

    def delete(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            conn.execute("DELETE FROM bookmarks WHERE user_id = ? AND material_id = ?", (user["id"], material_id))
            conn.commit()
            self.send_json({"bookmarked": False, "message": "Removed from bookmarks."})
        finally:
            conn.close()


class RatingHandler(BaseAPIHandler):
    def post(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        data = self.get_json_body()
        try:
            score = int(data.get("score", 0))
        except (ValueError, TypeError):
            score = 0
        if score < 1 or score > 5:
            return self.send_error_json("Rating must be between 1 and 5 stars.")

        conn = get_conn()
        try:
            mat = conn.execute("SELECT id, approval_status FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not mat or mat["approval_status"] != "approved":
                return self.send_error_json("Material not found.", 404)
            now = utc_now()
            conn.execute(
                """
                INSERT INTO ratings (id, material_id, user_id, score, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(material_id, user_id) DO UPDATE SET score = excluded.score, updated_at = excluded.updated_at
                """,
                (new_id(), material_id, user["id"], score, now, now),
            )
            agg = conn.execute(
                "SELECT ROUND(AVG(score), 1) AS avg_rating, COUNT(*) AS rating_count FROM ratings WHERE material_id = ?",
                (material_id,),
            ).fetchone()
            conn.commit()
            self.send_json({
                "message": "Thanks for rating this material!",
                "user_rating": score,
                "avg_rating": float(agg["avg_rating"] or 0),
                "rating_count": int(agg["rating_count"] or 0),
            })
        finally:
            conn.close()


class CommentsCreateHandler(BaseAPIHandler):
    def post(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        data = self.get_json_body()
        content = (data.get("content") or "").strip()
        if len(content) < 2:
            return self.send_error_json("Please write a comment before posting.")
        if len(content) > 2000:
            return self.send_error_json("Comment must be 2000 characters or fewer.")
        if not check_rate_limit(f"comment:{user['id']}", 30, 3600):
            return self.send_error_json("Comment limit reached. Please slow down.", 429)

        conn = get_conn()
        try:
            mat = conn.execute("SELECT id, user_id, material_title, approval_status FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not mat or mat["approval_status"] != "approved":
                return self.send_error_json("Material not found.", 404)
            cid = new_id()
            now = utc_now()
            conn.execute(
                "INSERT INTO comments (id, material_id, user_id, content, helpful_count, created_at, updated_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
                (cid, material_id, user["id"], content, now, now),
            )
            if mat["user_id"] != user["id"]:
                create_notification(
                    conn,
                    mat["user_id"],
                    "comment",
                    "New Feedback on Your Material",
                    f"{user['full_name']} commented on \"{mat['material_title']}\".",
                    f"#/material/{material_id}",
                )
            conn.commit()
            self.send_json({
                "message": "Comment posted!",
                "comment": {
                    "id": cid,
                    "material_id": material_id,
                    "user_id": user["id"],
                    "content": content,
                    "helpful_count": 0,
                    "created_at": now,
                    "full_name": user["full_name"],
                    "college_name": user["college_name"],
                    "branch": user["branch"],
                    "year_of_study": user["year_of_study"],
                    "avatar_color": user["avatar_color"],
                    "user_helpful": False,
                    "can_delete": True,
                },
            }, status=201)
        finally:
            conn.close()


class CommentDeleteHandler(BaseAPIHandler):
    def delete(self, comment_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
            if not row:
                return self.send_error_json("Comment not found.", 404)
            if row["user_id"] != user["id"] and not user.get("is_admin"):
                return self.send_error_json("You cannot delete this comment.", 403)
            conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
            conn.commit()
            self.send_json({"message": "Comment deleted."})
        finally:
            conn.close()


class CommentHelpfulHandler(BaseAPIHandler):
    def post(self, comment_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            row = conn.execute("SELECT id, helpful_count FROM comments WHERE id = ?", (comment_id,)).fetchone()
            if not row:
                return self.send_error_json("Comment not found.", 404)
            vote = conn.execute(
                "SELECT id FROM comment_helpful_votes WHERE comment_id = ? AND user_id = ?",
                (comment_id, user["id"]),
            ).fetchone()
            if vote:
                conn.execute("DELETE FROM comment_helpful_votes WHERE id = ?", (vote["id"],))
                conn.execute("UPDATE comments SET helpful_count = MAX(0, helpful_count - 1) WHERE id = ?", (comment_id,))
                helpful = False
            else:
                conn.execute(
                    "INSERT INTO comment_helpful_votes (id, comment_id, user_id, created_at) VALUES (?, ?, ?, ?)",
                    (new_id(), comment_id, user["id"], utc_now()),
                )
                conn.execute("UPDATE comments SET helpful_count = helpful_count + 1 WHERE id = ?", (comment_id,))
                helpful = True
            updated = conn.execute("SELECT helpful_count FROM comments WHERE id = ?", (comment_id,)).fetchone()
            conn.commit()
            self.send_json({"user_helpful": helpful, "helpful_count": updated["helpful_count"]})
        finally:
            conn.close()


class ReportCreateHandler(BaseAPIHandler):
    def post(self, material_id: str):
        user = self.require_auth()
        if not user:
            return
        data = self.get_json_body()
        reason = (data.get("reason") or "").strip()
        details = (data.get("details") or "").strip()[:1000]
        if not reason:
            return self.send_error_json("Please select a reason for reporting.")

        conn = get_conn()
        try:
            mat = conn.execute("SELECT id, material_title FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not mat:
                return self.send_error_json("Material not found.", 404)
            rid = new_id()
            conn.execute(
                "INSERT INTO reports (id, material_id, reporter_id, reason, details, status, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?)",
                (rid, material_id, user["id"], reason, details, utc_now()),
            )
            for adm in conn.execute("SELECT user_id FROM admin_roles").fetchall():
                create_notification(
                    conn,
                    adm["user_id"],
                    "report",
                    "New Material Report",
                    f"\"{mat['material_title']}\" was reported for: {reason}.",
                    "#/admin?tab=reports",
                )
            log_activity(conn, user["id"], user["full_name"], "report", "material", material_id, f"Reported \"{mat['material_title']}\" ({reason})")
            conn.commit()
            self.send_json({"message": "Report submitted. Our moderators will review it promptly."}, status=201)
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Community & Notifications
# ---------------------------------------------------------------------------
class CommunityHandler(BaseAPIHandler):
    def get(self):
        conn = get_conn()
        try:
            leaderboard = rows_to_list(conn.execute(
                """
                SELECT p.id, p.full_name, p.college_name, p.branch, p.year_of_study, p.avatar_color,
                       COUNT(m.id) AS upload_count,
                       COALESCE(SUM(m.download_count), 0) AS total_downloads,
                       ROUND(AVG((SELECT AVG(r.score) FROM ratings r WHERE r.material_id = m.id)), 1) AS avg_rating,
                       MAX(m.created_at) AS last_upload_at
                FROM profiles p
                JOIN materials m ON m.user_id = p.id AND m.approval_status = 'approved'
                WHERE p.is_active = 1
                GROUP BY p.id
                ORDER BY upload_count DESC, total_downloads DESC
                LIMIT 15
                """
            ).fetchall())

            recent_active = rows_to_list(conn.execute(
                """
                SELECT p.id, p.full_name, p.college_name, p.branch, p.year_of_study, p.avatar_color,
                       MAX(m.created_at) AS last_upload_at,
                       COUNT(m.id) AS upload_count
                FROM profiles p
                JOIN materials m ON m.user_id = p.id AND m.approval_status = 'approved'
                WHERE p.is_active = 1
                GROUP BY p.id
                ORDER BY last_upload_at DESC
                LIMIT 8
                """
            ).fetchall())

            colleges_library = rows_to_list(conn.execute(
                """
                SELECT college_name, COUNT(*) AS material_count, COALESCE(SUM(download_count), 0) AS total_downloads,
                       COUNT(DISTINCT user_id) AS contributor_count
                FROM materials
                WHERE approval_status = 'approved'
                GROUP BY college_name
                ORDER BY material_count DESC, total_downloads DESC
                LIMIT 20
                """
            ).fetchall())

            subjects_library = rows_to_list(conn.execute(
                """
                SELECT subject_name, branch, COUNT(*) AS material_count, COALESCE(SUM(download_count), 0) AS total_downloads
                FROM materials
                WHERE approval_status = 'approved'
                GROUP BY subject_name, branch
                ORDER BY material_count DESC, total_downloads DESC
                LIMIT 24
                """
            ).fetchall())

            self.send_json({
                "leaderboard": leaderboard,
                "recently_active": recent_active,
                "colleges_library": colleges_library,
                "subjects_library": subjects_library,
            })
        finally:
            conn.close()


class NotificationsListHandler(BaseAPIHandler):
    def get(self):
        user = self.require_auth()
        if not user:
            return
        flt = self.get_argument("filter", "all")
        where = "user_id = ?"
        if flt == "unread":
            where += " AND is_read = 0"
        conn = get_conn()
        try:
            items = rows_to_list(conn.execute(
                f"SELECT * FROM notifications WHERE {where} ORDER BY created_at DESC LIMIT 80", (user["id"],)
            ).fetchall())
            unread = conn.execute(
                "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0", (user["id"],)
            ).fetchone()["c"]
            self.send_json({"items": items, "unread_count": unread})
        finally:
            conn.close()


class NotificationReadHandler(BaseAPIHandler):
    def post(self, notification_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                (notification_id, user["id"]),
            )
            conn.commit()
            self.send_json({"message": "Marked as read."})
        finally:
            conn.close()

    def delete(self, notification_id: str):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            conn.execute("DELETE FROM notifications WHERE id = ? AND user_id = ?", (notification_id, user["id"]))
            conn.commit()
            self.send_json({"message": "Notification removed."})
        finally:
            conn.close()


class NotificationsReadAllHandler(BaseAPIHandler):
    def post(self):
        user = self.require_auth()
        if not user:
            return
        conn = get_conn()
        try:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
            conn.commit()
            self.send_json({"message": "All notifications marked as read."})
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Admin Dashboard & Moderation Handlers
# ---------------------------------------------------------------------------
class AdminOverviewHandler(BaseAPIHandler):
    def get(self):
        admin = self.require_admin()
        if not admin:
            return
        conn = get_conn()
        try:
            stats = {
                "total_students": conn.execute("SELECT COUNT(*) AS c FROM profiles").fetchone()["c"],
                "total_colleges": conn.execute("SELECT COUNT(*) AS c FROM colleges").fetchone()["c"],
                "total_departments": conn.execute("SELECT COUNT(*) AS c FROM departments").fetchone()["c"],
                "total_subjects": conn.execute("SELECT COUNT(*) AS c FROM subjects").fetchone()["c"],
                "total_materials": conn.execute("SELECT COUNT(*) AS c FROM materials").fetchone()["c"],
                "pending_materials": conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'pending'").fetchone()["c"],
                "approved_materials": conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'approved'").fetchone()["c"],
                "rejected_materials": conn.execute("SELECT COUNT(*) AS c FROM materials WHERE approval_status = 'rejected'").fetchone()["c"],
                "total_downloads": max(
                    conn.execute("SELECT COUNT(*) AS c FROM downloads").fetchone()["c"],
                    conn.execute("SELECT COALESCE(SUM(download_count), 0) AS s FROM materials").fetchone()["s"],
                ),
                "open_reports": conn.execute("SELECT COUNT(*) AS c FROM reports WHERE status = 'open'").fetchone()["c"],
            }
            activity = rows_to_list(conn.execute(
                "SELECT * FROM activity_logs ORDER BY created_at DESC LIMIT 30"
            ).fetchall())
            announcements = rows_to_list(conn.execute(
                """
                SELECT a.*, p.full_name AS author_name
                FROM announcements a
                JOIN profiles p ON p.id = a.created_by
                ORDER BY a.created_at DESC
                LIMIT 15
                """
            ).fetchall())
            self.send_json({"stats": stats, "activity": activity, "announcements": announcements})
        finally:
            conn.close()


class AdminMaterialsHandler(BaseAPIHandler):
    def get(self):
        admin = self.require_admin()
        if not admin:
            return
        status = (self.get_argument("status", "all") or "all").strip()
        q = (self.get_argument("q", "") or "").strip()
        where = ["1=1"]
        params: list[Any] = []
        if status in ("pending", "approved", "rejected"):
            where.append("approval_status = ?")
            params.append(status)
        if q:
            like = f"%{q}%"
            where.append("(material_title LIKE ? OR subject_name LIKE ? OR student_name LIKE ? OR college_name LIKE ? OR branch LIKE ?)")
            params.extend([like] * 5)
        conn = get_conn()
        try:
            rows = conn.execute(
                f"SELECT * FROM materials WHERE {' AND '.join(where)} ORDER BY CASE approval_status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, created_at DESC LIMIT 200",
                params,
            ).fetchall()
            items = [enrich_material(dict(r), conn, admin["id"]) for r in rows]
            self.send_json({"items": items})
        finally:
            conn.close()


class AdminReviewMaterialHandler(BaseAPIHandler):
    def post(self, material_id: str):
        admin = self.require_admin()
        if not admin:
            return
        data = self.get_json_body()
        status = (data.get("status") or "").strip()
        reason = (data.get("rejection_reason") or "").strip()[:500]
        if status not in ("approved", "rejected", "pending"):
            return self.send_error_json("Invalid approval status.")

        conn = get_conn()
        try:
            mat = conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
            if not mat:
                return self.send_error_json("Material not found.", 404)
            now = utc_now()
            conn.execute(
                """
                UPDATE materials
                SET approval_status = ?, rejection_reason = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, reason if status == "rejected" else "", admin["id"], now, now, material_id),
            )
            if status == "approved":
                create_notification(
                    conn,
                    mat["user_id"],
                    "approved",
                    "Material Approved! 🎉",
                    f"Your material \"{mat['material_title']}\" has been approved and is now live in the library.",
                    f"#/material/{material_id}",
                )
                # Notify interested students (matching favorite subject or branch, excluding uploader)
                interested = conn.execute(
                    """
                    SELECT id FROM profiles
                    WHERE is_active = 1 AND notify_new_materials = 1 AND id != ?
                      AND (
                        (favorite_subjects != '' AND LOWER(favorite_subjects) LIKE ?)
                      )
                    LIMIT 50
                    """,
                    (mat["user_id"], f"%{mat['subject_name'].lower()}%"),
                ).fetchall()
                for stu in interested:
                    create_notification(
                        conn,
                        stu["id"],
                        "new_material",
                        f"New {mat['subject_name']} Material",
                        f"\"{mat['material_title']}\" ({mat['unit_number']} · {mat['material_type']}) is now available.",
                        f"#/material/{material_id}",
                    )
            elif status == "rejected":
                note = f" Reason: {reason}" if reason else ""
                create_notification(
                    conn,
                    mat["user_id"],
                    "rejected",
                    "Material Needs Revision",
                    f"Your material \"{mat['material_title']}\" was not approved.{note}",
                    "#/my-uploads",
                )

            log_activity(conn, admin["id"], admin["full_name"], f"review_{status}", "material", material_id, f"Marked \"{mat['material_title']}\" as {status}")
            conn.commit()
            self.send_json({"message": f"Material marked as {status}."})
        finally:
            conn.close()


class AdminUsersHandler(BaseAPIHandler):
    def get(self):
        admin = self.require_admin()
        if not admin:
            return
        q = (self.get_argument("q", "") or "").strip()
        where = "1=1"
        params: list[Any] = []
        if q:
            like = f"%{q}%"
            where = "(p.full_name LIKE ? OR p.email LIKE ? OR p.college_name LIKE ? OR p.branch LIKE ?)"
            params.extend([like] * 4)
        conn = get_conn()
        try:
            rows = rows_to_list(conn.execute(
                f"""
                SELECT p.id, p.full_name, p.email, p.college_name, p.branch, p.year_of_study,
                       p.avatar_color, p.email_verified, p.is_active, p.created_at,
                       ar.role AS admin_role,
                       (SELECT COUNT(*) FROM materials m WHERE m.user_id = p.id) AS upload_count,
                       (SELECT COALESCE(SUM(m.download_count), 0) FROM materials m WHERE m.user_id = p.id) AS total_downloads
                FROM profiles p
                LEFT JOIN admin_roles ar ON ar.user_id = p.id
                WHERE {where}
                ORDER BY p.created_at DESC
                LIMIT 200
                """,
                params,
            ).fetchall())
            self.send_json({"items": rows})
        finally:
            conn.close()


class AdminManageUserHandler(BaseAPIHandler):
    def post(self, target_user_id: str):
        admin = self.require_admin()
        if not admin:
            return
        data = self.get_json_body()
        action = (data.get("action") or "").strip()
        conn = get_conn()
        try:
            target = conn.execute("SELECT * FROM profiles WHERE id = ?", (target_user_id,)).fetchone()
            if not target:
                return self.send_error_json("User not found.", 404)
            if target_user_id == admin["id"] and action in ("suspend", "revoke_admin"):
                return self.send_error_json("You cannot suspend or remove admin privileges from your own account.")

            if action == "suspend":
                conn.execute("UPDATE profiles SET is_active = 0, updated_at = ? WHERE id = ?", (utc_now(), target_user_id))
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (target_user_id,))
                msg = f"{target['full_name']} has been suspended."
            elif action == "activate":
                conn.execute("UPDATE profiles SET is_active = 1, updated_at = ? WHERE id = ?", (utc_now(), target_user_id))
                msg = f"{target['full_name']} has been reactivated."
            elif action == "make_admin":
                conn.execute(
                    "INSERT OR REPLACE INTO admin_roles (id, user_id, role, assigned_by, created_at) VALUES (?, ?, 'admin', ?, ?)",
                    (new_id(), target_user_id, admin["id"], utc_now()),
                )
                msg = f"Granted administrator access to {target['full_name']}."
            elif action == "revoke_admin":
                conn.execute("DELETE FROM admin_roles WHERE user_id = ?", (target_user_id,))
                msg = f"Revoked administrator access from {target['full_name']}."
            else:
                return self.send_error_json("Invalid action.")

            log_activity(conn, admin["id"], admin["full_name"], f"user_{action}", "user", target_user_id, msg)
            conn.commit()
            self.send_json({"message": msg})
        finally:
            conn.close()


class AdminReportsHandler(BaseAPIHandler):
    def get(self):
        admin = self.require_admin()
        if not admin:
            return
        conn = get_conn()
        try:
            rows = rows_to_list(conn.execute(
                """
                SELECT r.*, m.material_title, m.subject_name, m.approval_status, m.student_name AS uploader_name,
                       p.full_name AS reporter_name
                FROM reports r
                JOIN materials m ON m.id = r.material_id
                JOIN profiles p ON p.id = r.reporter_id
                ORDER BY CASE r.status WHEN 'open' THEN 0 WHEN 'reviewed' THEN 1 ELSE 2 END, r.created_at DESC
                LIMIT 150
                """
            ).fetchall())
            self.send_json({"items": rows})
        finally:
            conn.close()


class AdminResolveReportHandler(BaseAPIHandler):
    def post(self, report_id: str):
        admin = self.require_admin()
        if not admin:
            return
        data = self.get_json_body()
        status = (data.get("status") or "").strip()
        admin_note = (data.get("admin_note") or "").strip()[:500]
        if status not in ("open", "reviewed", "resolved", "dismissed"):
            return self.send_error_json("Invalid report status.")
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
            if not row:
                return self.send_error_json("Report not found.", 404)
            conn.execute(
                "UPDATE reports SET status = ?, admin_note = ?, resolved_by = ?, resolved_at = ? WHERE id = ?",
                (status, admin_note, admin["id"], utc_now(), report_id),
            )
            log_activity(conn, admin["id"], admin["full_name"], "resolve_report", "report", report_id, f"Marked report as {status}")
            conn.commit()
            self.send_json({"message": f"Report marked as {status}."})
        finally:
            conn.close()


class AdminAnnouncementsHandler(BaseAPIHandler):
    def post(self):
        admin = self.require_admin()
        if not admin:
            return
        data = self.get_json_body()
        title = (data.get("title") or "").strip()
        message = (data.get("message") or "").strip()
        target_branch = (data.get("target_branch") or "ALL").strip()
        if not title or not message:
            return self.send_error_json("Title and message are required.")

        conn = get_conn()
        try:
            if target_branch and target_branch != "ALL":
                users = conn.execute("SELECT id FROM profiles WHERE is_active = 1 AND branch = ?", (target_branch,)).fetchall()
            else:
                target_branch = "ALL"
                users = conn.execute("SELECT id FROM profiles WHERE is_active = 1").fetchall()

            for u in users:
                create_notification(conn, u["id"], "announcement", title, message, "#/explore")

            aid = new_id()
            conn.execute(
                "INSERT INTO announcements (id, title, message, target_branch, recipients_count, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (aid, title, message, target_branch, len(users), admin["id"], utc_now()),
            )
            log_activity(conn, admin["id"], admin["full_name"], "announcement", "announcement", aid, f"Sent announcement \"{title}\" to {len(users)} student(s)")
            conn.commit()
            self.send_json({"message": f"Announcement sent to {len(users)} student(s).", "recipients_count": len(users)}, status=201)
        finally:
            conn.close()


class AdminCatalogEntityHandler(BaseAPIHandler):
    def post(self, entity: str):
        admin = self.require_admin()
        if not admin:
            return
        data = self.get_json_body()
        conn = get_conn()
        try:
            eid = new_id()
            now = utc_now()
            if entity == "colleges":
                name = (data.get("name") or "").strip()
                if not name:
                    return self.send_error_json("College name is required.")
                conn.execute(
                    "INSERT INTO colleges (id, name, code, city, state, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (eid, name, (data.get("code") or "").strip(), (data.get("city") or "").strip(), (data.get("state") or "").strip(), now),
                )
            elif entity == "departments":
                name = (data.get("name") or "").strip()
                if not name:
                    return self.send_error_json("Department name is required.")
                conn.execute(
                    "INSERT INTO departments (id, name, code, description, is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                    (eid, name, (data.get("code") or "").strip(), (data.get("description") or "").strip(), now),
                )
            elif entity == "subjects":
                name = (data.get("name") or "").strip()
                if not name:
                    return self.send_error_json("Subject name is required.")
                conn.execute(
                    "INSERT INTO subjects (id, name, code, department_name, semester, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (eid, name, (data.get("code") or "").strip(), (data.get("department_name") or "").strip(), (data.get("semester") or "").strip(), now),
                )
            else:
                return self.send_error_json("Unknown catalog type.", 404)
            log_activity(conn, admin["id"], admin["full_name"], f"add_{entity[:-1]}", entity, eid, f"Added {data.get('name')}")
            conn.commit()
            self.send_json({"message": "Added successfully.", "id": eid}, status=201)
        except Exception as exc:
            if "UNIQUE" in str(exc):
                return self.send_error_json("An entry with that name already exists.", 409)
            raise
        finally:
            conn.close()

    def delete(self, entity: str, item_id: str):
        admin = self.require_admin()
        if not admin:
            return
        if entity not in ("colleges", "departments", "subjects"):
            return self.send_error_json("Unknown catalog type.", 404)
        conn = get_conn()
        try:
            conn.execute(f"DELETE FROM {entity} WHERE id = ?", (item_id,))
            log_activity(conn, admin["id"], admin["full_name"], f"delete_{entity[:-1]}", entity, item_id, f"Deleted entry from {entity}")
            conn.commit()
            self.send_json({"message": "Deleted successfully."})
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# SPA Fallback & Static Serving
# ---------------------------------------------------------------------------
class SPAHandler(tornado.web.RequestHandler):
    def get(self, _path=None):
        index = PUBLIC_DIR / "index.html"
        if not index.exists():
            self.set_status(404)
            self.finish("Frontend not found.")
            return
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.finish(index.read_bytes())


def make_app():
    return tornado.web.Application(
        [
            # Public & Catalog
            (r"/api/config/public", PublicConfigHandler),
            (r"/api/intro-sound", IntroSoundHandler),
            (r"/api/stats", StatsHandler),
            (r"/api/catalog", CatalogHandler),
            (r"/api/home", HomeHandler),
            (r"/api/community", CommunityHandler),

            # Auth & Profile
            (r"/api/auth/register", RegisterHandler),
            (r"/api/auth/verify-email", VerifyEmailHandler),
            (r"/api/auth/resend-verification", ResendVerificationHandler),
            (r"/api/auth/login", LoginHandler),
            (r"/api/auth/logout", LogoutHandler),
            (r"/api/auth/forgot-password", ForgotPasswordHandler),
            (r"/api/auth/reset-password", ResetPasswordHandler),
            (r"/api/auth/me", MeHandler),
            (r"/api/profile", ProfileHandler),
            (r"/api/profile/password", ProfilePasswordHandler),
            (r"/api/profile/history", ProfileHistoryHandler),

            # Dashboard
            (r"/api/dashboard", DashboardHandler),

            # Materials
            (r"/api/materials", MaterialsListCreateHandler),
            (r"/api/materials/suggestions", MaterialSuggestionsHandler),
            (r"/api/materials/mine", MyUploadsHandler),
            (r"/api/materials/([^/]+)/(download|preview)", MaterialFileHandler),
            (r"/api/materials/([^/]+)/rate", RatingHandler),
            (r"/api/materials/([^/]+)/comments", CommentsCreateHandler),
            (r"/api/materials/([^/]+)/report", ReportCreateHandler),
            (r"/api/materials/([^/]+)", MaterialDetailHandler),

            # Bookmarks, Comments, Notifications
            (r"/api/bookmarks", BookmarksListHandler),
            (r"/api/bookmarks/([^/]+)", BookmarkToggleHandler),
            (r"/api/comments/([^/]+)/helpful", CommentHelpfulHandler),
            (r"/api/comments/([^/]+)", CommentDeleteHandler),
            (r"/api/notifications", NotificationsListHandler),
            (r"/api/notifications/read-all", NotificationsReadAllHandler),
            (r"/api/notifications/([^/]+)/read", NotificationReadHandler),
            (r"/api/notifications/([^/]+)", NotificationReadHandler),

            # Admin
            (r"/api/admin/overview", AdminOverviewHandler),
            (r"/api/admin/materials", AdminMaterialsHandler),
            (r"/api/admin/materials/([^/]+)/review", AdminReviewMaterialHandler),
            (r"/api/admin/users", AdminUsersHandler),
            (r"/api/admin/users/([^/]+)/manage", AdminManageUserHandler),
            (r"/api/admin/reports", AdminReportsHandler),
            (r"/api/admin/reports/([^/]+)/resolve", AdminResolveReportHandler),
            (r"/api/admin/announcements", AdminAnnouncementsHandler),
            (r"/api/admin/catalog/(colleges|departments|subjects)", AdminCatalogEntityHandler),
            (r"/api/admin/catalog/(colleges|departments|subjects)/([^/]+)", AdminCatalogEntityHandler),

            # Static assets (uploads/ is intentionally NOT mounted publicly!)
            (r"/css/(.*)", tornado.web.StaticFileHandler, {"path": str(PUBLIC_DIR / "css")}),
            (r"/js/(.*)", tornado.web.StaticFileHandler, {"path": str(PUBLIC_DIR / "js")}),
            (r"/assets/(.*)", tornado.web.StaticFileHandler, {"path": str(PUBLIC_DIR / "assets")}),
            (r"/(.*)", SPAHandler),
        ],
        debug=False,
        xsrf_cookies=False,
    )


def main():
    init_db()
    app = make_app()
    server = HTTPServer(app, max_body_size=(MAX_UPLOAD_BYTES + 4 * 1024 * 1024))
    server.listen(PORT, address=HOST)
    print(f"========================================================")
    print(f"  STUMAT Server Running")
    print(f"  URL:  http://{HOST}:{PORT}")
    print(f"  DB:   {BASE_DIR / 'data' / 'app.db'}")
    print(f"  Mode: Local Full-Stack (SQLite + Secure Disk Storage)")
    print(f"========================================================")
    try:
        tornado.ioloop.IOLoop.current().start()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
