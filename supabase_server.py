"""
STUMAT — Live Supabase Backend Server (Tornado + httpx)
Connects STUMAT directly to Supabase Auth, PostgreSQL Data API (RLS-enforced),
and private Supabase Storage bucket `study-materials`.

Uses ONLY the safe publishable key + real per-user Supabase Auth JWTs stored
in HttpOnly cookies. NEVER uses or exposes any service_role / secret key.

Run with:
    python supabase_server.py
"""

import json
import mimetypes
import os
import re
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import httpx
import tornado.ioloop
import tornado.web
from tornado.httpserver import HTTPServer

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"


def load_dotenv_file():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv_file()

PORT = int(os.environ.get("PORT", "8000"))
HOST = "0.0.0.0" if os.environ.get("RENDER") else os.environ.get("HOST", "127.0.0.1")
APP_BASE_URL = os.environ.get("APP_BASE_URL", f"http://{HOST}:{PORT}").rstrip("/")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "25"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
UPLOAD_RATE_LIMIT = int(os.environ.get("UPLOAD_RATE_LIMIT_PER_HOUR", "15"))

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY") or ""
BUCKET = "study-materials"

ACCESS_COOKIE = "stumat_sb_access"
REFRESH_COOKIE = "stumat_sb_refresh"

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
ALLOWED_BRANCHES = [
    "CSE", "ECE", "EEE", "Mechanical Engineering", "Civil Engineering",
    "Information Technology", "AI & ML", "Data Science", "Other",
]
ALLOWED_YEARS = ["1st Year", "2nd Year", "3rd Year", "4th Year", "Other"]
ALLOWED_UNITS = ["Unit 1", "Unit 2", "Unit 3", "Unit 4", "Unit 5", "All Units", "Other"]
ALLOWED_TYPES = [
    "Class Notes", "Important Questions", "Previous Question Papers",
    "Assignments", "Laboratory Materials", "PPT Presentations",
    "Reference Books (authorised)", "Study Guides", "Other",
]
AVATAR_COLORS = [
    "#dc2626", "#991b1b", "#b91c1c", "#e11d48", "#be123c",
    "#27272a", "#3f3f46", "#7f1d1d", "#ef4444", "#18181b",
]

_rate_buckets: dict[str, list[float]] = defaultdict(list)
HTTP = httpx.Client(
    timeout=25.0,
    limits=httpx.Limits(max_connections=30, max_keepalive_connections=20),
)
POOL = ThreadPoolExecutor(max_workers=10)


def check_rate_limit(key: str, limit: int, window: int = 3600) -> bool:
    now = time.time()
    bucket = [t for t in _rate_buckets[key] if now - t < window]
    if len(bucket) >= limit:
        _rate_buckets[key] = bucket
        return False
    bucket.append(now)
    _rate_buckets[key] = bucket
    return True


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or ""))


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name or "document"))
    return re.sub(r"\s+", " ", cleaned).strip()[:160] or "document"


def validate_file_magic(ext: str, content: bytes) -> bool:
    if not content:
        return False
    if ext == ".pdf":
        return content.startswith(b"%PDF-") or b"%PDF-" in content[:1024]
    if ext in (".docx", ".pptx"):
        return content.startswith(b"PK\x03\x04") or content.startswith(b"PK\x05\x06")
    if ext in (".doc", ".ppt"):
        return content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    return False


def sb_headers(token: Optional[str] = None, extra: Optional[dict] = None) -> dict:
    h = {"apikey": SUPABASE_KEY}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if extra:
        h.update(extra)
    return h


def sb_get(path: str, token: Optional[str] = None, params: Optional[dict] = None, count_exact: bool = False):
    extra = {"Prefer": "count=exact"} if count_exact else None
    r = HTTP.get(f"{SUPABASE_URL}/rest/v1/{path}", headers=sb_headers(token, extra), params=params)
    total = None
    if count_exact:
        cr = r.headers.get("content-range", "")
        if "/" in cr:
            tail = cr.split("/")[-1]
            if tail.isdigit():
                total = int(tail)
    return r, total


def sb_post(path: str, json_body: Any, token: Optional[str] = None, prefer: str = "return=representation"):
    return HTTP.post(
        f"{SUPABASE_URL}/rest/v1/{path}",
        headers=sb_headers(token, {"Prefer": prefer, "Content-Type": "application/json"}),
        json=json_body,
    )


def sb_patch(path: str, json_body: Any, token: Optional[str] = None, params: Optional[dict] = None, prefer: str = "return=representation"):
    return HTTP.patch(
        f"{SUPABASE_URL}/rest/v1/{path}",
        headers=sb_headers(token, {"Prefer": prefer, "Content-Type": "application/json"}),
        params=params,
        json=json_body,
    )


def sb_delete(path: str, token: Optional[str] = None, params: Optional[dict] = None):
    return HTTP.delete(f"{SUPABASE_URL}/rest/v1/{path}", headers=sb_headers(token), params=params)


def sb_rpc(fn: str, body: dict, token: Optional[str] = None):
    return HTTP.post(
        f"{SUPABASE_URL}/rest/v1/rpc/{fn}",
        headers=sb_headers(token, {"Content-Type": "application/json"}),
        json=body,
    )


def enrich_materials(mats: list[dict], token: Optional[str] = None, user_id: Optional[str] = None) -> list[dict]:
    if not mats:
        return []
    ids = list({m["id"] for m in mats})
    in_clause = f"({','.join(ids)})"
    uids = list({m["user_id"] for m in mats})

    f_rat = POOL.submit(sb_get, "ratings", token, {"select": "material_id,score", "material_id": f"in.{in_clause}"})
    f_com = POOL.submit(sb_get, "comments", token, {"select": "material_id", "material_id": f"in.{in_clause}"})
    f_prof = POOL.submit(sb_get, "contributor_profiles", None, {"select": "id,avatar_color", "id": f"in.({','.join(uids)})"}) if uids else None
    f_bm = POOL.submit(sb_get, "bookmarks", token, {"select": "material_id", "user_id": f"eq.{user_id}", "material_id": f"in.{in_clause}"}) if (user_id and token) else None

    r_map: dict[str, list[int]] = defaultdict(list)
    rr, _ = f_rat.result()
    if rr.status_code == 200:
        for row in rr.json():
            r_map[row["material_id"]].append(int(row["score"]))

    c_map: dict[str, int] = defaultdict(int)
    cr, _ = f_com.result()
    if cr.status_code == 200:
        for row in cr.json():
            c_map[row["material_id"]] += 1

    color_map: dict[str, str] = {}
    if f_prof:
        pr, _ = f_prof.result()
        if pr.status_code == 200:
            for p in pr.json():
                color_map[p["id"]] = p.get("avatar_color") or "#dc2626"

    bm_set = set()
    if f_bm:
        br, _ = f_bm.result()
        if br.status_code == 200:
            bm_set = {b["material_id"] for b in br.json()}

    out = []
    for raw in mats:
        m = dict(raw)
        m.pop("file_path", None)
        scores = r_map.get(m["id"], [])
        m["avg_rating"] = round(sum(scores) / len(scores), 1) if scores else 0.0
        m["rating_count"] = len(scores)
        m["comment_count"] = c_map.get(m["id"], 0)
        m["contributor_color"] = color_map.get(m["user_id"], "#dc2626")
        m["is_bookmarked"] = m["id"] in bm_set
        ext = Path(m.get("file_name") or "").suffix.lower()
        m["file_ext"] = ext.lstrip(".").upper() or "FILE"
        m["can_preview"] = ext == ".pdf"
        m["download_url"] = f"/api/materials/{m['id']}/download"
        m["preview_url"] = f"/api/materials/{m['id']}/preview" if ext == ".pdf" else ""
        out.append(m)
    return out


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

    def set_auth_cookies(self, access_token: str, refresh_token: str):
        sec = self.request.protocol == "https"
        self.set_cookie(ACCESS_COOKIE, access_token, expires_days=7, httponly=True, samesite="Lax", path="/", secure=sec)
        if refresh_token:
            self.set_cookie(REFRESH_COOKIE, refresh_token, expires_days=30, httponly=True, samesite="Lax", path="/", secure=sec)

    def clear_auth_cookies(self):
        self.clear_cookie(ACCESS_COOKIE, path="/")
        self.clear_cookie(REFRESH_COOKIE, path="/")

    def resolve_session(self) -> tuple[Optional[dict], Optional[str]]:
        if hasattr(self, "_cached_session"):
            return self._cached_session
        access = self.get_cookie(ACCESS_COOKIE)
        refresh = self.get_cookie(REFRESH_COOKIE)
        if not access and not refresh:
            self._cached_session = (None, None)
            return self._cached_session

        user_meta = None
        if access:
            r = HTTP.get(f"{SUPABASE_URL}/auth/v1/user", headers=sb_headers(access))
            if r.status_code == 200:
                user_meta = r.json()
        if not user_meta and refresh:
            rr = HTTP.post(
                f"{SUPABASE_URL}/auth/v1/token?grant_type=refresh_token",
                headers=sb_headers(None, {"Content-Type": "application/json"}),
                json={"refresh_token": refresh},
            )
            if rr.status_code == 200:
                tok = rr.json()
                access = tok["access_token"]
                self.set_auth_cookies(access, tok.get("refresh_token", refresh))
                user_meta = tok.get("user")

        if not user_meta:
            self._cached_session = (None, None)
            return self._cached_session

        uid = user_meta["id"]
        pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
        if pr.status_code != 200 or not pr.json():
            self._cached_session = (None, None)
            return self._cached_session
        prof = pr.json()[0]
        if not prof.get("is_active", True):
            self._cached_session = (None, None)
            return self._cached_session

        ar, _ = sb_get("admin_roles", access, {"select": "role", "user_id": f"eq.{uid}"})
        admin_role = ar.json()[0]["role"] if (ar.status_code == 200 and ar.json()) else None

        _, unread = sb_get("notifications", access, {"select": "id", "user_id": f"eq.{uid}", "is_read": "eq.false", "limit": "1"}, count_exact=True)

        user_dict = {
            "id": prof["id"],
            "full_name": prof["full_name"],
            "email": prof["email"],
            "college_name": prof.get("college_name", ""),
            "branch": prof.get("branch", "Other"),
            "year_of_study": prof.get("year_of_study", "1st Year"),
            "bio": prof.get("bio", ""),
            "favorite_subjects": prof.get("favorite_subjects", ""),
            "avatar_color": prof.get("avatar_color", "#dc2626"),
            "email_verified": bool(user_meta.get("email_confirmed_at")),
            "is_active": bool(prof.get("is_active", True)),
            "notify_downloads": bool(prof.get("notify_downloads", True)),
            "notify_new_materials": bool(prof.get("notify_new_materials", True)),
            "created_at": prof.get("created_at"),
            "is_admin": admin_role is not None,
            "admin_role": admin_role,
            "unread_notifications": unread or 0,
        }
        self._cached_session = (user_dict, access)
        return self._cached_session

    def current_user(self) -> Optional[dict]:
        return self.resolve_session()[0]

    def current_token(self) -> Optional[str]:
        return self.resolve_session()[1]

    def require_auth(self) -> tuple[Optional[dict], Optional[str]]:
        u, t = self.resolve_session()
        if not u or not t:
            self.send_error_json("Please sign in to continue.", 401)
            return None, None
        return u, t

    def require_admin(self) -> tuple[Optional[dict], Optional[str]]:
        u, t = self.require_auth()
        if not u:
            return None, None
        if not u.get("is_admin"):
            self.send_error_json("Administrator privileges are required.", 403)
            return None, None
        return u, t


# ---------------------------------------------------------------------------
# Public Config, Intro Sound, Stats, Catalog, Home, Community
# ---------------------------------------------------------------------------
class PublicConfigHandler(BaseAPIHandler):
    def get(self):
        google_enabled = False
        try:
            sr = HTTP.get(f"{SUPABASE_URL}/auth/v1/settings", headers=sb_headers(), timeout=5.0)
            if sr.status_code == 200:
                google_enabled = bool(sr.json().get("external", {}).get("google"))
        except Exception:
            pass
        self.send_json({
            "app_name": "STUMAT",
            "tagline": "Learn Together. Share Knowledge. Grow Together.",
            "database_mode": "supabase",
            "supabase_url": SUPABASE_URL,
            "google_enabled": google_enabled,
            "max_upload_mb": MAX_UPLOAD_MB,
            "allowed_extensions": sorted(ALLOWED_EXTENSIONS.keys()),
            "branches": ALLOWED_BRANCHES,
            "years": ALLOWED_YEARS,
            "units": ALLOWED_UNITS,
            "material_types": ALLOWED_TYPES,
            "current_year": datetime.now().year,
        })


class IntroSoundHandler(BaseAPIHandler):
    def get(self):
        self.send_json({"url": None, "filename": None})


class StatsHandler(BaseAPIHandler):
    def get(self):
        _, students = sb_get("contributor_profiles", None, {"select": "id", "limit": "1"}, count_exact=True)
        _, colleges = sb_get("colleges", None, {"select": "id", "is_active": "eq.true", "limit": "1"}, count_exact=True)
        _, departments = sb_get("departments", None, {"select": "id", "is_active": "eq.true", "limit": "1"}, count_exact=True)
        mr, approved = sb_get("materials", None, {"select": "download_count", "approval_status": "eq.approved"}, count_exact=True)
        dl_sum = sum(int(x.get("download_count") or 0) for x in (mr.json() if mr.status_code == 200 else []))
        self.send_json({
            "total_students": students or 0,
            "total_materials": approved or 0,
            "pending_materials": 0,
            "total_colleges": colleges or 0,
            "total_departments": departments or 0,
            "total_downloads": dl_sum,
        })


class CatalogHandler(BaseAPIHandler):
    def get(self):
        c_r, _ = sb_get("colleges", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
        d_r, _ = sb_get("departments", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
        s_r, _ = sb_get("subjects", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
        m_r, _ = sb_get("materials", None, {"select": "upload_year", "approval_status": "eq.approved"})
        years = sorted({int(x["upload_year"]) for x in (m_r.json() if m_r.status_code == 200 else []) if x.get("upload_year")}, reverse=True)
        cy = datetime.now().year
        if cy not in years:
            years.insert(0, cy)
        self.send_json({
            "colleges": c_r.json() if c_r.status_code == 200 else [],
            "departments": d_r.json() if d_r.status_code == 200 else [],
            "subjects": s_r.json() if s_r.status_code == 200 else [],
            "upload_years": years,
            "branches": ALLOWED_BRANCHES,
            "years": ALLOWED_YEARS,
            "units": ALLOWED_UNITS,
            "material_types": ALLOWED_TYPES,
        })


class HomeHandler(BaseAPIHandler):
    def get(self):
        user, tok = self.resolve_session()
        uid = user["id"] if user else None

        f_stu = POOL.submit(sb_get, "contributor_profiles", None, {"select": "id", "limit": "1"}, True)
        f_col = POOL.submit(sb_get, "colleges", None, {"select": "id", "is_active": "eq.true", "limit": "1"}, True)
        f_all = POOL.submit(sb_get, "materials", tok, {"select": "*", "approval_status": "eq.approved", "order": "created_at.desc"}, True)
        f_dept = POOL.submit(sb_get, "departments", None, {"select": "name,code,description", "is_active": "eq.true", "order": "name.asc"})

        _, students = f_stu.result()
        _, colleges = f_col.result()
        all_r, approved = f_all.result()
        dept_r, _ = f_dept.result()

        all_mats = all_r.json() if all_r.status_code == 200 else []
        dl_sum = sum(int(x.get("download_count") or 0) for x in all_mats)

        rec_raw = all_mats[:6]
        top_raw = sorted(all_mats, key=lambda x: (-(int(x.get("download_count") or 0)), x.get("created_at", "")))[:6]
        union_raw = list({m["id"]: m for m in (rec_raw + top_raw)}.values())
        enriched_map = {m["id"]: m for m in enrich_materials(union_raw, tok, uid)}

        sub_agg: dict[tuple[str, str], dict] = {}
        dept_counts: dict[str, int] = defaultdict(int)
        for x in all_mats:
            dept_counts[x["branch"]] += 1
            k = (x["subject_name"], x["branch"])
            sub_agg.setdefault(k, {"subject_name": x["subject_name"], "branch": x["branch"], "material_count": 0, "total_downloads": 0})
            sub_agg[k]["material_count"] += 1
            sub_agg[k]["total_downloads"] += int(x.get("download_count") or 0)
        popular_subjects = sorted(sub_agg.values(), key=lambda z: (-z["total_downloads"], -z["material_count"]))[:8]

        depts = []
        for d in (dept_r.json() if dept_r.status_code == 200 else []):
            d["material_count"] = dept_counts.get(d["name"], 0)
            depts.append(d)
        depts.sort(key=lambda z: (-z["material_count"], z["name"]))

        self.send_json({
            "stats": {
                "total_students": students or 0,
                "total_materials": approved or len(all_mats),
                "total_colleges": colleges or 0,
                "total_downloads": dl_sum,
            },
            "recent_materials": [enriched_map[m["id"]] for m in rec_raw if m["id"] in enriched_map],
            "most_downloaded": [enriched_map[m["id"]] for m in top_raw if m["id"] in enriched_map],
            "popular_subjects": popular_subjects,
            "departments": depts,
            "top_contributors": [],
        })


class CommunityHandler(BaseAPIHandler):
    def get(self):
        mr, _ = sb_get("materials", None, {"select": "id,user_id,student_name,college_name,branch,year_of_study,subject_name,download_count,created_at", "approval_status": "eq.approved"})
        mats = mr.json() if mr.status_code == 200 else []
        pr, _ = sb_get("contributor_profiles", None, {"select": "id,full_name,college_name,branch,year_of_study,avatar_color"})
        profs = {p["id"]: p for p in (pr.json() if pr.status_code == 200 else [])}

        rr, _ = sb_get("ratings", None, {"select": "material_id,score"})
        rat_by_mat: dict[str, list[int]] = defaultdict(list)
        for row in (rr.json() if rr.status_code == 200 else []):
            rat_by_mat[row["material_id"]].append(int(row["score"]))

        lb: dict[str, dict] = {}
        col_agg: dict[str, dict] = {}
        sub_agg: dict[tuple[str, str], dict] = {}
        for m in mats:
            uid = m["user_id"]
            p = profs.get(uid, {})
            entry = lb.setdefault(uid, {
                "id": uid,
                "full_name": p.get("full_name") or m["student_name"],
                "college_name": p.get("college_name") or m["college_name"],
                "branch": p.get("branch") or m["branch"],
                "year_of_study": p.get("year_of_study") or m["year_of_study"],
                "avatar_color": p.get("avatar_color") or "#dc2626",
                "upload_count": 0, "total_downloads": 0, "_scores": [], "last_upload_at": m["created_at"],
            })
            entry["upload_count"] += 1
            entry["total_downloads"] += int(m.get("download_count") or 0)
            entry["_scores"].extend(rat_by_mat.get(m["id"], []))
            if m["created_at"] > entry["last_upload_at"]:
                entry["last_upload_at"] = m["created_at"]

            ce = col_agg.setdefault(m["college_name"], {"college_name": m["college_name"], "material_count": 0, "total_downloads": 0, "_u": set()})
            ce["material_count"] += 1
            ce["total_downloads"] += int(m.get("download_count") or 0)
            ce["_u"].add(uid)

            se = sub_agg.setdefault((m["subject_name"], m["branch"]), {"subject_name": m["subject_name"], "branch": m["branch"], "material_count": 0, "total_downloads": 0})
            se["material_count"] += 1
            se["total_downloads"] += int(m.get("download_count") or 0)

        leaderboard = []
        for e in lb.values():
            scores = e.pop("_scores")
            e["avg_rating"] = round(sum(scores) / len(scores), 1) if scores else None
            leaderboard.append(e)
        leaderboard.sort(key=lambda z: (-z["upload_count"], -z["total_downloads"]))
        recently_active = sorted(leaderboard, key=lambda z: z["last_upload_at"], reverse=True)[:8]

        colleges_lib = sorted(
            [{"college_name": v["college_name"], "material_count": v["material_count"], "total_downloads": v["total_downloads"], "contributor_count": len(v["_u"])} for v in col_agg.values()],
            key=lambda z: (-z["material_count"], -z["total_downloads"]),
        )[:20]
        subjects_lib = sorted(sub_agg.values(), key=lambda z: (-z["material_count"], -z["total_downloads"]))[:24]

        self.send_json({
            "leaderboard": leaderboard[:15],
            "recently_active": recently_active,
            "colleges_library": colleges_lib,
            "subjects_library": subjects_lib,
        })


# ---------------------------------------------------------------------------
# Auth & Profile (Supabase Auth)
# ---------------------------------------------------------------------------
class RegisterHandler(BaseAPIHandler):
    def post(self):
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

        color = AVATAR_COLORS[sum(ord(c) for c in email) % len(AVATAR_COLORS)]
        r = HTTP.post(
            f"{SUPABASE_URL}/auth/v1/signup",
            headers=sb_headers(None, {"Content-Type": "application/json"}),
            json={
                "email": email,
                "password": password,
                "data": {
                    "full_name": full_name,
                    "college_name": college_name,
                    "branch": branch,
                    "year_of_study": year_of_study,
                    "avatar_color": color,
                },
            },
        )
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code >= 400:
            return self.send_error_json(body.get("msg") or body.get("error_description") or body.get("message") or "Registration failed.", r.status_code)

        access = body.get("access_token")
        refresh = body.get("refresh_token", "")
        if access:
            self.set_auth_cookies(access, refresh)
            uid = body["user"]["id"]
            sb_post("colleges", {"name": college_name, "code": "".join(w[0] for w in re.findall(r"[A-Za-z]+", college_name)[:4]).upper()}, access, "resolution=ignore-duplicates,return=minimal")
            sb_post("notifications", {
                "user_id": uid, "type": "welcome", "title": "Welcome to STUMAT!",
                "message": "Your Supabase-backed student account is ready. Explore and share notes instantly.",
                "link": "#/dashboard",
            }, access, "return=minimal")
            user_safe = {
                "id": uid, "full_name": full_name, "email": email, "college_name": college_name,
                "branch": branch, "year_of_study": year_of_study, "bio": "", "favorite_subjects": "",
                "avatar_color": color, "email_verified": bool(body["user"].get("email_confirmed_at")),
                "is_active": True, "notify_downloads": True, "notify_new_materials": True,
                "is_admin": False, "admin_role": None, "unread_notifications": 1,
            }
            return self.send_json({"message": "Account created on Supabase!", "user": user_safe, "email_sent": True}, 201)

        # Supabase email confirmation required
        return self.send_json({
            "message": "Account created! Please check your email inbox to confirm your Supabase account, then sign in.",
            "user": None,
            "email_sent": True,
            "confirmation_required": True,
        }, 201)


class LoginHandler(BaseAPIHandler):
    def post(self):
        data = self.get_json_body()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not email or not password:
            return self.send_error_json("Email and password are required.")

        r = HTTP.post(
            f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
            headers=sb_headers(None, {"Content-Type": "application/json"}),
            json={"email": email, "password": password},
        )
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not body.get("access_token"):
            msg = body.get("error_description") or body.get("msg") or "Invalid email or password."
            return self.send_error_json(msg, 401)

        access = body["access_token"]
        self.set_auth_cookies(access, body.get("refresh_token", ""))
        uid = body["user"]["id"]
        pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
        if pr.status_code != 200 or not pr.json():
            self.clear_auth_cookies()
            return self.send_error_json("Profile not found.", 404)
        prof = pr.json()[0]
        if not prof.get("is_active", True):
            self.clear_auth_cookies()
            return self.send_error_json("Your account has been suspended.", 403)
        ar, _ = sb_get("admin_roles", access, {"select": "role", "user_id": f"eq.{uid}"})
        admin_role = ar.json()[0]["role"] if (ar.status_code == 200 and ar.json()) else None
        _, unread = sb_get("notifications", access, {"select": "id", "user_id": f"eq.{uid}", "is_read": "eq.false", "limit": "1"}, count_exact=True)
        user_safe = {
            **{k: prof.get(k) for k in ("id", "full_name", "email", "college_name", "branch", "year_of_study", "bio", "favorite_subjects", "avatar_color", "created_at")},
            "email_verified": bool(body["user"].get("email_confirmed_at")),
            "is_active": True,
            "notify_downloads": bool(prof.get("notify_downloads", True)),
            "notify_new_materials": bool(prof.get("notify_new_materials", True)),
            "is_admin": admin_role is not None,
            "admin_role": admin_role,
            "unread_notifications": unread or 0,
        }
        self.send_json({"message": f"Welcome back, {prof['full_name']}!", "user": user_safe})


class LogoutHandler(BaseAPIHandler):
    def post(self):
        tok = self.current_token()
        if tok:
            try:
                HTTP.post(f"{SUPABASE_URL}/auth/v1/logout", headers=sb_headers(tok))
            except Exception:
                pass
        self.clear_auth_cookies()
        self.send_json({"message": "Logged out successfully."})


class MeHandler(BaseAPIHandler):
    def get(self):
        u, _ = self.resolve_session()
        self.send_json({"user": u})


class ForgotPasswordHandler(BaseAPIHandler):
    def post(self):
        email = (self.get_json_body().get("email") or "").strip().lower()
        if not is_valid_email(email):
            return self.send_error_json("Please enter a valid email address.")
        HTTP.post(
            f"{SUPABASE_URL}/auth/v1/recover",
            headers=sb_headers(None, {"Content-Type": "application/json"}),
            json={"email": email},
        )
        self.send_json({"message": "If an account exists for that email, Supabase has sent a password reset email."})


class VerifyStubHandler(BaseAPIHandler):
    def post(self):
        self.send_json({"message": "Email verification is managed directly by Supabase Auth."})


class ResendVerificationHandler(BaseAPIHandler):
    def post(self):
        email = (self.get_json_body().get("email") or "").strip().lower()
        if not is_valid_email(email):
            return self.send_error_json("Please enter your valid email address first.")
        r = HTTP.post(
            f"{SUPABASE_URL}/auth/v1/resend",
            headers=sb_headers(None, {"Content-Type": "application/json"}),
            json={"type": "signup", "email": email},
        )
        if r.status_code >= 400:
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            return self.send_error_json(body.get("msg") or body.get("error_description") or "Could not resend confirmation email.", r.status_code)
        self.send_json({"message": "Confirmation email resent! Please check your inbox (and spam folder)."})


class GoogleOAuthStartHandler(BaseAPIHandler):
    def get(self):
        try:
            sr = HTTP.get(f"{SUPABASE_URL}/auth/v1/settings", headers=sb_headers(), timeout=5.0)
            enabled = sr.status_code == 200 and bool(sr.json().get("external", {}).get("google"))
        except Exception:
            enabled = False
        if not enabled:
            self.redirect("/#/login?oauth_error=google_not_enabled")
            return
        base = f"{self.request.protocol}://{self.request.host}" if self.request.host else APP_BASE_URL
        redirect_to = quote(f"{base}/auth/callback", safe="")
        self.redirect(f"{SUPABASE_URL}/auth/v1/authorize?provider=google&redirect_to={redirect_to}")


class OAuthCallbackHandler(tornado.web.RequestHandler):
    def get(self):
        html = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <title>Signing you in — STUMAT</title>
  <style>
    body{margin:0;height:100vh;display:grid;place-items:center;background:#050507;color:#fafafa;font-family:Inter,system-ui,sans-serif;}
    .box{padding:32px;border-radius:18px;border:1px solid #3d2228;background:#0f0f13;text-align:center;max-width:420px;}
    h2{margin:0 0 8px;color:#ef4444;}
    p{color:#a1a1aa;font-size:14px;}
  </style>
</head>
<body>
  <div class="box"><h2 id="t">Completing Google Sign-In...</h2><p id="m">Securing your session on STUMAT.</p></div>
  <script>
    (async function () {
      const hash = new URLSearchParams(window.location.hash.replace(/^#/, ''));
      const query = new URLSearchParams(window.location.search);
      const err = hash.get('error_description') || query.get('error_description') || hash.get('error') || query.get('error');
      if (err) {
        window.location.replace('/#/login?oauth_error=' + encodeURIComponent(err));
        return;
      }
      const access = hash.get('access_token');
      const refresh = hash.get('refresh_token') || '';
      if (!access) {
        window.location.replace('/#/login?oauth_error=' + encodeURIComponent('No access token returned from Google sign-in.'));
        return;
      }
      try {
        const res = await fetch('/api/auth/session', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({access_token: access, refresh_token: refresh})
        });
        if (!res.ok) {
          const d = await res.json().catch(() => ({}));
          window.location.replace('/#/login?oauth_error=' + encodeURIComponent(d.error || 'Could not establish session.'));
          return;
        }
        window.location.replace('/#/dashboard');
      } catch (e) {
        window.location.replace('/#/login?oauth_error=' + encodeURIComponent('Network error finishing sign-in.'));
      }
    })();
  </script>
</body>
</html>"""
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.finish(html)


class OAuthSessionHandler(BaseAPIHandler):
    def post(self):
        d = self.get_json_body()
        access = (d.get("access_token") or "").strip()
        refresh = (d.get("refresh_token") or "").strip()
        if not access:
            return self.send_error_json("Access token is required.")
        ur = HTTP.get(f"{SUPABASE_URL}/auth/v1/user", headers=sb_headers(access))
        if ur.status_code != 200:
            return self.send_error_json("Invalid or expired OAuth token.", 401)
        user_meta = ur.json()
        self.set_auth_cookies(access, refresh)
        uid = user_meta["id"]
        pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
        prof = pr.json()[0] if (pr.status_code == 200 and pr.json()) else {
            "id": uid, "email": user_meta.get("email", ""),
            "full_name": (user_meta.get("user_metadata") or {}).get("full_name") or user_meta.get("email", "").split("@")[0],
            "college_name": "", "branch": "Other", "year_of_study": "1st Year", "avatar_color": "#dc2626",
        }
        self.send_json({"message": "Signed in with Google!", "user": prof})


class ProfileHandler(BaseAPIHandler):
    def put(self):
        u, tok = self.require_auth()
        if not u:
            return
        d = self.get_json_body()
        patch = {
            "full_name": (d.get("full_name") or u["full_name"]).strip(),
            "college_name": (d.get("college_name") or u["college_name"]).strip(),
            "branch": (d.get("branch") or u["branch"]).strip(),
            "year_of_study": (d.get("year_of_study") or u["year_of_study"]).strip(),
            "bio": (d.get("bio") if "bio" in d else u["bio"]).strip()[:400],
            "favorite_subjects": (d.get("favorite_subjects") if "favorite_subjects" in d else u["favorite_subjects"]).strip()[:300],
            "notify_downloads": bool(d.get("notify_downloads", u["notify_downloads"])),
            "notify_new_materials": bool(d.get("notify_new_materials", u["notify_new_materials"])),
        }
        r = sb_patch("profiles", patch, tok, {"id": f"eq.{u['id']}"})
        if r.status_code not in (200, 204):
            return self.send_error_json("Failed to update profile.", 400)
        u.update(patch)
        self.send_json({"message": "Profile updated successfully.", "user": u})


class ProfilePasswordHandler(BaseAPIHandler):
    def put(self):
        u, tok = self.require_auth()
        if not u:
            return
        d = self.get_json_body()
        new_pw = d.get("new_password") or ""
        confirm_pw = d.get("confirm_password") or ""
        if len(new_pw) < 8 or new_pw != confirm_pw:
            return self.send_error_json("New passwords must match and be at least 8 characters.")
        r = HTTP.put(
            f"{SUPABASE_URL}/auth/v1/user",
            headers=sb_headers(tok, {"Content-Type": "application/json"}),
            json={"password": new_pw},
        )
        if r.status_code != 200:
            return self.send_error_json("Could not update password.", 400)
        self.send_json({"message": "Password changed successfully."})


class ProfileHistoryHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_auth()
        if not u:
            return
        dl_r, _ = sb_get("downloads", tok, {"select": "material_id,created_at", "user_id": f"eq.{u['id']}", "order": "created_at.desc", "limit": "25"})
        dl_ids = [x["material_id"] for x in (dl_r.json() if dl_r.status_code == 200 else [])]
        downloads = []
        if dl_ids:
            mr, _ = sb_get("materials", tok, {"select": "*", "id": f"in.({','.join(set(dl_ids))})"})
            by_id = {m["id"]: m for m in enrich_materials(mr.json() if mr.status_code == 200 else [], tok, u["id"])}
            downloads = [by_id[mid] for mid in dl_ids if mid in by_id]

        vr, _ = sb_get("user_views", tok, {"select": "material_id,viewed_at", "user_id": f"eq.{u['id']}", "order": "viewed_at.desc", "limit": "12"})
        v_ids = [x["material_id"] for x in (vr.json() if vr.status_code == 200 else [])]
        viewed = []
        if v_ids:
            mr2, _ = sb_get("materials", tok, {"select": "*", "id": f"in.({','.join(set(v_ids))})"})
            by_id2 = {m["id"]: m for m in enrich_materials(mr2.json() if mr2.status_code == 200 else [], tok, u["id"])}
            viewed = [by_id2[mid] for mid in v_ids if mid in by_id2]
        self.send_json({"downloads": downloads, "recently_viewed": viewed})


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class DashboardHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_auth()
        if not u:
            return
        uid = u["id"]
        my_r, _ = sb_get("materials", tok, {"select": "*", "user_id": f"eq.{uid}", "order": "created_at.desc"})
        my_all = my_r.json() if my_r.status_code == 200 else []
        bm_r, bm_count = sb_get("bookmarks", tok, {"select": "material_id", "user_id": f"eq.{uid}", "order": "created_at.desc", "limit": "4"}, count_exact=True)
        bm_ids = [x["material_id"] for x in (bm_r.json() if bm_r.status_code == 200 else [])]
        bm_mats = []
        if bm_ids:
            bmm, _ = sb_get("materials", tok, {"select": "*", "id": f"in.({','.join(bm_ids)})"})
            bm_mats = enrich_materials(bmm.json() if bmm.status_code == 200 else [], tok, uid)

        nr, _ = sb_get("notifications", tok, {"select": "*", "user_id": f"eq.{uid}", "order": "created_at.desc", "limit": "6"})
        _, unread = sb_get("notifications", tok, {"select": "id", "user_id": f"eq.{uid}", "is_read": "eq.false", "limit": "1"}, count_exact=True)
        rec_r, _ = sb_get("materials", tok, {"select": "*", "approval_status": "eq.approved", "order": "created_at.desc", "limit": "6"})
        rm_r, _ = sb_get("materials", tok, {"select": "*", "approval_status": "eq.approved", "branch": f"eq.{u['branch']}", "user_id": f"neq.{uid}", "order": "download_count.desc", "limit": "4"})

        self.send_json({
            "stats": {
                "total_uploads": len(my_all),
                "approved_uploads": sum(1 for m in my_all if m["approval_status"] == "approved"),
                "pending_uploads": sum(1 for m in my_all if m["approval_status"] == "pending"),
                "rejected_uploads": sum(1 for m in my_all if m["approval_status"] == "rejected"),
                "total_downloads": sum(int(m.get("download_count") or 0) for m in my_all),
                "bookmarks_count": bm_count or 0,
                "unread_notifications": unread or 0,
            },
            "recent_materials": enrich_materials(rec_r.json() if rec_r.status_code == 200 else [], tok, uid),
            "my_recent_uploads": enrich_materials(my_all[:5], tok, uid),
            "bookmarks": bm_mats,
            "notifications": nr.json() if nr.status_code == 200 else [],
            "recommended": enrich_materials(rm_r.json() if rm_r.status_code == 200 else [], tok, uid),
        })


# ---------------------------------------------------------------------------
# Materials CRUD, Search, Upload, Download & Preview (Supabase Storage)
# ---------------------------------------------------------------------------
class MaterialsListCreateHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.resolve_session()
        uid = u["id"] if u else None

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
        page = max(1, int(self.get_argument("page", "1") or 1))
        limit = min(48, max(1, int(self.get_argument("limit", "12") or 12)))

        params: dict[str, Any] = {"select": "*", "approval_status": "eq.approved"}
        if q:
            like = f"*{q}*"
            params["or"] = f"(material_title.ilike.{like},subject_name.ilike.{like},subject_code.ilike.{like},college_name.ilike.{like},description.ilike.{like},branch.ilike.{like},student_name.ilike.{like})"
        if subject:
            params["subject_name"] = f"ilike.*{subject}*"
        if subject_code:
            params["subject_code"] = f"ilike.*{subject_code}*"
        if college:
            params["college_name"] = f"ilike.*{college}*"
        if branch:
            params["branch"] = f"eq.{branch}"
        if year_of_study:
            params["year_of_study"] = f"eq.{year_of_study}"
        if semester:
            params["semester"] = f"eq.{semester}"
        if unit:
            params["unit_number"] = f"eq.{unit}"
        if material_type:
            params["material_type"] = f"eq.{material_type}"
        if upload_year.isdigit():
            params["upload_year"] = f"eq.{upload_year}"
        if collection == "exam_prep":
            params["material_type"] = "in.(Important Questions,Previous Question Papers,Study Guides)"

        if sort == "downloads":
            params["order"] = "download_count.desc,created_at.desc"
        else:
            params["order"] = "created_at.desc"

        r, total = sb_get("materials", tok, params, count_exact=True)
        items = enrich_materials(r.json() if r.status_code == 200 else [], tok, uid)
        if sort == "rating":
            items.sort(key=lambda z: (-z["avg_rating"], -z["download_count"]))
        total_n = total if total is not None else len(items)
        start = (page - 1) * limit
        page_items = items[start:start + limit]

        self.send_json({
            "items": page_items,
            "total": total_n,
            "page": page,
            "limit": limit,
            "total_pages": max(1, (total_n + limit - 1) // limit),
        })

    def post(self):
        u, tok = self.require_auth()
        if not u:
            return
        if not check_rate_limit(f"upload:{u['id']}", UPLOAD_RATE_LIMIT, 3600):
            return self.send_error_json(f"Upload limit reached ({UPLOAD_RATE_LIMIT}/hr).", 429)

        def field(name, default=""):
            vals = self.request.arguments.get(name)
            return vals[0].decode("utf-8", errors="ignore").strip() if vals else default

        student_name = field("student_name") or u["full_name"]
        college_name = field("college_name") or u["college_name"]
        branch = field("branch") or u["branch"]
        year_of_study = field("year_of_study") or u["year_of_study"]
        subject_name = field("subject_name")
        subject_code = field("subject_code")
        semester = field("semester") or "Semester 1"
        unit_number = field("unit_number")
        material_type = field("material_type")
        material_title = field("material_title")
        description = field("description")[:1500]
        perm = field("permission_confirmed")
        try:
            upload_year = int(field("upload_year") or datetime.now().year)
        except ValueError:
            upload_year = datetime.now().year

        if not all([student_name, college_name, branch, year_of_study, subject_name, unit_number, material_type, material_title]):
            return self.send_error_json("Please fill in all mandatory fields across Sections A, B, and C.")
        if perm not in ("true", "1", "yes", "on"):
            return self.send_error_json("Please confirm permission to share this material.")

        files = self.request.files.get("file")
        if not files:
            return self.send_error_json("Please attach a study document (PDF, DOC, DOCX, PPT, or PPTX).")

        up = files[0]
        raw_name = up.get("filename") or "document.pdf"
        body: bytes = up.get("body") or b""
        ext = Path(raw_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return self.send_error_json("Unsupported format. Allowed: PDF, DOC, DOCX, PPT, PPTX.")
        if len(body) == 0 or len(body) > MAX_UPLOAD_BYTES:
            return self.send_error_json(f"File must be between 1 byte and {MAX_UPLOAD_MB} MB.")
        if not validate_file_magic(ext, body):
            return self.send_error_json("File contents do not match the declared file type.")

        mat_id = str(uuid.uuid4())
        safe_name = sanitize_filename(raw_name)
        supa_path = f"{u['id']}/{mat_id}{ext}"
        mime = ALLOWED_EXTENSIONS[ext]

        # Upload directly to private Supabase Storage bucket
        sr = HTTP.post(
            f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{supa_path}",
            headers=sb_headers(tok, {"Content-Type": mime, "x-upsert": "true"}),
            content=body,
        )
        if sr.status_code not in (200, 201):
            return self.send_error_json(f"Supabase Storage upload failed: {sr.text[:200]}", 500)

        payload = {
            "id": mat_id, "user_id": u["id"], "student_name": student_name,
            "college_name": college_name, "branch": branch, "year_of_study": year_of_study,
            "subject_name": subject_name, "subject_code": subject_code, "semester": semester,
            "unit_number": unit_number, "material_type": material_type,
            "material_title": material_title, "description": description,
            "upload_year": upload_year, "file_path": supa_path, "file_name": safe_name,
            "file_size": len(body), "mime_type": mime, "approval_status": "approved",
        }
        mr = sb_post("materials", payload, tok)
        if mr.status_code not in (200, 201):
            HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{supa_path}", headers=sb_headers(tok))
            return self.send_error_json(f"Database insert failed: {mr.text[:200]}", 500)

        sb_post("colleges", {"name": college_name, "code": "".join(w[0] for w in re.findall(r"[A-Za-z]+", college_name)[:4]).upper()}, tok, "resolution=ignore-duplicates,return=minimal")
        sb_post("subjects", {"name": subject_name, "code": subject_code, "department_name": branch, "semester": semester}, tok, "resolution=ignore-duplicates,return=minimal")
        sb_post("notifications", {
            "user_id": u["id"], "type": "approved", "title": "Material Published!",
            "message": f"\"{material_title}\" is now live on STUMAT (Supabase) for all students.",
            "link": f"#/material/{mat_id}",
        }, tok, "return=minimal")
        sb_post("activity_logs", {
            "actor_id": u["id"], "actor_name": student_name, "action": "upload_published",
            "entity_type": "material", "entity_id": mat_id, "summary": f"Published \"{material_title}\" to Supabase",
        }, tok, "return=minimal")

        enriched = enrich_materials(mr.json(), tok, u["id"])[0]
        self.send_json({"message": "Material published! It is now live on STUMAT for all students.", "material": enriched}, 201)


class MaterialSuggestionsHandler(BaseAPIHandler):
    def get(self):
        q = (self.get_argument("q", "") or "").strip()
        if not q:
            return self.send_json({"suggestions": []})
        like = f"*{q}*"
        r, _ = sb_get("materials", None, {
            "select": "material_title,subject_name,subject_code,college_name",
            "approval_status": "eq.approved",
            "or": f"(material_title.ilike.{like},subject_name.ilike.{like},subject_code.ilike.{like},college_name.ilike.{like})",
            "limit": "12",
        })
        suggestions, seen = [], set()
        ql = q.lower()
        for row in (r.json() if r.status_code == 200 else []):
            for field, kind in (("subject_name", "Subject"), ("material_title", "Title"), ("subject_code", "Code"), ("college_name", "College")):
                val = (row.get(field) or "").strip()
                if val and ql in val.lower() and (kind, val.lower()) not in seen:
                    seen.add((kind, val.lower()))
                    suggestions.append({"text": val, "kind": kind})
        self.send_json({"suggestions": suggestions[:10]})


class MyUploadsHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_auth()
        if not u:
            return
        flt = (self.get_argument("status", "") or "").strip()
        all_r, _ = sb_get("materials", tok, {"select": "*", "user_id": f"eq.{u['id']}", "order": "created_at.desc"})
        all_items = all_r.json() if all_r.status_code == 200 else []
        summary = {
            "total": len(all_items),
            "approved": sum(1 for m in all_items if m["approval_status"] == "approved"),
            "pending": sum(1 for m in all_items if m["approval_status"] == "pending"),
            "rejected": sum(1 for m in all_items if m["approval_status"] == "rejected"),
            "total_downloads": sum(int(m.get("download_count") or 0) for m in all_items),
        }
        filtered = [m for m in all_items if not flt or m["approval_status"] == flt]
        self.send_json({"items": enrich_materials(filtered, tok, u["id"]), "summary": summary})


class MaterialDetailHandler(BaseAPIHandler):
    def get(self, material_id: str):
        u, tok = self.resolve_session()
        uid = u["id"] if u else None
        is_admin = bool(u and u.get("is_admin"))

        mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
        if mr.status_code != 200 or not mr.json():
            return self.send_error_json("Material not found.", 404)
        raw = mr.json()[0]

        if raw["approval_status"] == "approved":
            sb_rpc("increment_material_view", {"p_material_id": material_id}, tok)
            if uid and tok:
                sb_post("user_views", {"user_id": uid, "material_id": material_id}, tok, "resolution=merge-duplicates,return=minimal")

        mat = enrich_materials([raw], tok, uid)[0]
        mat["can_manage"] = bool(uid and (raw["user_id"] == uid or is_admin))
        mat["can_access_file"] = bool(uid)

        user_rating = 0
        if uid and tok:
            ur, _ = sb_get("ratings", tok, {"select": "score", "material_id": f"eq.{material_id}", "user_id": f"eq.{uid}"})
            if ur.status_code == 200 and ur.json():
                user_rating = int(ur.json()[0]["score"])
        mat["user_rating"] = user_rating

        cr, _ = sb_get("comments", tok, {"select": "*", "material_id": f"eq.{material_id}", "order": "helpful_count.desc,created_at.desc"})
        c_rows = cr.json() if cr.status_code == 200 else []
        cuids = list({x["user_id"] for x in c_rows})
        profs = {}
        if cuids:
            pr, _ = sb_get("contributor_profiles", None, {"select": "*", "id": f"in.({','.join(cuids)})"})
            profs = {p["id"]: p for p in (pr.json() if pr.status_code == 200 else [])}
        voted = set()
        if uid and tok and c_rows:
            vr, _ = sb_get("comment_helpful_votes", tok, {"select": "comment_id", "user_id": f"eq.{uid}", "comment_id": f"in.({','.join(x['id'] for x in c_rows)})"})
            voted = {v["comment_id"] for v in (vr.json() if vr.status_code == 200 else [])}

        comments = []
        for c in c_rows:
            p = profs.get(c["user_id"], {})
            comments.append({
                "id": c["id"], "material_id": c["material_id"], "user_id": c["user_id"],
                "content": c["content"], "helpful_count": c.get("helpful_count", 0), "created_at": c["created_at"],
                "full_name": p.get("full_name", "Student"), "college_name": p.get("college_name", ""),
                "branch": p.get("branch", ""), "year_of_study": p.get("year_of_study", ""),
                "avatar_color": p.get("avatar_color", "#dc2626"),
                "user_helpful": c["id"] in voted,
                "can_delete": False,
            })

        rel_r, _ = sb_get("materials", tok, {
            "select": "*", "approval_status": "eq.approved", "id": f"neq.{material_id}",
            "or": f"(subject_name.eq.{raw['subject_name']},branch.eq.{raw['branch']})",
            "order": "download_count.desc", "limit": "4",
        })
        related = enrich_materials(rel_r.json() if rel_r.status_code == 200 else [], tok, uid)
        self.send_json({"material": mat, "comments": comments, "related": related})

    def put(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
        if mr.status_code != 200 or not mr.json():
            return self.send_error_json("Material not found.", 404)
        row = mr.json()[0]
        if row["user_id"] != u["id"] and not u.get("is_admin"):
            return self.send_error_json("You can only edit your own materials.", 403)

        ct = self.request.headers.get("Content-Type", "")
        is_mp = "multipart/form-data" in ct
        if is_mp:
            def gf(k, d=""):
                v = self.request.arguments.get(k)
                return v[0].decode("utf-8", errors="ignore").strip() if v else d
            patch = {k: gf(k, row[k]) for k in ("material_title", "subject_name", "subject_code", "semester", "unit_number", "material_type", "branch", "year_of_study", "college_name", "description")}
        else:
            d = self.get_json_body()
            patch = {k: d.get(k, row[k]) for k in ("material_title", "subject_name", "subject_code", "semester", "unit_number", "material_type", "branch", "year_of_study", "college_name", "description")}

        if is_mp and self.request.files.get("file"):
            up = self.request.files["file"][0]
            raw_name = up.get("filename") or "document.pdf"
            body = up.get("body") or b""
            ext = Path(raw_name).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS or not validate_file_magic(ext, body) or len(body) > MAX_UPLOAD_BYTES:
                return self.send_error_json("Invalid replacement document.")
            new_path = f"{row['user_id']}/{uuid.uuid4()}{ext}"
            sr = HTTP.post(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{new_path}", headers=sb_headers(tok, {"Content-Type": ALLOWED_EXTENSIONS[ext], "x-upsert": "true"}), content=body)
            if sr.status_code not in (200, 201):
                return self.send_error_json("Storage upload failed.", 500)
            HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{row['file_path']}", headers=sb_headers(tok))
            patch.update({"file_path": new_path, "file_name": sanitize_filename(raw_name), "file_size": len(body), "mime_type": ALLOWED_EXTENSIONS[ext]})

        if not u.get("is_admin") and row["approval_status"] == "rejected":
            patch["approval_status"] = "approved"
            patch["rejection_reason"] = ""

        pr = sb_patch("materials", patch, tok, {"id": f"eq.{material_id}"})
        if pr.status_code != 200:
            return self.send_error_json("Failed to update material.", 400)
        self.send_json({"message": "Material updated successfully.", "material": enrich_materials(pr.json(), tok, u["id"])[0]})

    def delete(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        mr, _ = sb_get("materials", tok, {"select": "id,user_id,file_path,material_title", "id": f"eq.{material_id}"})
        if mr.status_code != 200 or not mr.json():
            return self.send_error_json("Material not found.", 404)
        row = mr.json()[0]
        # STRICT RULE: only the uploader can delete their own uploaded file (not even admins!)
        if row["user_id"] != u["id"]:
            return self.send_error_json("Only the uploader can delete their own uploaded file.", 403)
        dr = sb_delete("materials", tok, {"id": f"eq.{material_id}"})
        if dr.status_code not in (200, 204):
            return self.send_error_json("Delete failed.", 403)
        HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{row['file_path']}", headers=sb_headers(tok))
        self.send_json({"message": "Your uploaded file has been deleted."})


class MaterialFileHandler(BaseAPIHandler):
    def get(self, material_id: str, action: str):
        u, tok = self.require_auth()
        if not u:
            return
        mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
        if mr.status_code != 200 or not mr.json():
            return self.send_error_json("Material not found.", 404)
        row = mr.json()[0]
        if row["approval_status"] != "approved" and row["user_id"] != u["id"] and not u.get("is_admin"):
            return self.send_error_json("Access denied.", 403)

        encoded = quote(row["file_path"], safe="/")
        fr = HTTP.get(f"{SUPABASE_URL}/storage/v1/object/authenticated/{BUCKET}/{encoded}", headers=sb_headers(tok))
        if fr.status_code != 200:
            return self.send_error_json("Document not found in Supabase Storage.", 404)

        if action == "download":
            sb_rpc("record_download", {"p_material_id": material_id}, tok)
            sb_rpc("notify_material_event", {"p_material_id": material_id, "p_event": "download"}, tok)
            disposition = "attachment"
        else:
            disposition = "inline"

        safe_name = sanitize_filename(row["file_name"]).replace('"', "")
        mime = row.get("mime_type") or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        self.set_header("Content-Type", mime)
        self.set_header("Content-Disposition", f'{disposition}; filename="{safe_name}"')
        self.set_header("Content-Length", str(len(fr.content)))
        self.set_header("X-Content-Type-Options", "nosniff")
        self.finish(fr.content)


# ---------------------------------------------------------------------------
# Bookmarks, Ratings, Comments, Reports, Notifications
# ---------------------------------------------------------------------------
class BookmarksListHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_auth()
        if not u:
            return
        br, _ = sb_get("bookmarks", tok, {"select": "material_id", "user_id": f"eq.{u['id']}", "order": "created_at.desc"})
        ids = [b["material_id"] for b in (br.json() if br.status_code == 200 else [])]
        if not ids:
            return self.send_json({"items": []})
        mr, _ = sb_get("materials", tok, {"select": "*", "id": f"in.({','.join(ids)})"})
        by_id = {m["id"]: m for m in enrich_materials(mr.json() if mr.status_code == 200 else [], tok, u["id"])}
        self.send_json({"items": [by_id[i] for i in ids if i in by_id]})


class BookmarkToggleHandler(BaseAPIHandler):
    def post(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        er, _ = sb_get("bookmarks", tok, {"select": "id", "user_id": f"eq.{u['id']}", "material_id": f"eq.{material_id}"})
        if er.status_code == 200 and er.json():
            return self.send_json({"bookmarked": True, "message": "Already bookmarked. Deleting saved data is disabled."})
        sb_post("bookmarks", {"user_id": u["id"], "material_id": material_id}, tok, "return=minimal")
        self.send_json({"bookmarked": True, "message": "Saved to your bookmarks!"})

    def delete(self, material_id: str):
        u, _ = self.require_auth()
        if not u:
            return
        self.send_error_json("Deleting data is disabled. You can only delete your own uploaded files.", 403)


class RatingHandler(BaseAPIHandler):
    def post(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        try:
            score = int(self.get_json_body().get("score", 0))
        except Exception:
            score = 0
        if not (1 <= score <= 5):
            return self.send_error_json("Rating must be between 1 and 5 stars.")
        sb_post("ratings", {"material_id": material_id, "user_id": u["id"], "score": score}, tok, "resolution=merge-duplicates,return=minimal")
        rr, _ = sb_get("ratings", tok, {"select": "score", "material_id": f"eq.{material_id}"})
        scores = [int(x["score"]) for x in (rr.json() if rr.status_code == 200 else [])]
        avg = round(sum(scores) / len(scores), 1) if scores else 0.0
        self.send_json({"message": "Thanks for rating!", "user_rating": score, "avg_rating": avg, "rating_count": len(scores)})


class CommentsCreateHandler(BaseAPIHandler):
    def post(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        content = (self.get_json_body().get("content") or "").strip()
        if len(content) < 2 or len(content) > 2000:
            return self.send_error_json("Comment must be between 2 and 2000 characters.")
        r = sb_post("comments", {"material_id": material_id, "user_id": u["id"], "content": content}, tok)
        if r.status_code not in (200, 201):
            return self.send_error_json("Could not post comment.", 400)
        sb_rpc("notify_material_event", {"p_material_id": material_id, "p_event": "comment"}, tok)
        self.send_json({"message": "Comment posted!", "comment": r.json()[0]}, 201)


class CommentDeleteHandler(BaseAPIHandler):
    def delete(self, comment_id: str):
        u, _ = self.require_auth()
        if not u:
            return
        self.send_error_json("Deleting comments is disabled. You can only delete your own uploaded files.", 403)


class CommentHelpfulHandler(BaseAPIHandler):
    def post(self, comment_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        r = sb_rpc("toggle_comment_helpful", {"p_comment_id": comment_id}, tok)
        if r.status_code != 200:
            return self.send_error_json("Could not update vote.", 400)
        self.send_json(r.json())


class ReportCreateHandler(BaseAPIHandler):
    def post(self, material_id: str):
        u, tok = self.require_auth()
        if not u:
            return
        d = self.get_json_body()
        reason = (d.get("reason") or "").strip()
        details = (d.get("details") or "").strip()[:1000]
        if not reason:
            return self.send_error_json("Please select a reason.")
        r = sb_post("reports", {"material_id": material_id, "reporter_id": u["id"], "reason": reason, "details": details, "status": "open"}, tok, "return=minimal")
        if r.status_code not in (200, 201, 204):
            return self.send_error_json("Could not submit report.", 400)
        self.send_json({"message": "Report submitted. Moderators will review it promptly."}, 201)


class NotificationsListHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_auth()
        if not u:
            return
        flt = self.get_argument("filter", "all")
        params = {"select": "*", "user_id": f"eq.{u['id']}", "order": "created_at.desc", "limit": "80"}
        if flt == "unread":
            params["is_read"] = "eq.false"
        nr, _ = sb_get("notifications", tok, params)
        _, unread = sb_get("notifications", tok, {"select": "id", "user_id": f"eq.{u['id']}", "is_read": "eq.false", "limit": "1"}, count_exact=True)
        self.send_json({"items": nr.json() if nr.status_code == 200 else [], "unread_count": unread or 0})


class NotificationReadHandler(BaseAPIHandler):
    def post(self, nid: str):
        u, tok = self.require_auth()
        if not u:
            return
        sb_patch("notifications", {"is_read": True}, tok, {"id": f"eq.{nid}", "user_id": f"eq.{u['id']}"}, "return=minimal")
        self.send_json({"message": "Marked as read."})

    def delete(self, nid: str):
        u, _ = self.require_auth()
        if not u:
            return
        self.send_error_json("Deleting notifications is disabled. You can only delete your own uploaded files.", 403)


class NotificationsReadAllHandler(BaseAPIHandler):
    def post(self):
        u, tok = self.require_auth()
        if not u:
            return
        sb_patch("notifications", {"is_read": True}, tok, {"user_id": f"eq.{u['id']}", "is_read": "eq.false"}, "return=minimal")
        self.send_json({"message": "All notifications marked as read."})


# ---------------------------------------------------------------------------
# Admin Dashboard (RLS-enforced via private.is_admin())
# ---------------------------------------------------------------------------
class AdminOverviewHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_admin()
        if not u:
            return
        _, students = sb_get("profiles", tok, {"select": "id", "limit": "1"}, count_exact=True)
        _, colleges = sb_get("colleges", tok, {"select": "id", "limit": "1"}, count_exact=True)
        _, depts = sb_get("departments", tok, {"select": "id", "limit": "1"}, count_exact=True)
        _, subs = sb_get("subjects", tok, {"select": "id", "limit": "1"}, count_exact=True)
        mr, _ = sb_get("materials", tok, {"select": "approval_status,download_count"})
        mats = mr.json() if mr.status_code == 200 else []
        _, open_rep = sb_get("reports", tok, {"select": "id", "status": "eq.open", "limit": "1"}, count_exact=True)
        act_r, _ = sb_get("activity_logs", tok, {"select": "*", "order": "created_at.desc", "limit": "30"})
        ann_r, _ = sb_get("announcements", tok, {"select": "*", "order": "created_at.desc", "limit": "15"})

        self.send_json({
            "stats": {
                "total_students": students or 0,
                "total_colleges": colleges or 0,
                "total_departments": depts or 0,
                "total_subjects": subs or 0,
                "total_materials": len(mats),
                "pending_materials": sum(1 for m in mats if m["approval_status"] == "pending"),
                "approved_materials": sum(1 for m in mats if m["approval_status"] == "approved"),
                "rejected_materials": sum(1 for m in mats if m["approval_status"] == "rejected"),
                "total_downloads": sum(int(m.get("download_count") or 0) for m in mats),
                "open_reports": open_rep or 0,
            },
            "activity": act_r.json() if act_r.status_code == 200 else [],
            "announcements": ann_r.json() if ann_r.status_code == 200 else [],
        })


class AdminMaterialsHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_admin()
        if not u:
            return
        st = self.get_argument("status", "all")
        params: dict[str, Any] = {"select": "*", "order": "created_at.desc", "limit": "200"}
        if st in ("pending", "approved", "rejected"):
            params["approval_status"] = f"eq.{st}"
        r, _ = sb_get("materials", tok, params)
        self.send_json({"items": enrich_materials(r.json() if r.status_code == 200 else [], tok, u["id"])})


class AdminReviewMaterialHandler(BaseAPIHandler):
    def post(self, material_id: str):
        u, tok = self.require_admin()
        if not u:
            return
        d = self.get_json_body()
        status = d.get("status", "")
        reason = (d.get("rejection_reason") or "").strip()[:500]
        if status not in ("approved", "rejected", "pending"):
            return self.send_error_json("Invalid status.")
        pr = sb_patch("materials", {"approval_status": status, "rejection_reason": reason if status == "rejected" else "", "reviewed_by": u["id"]}, tok, {"id": f"eq.{material_id}"})
        if pr.status_code != 200 or not pr.json():
            return self.send_error_json("Material not found.", 404)
        mat = pr.json()[0]
        sb_post("notifications", {
            "user_id": mat["user_id"], "type": status,
            "title": "Material Approved!" if status == "approved" else "Material Needs Revision",
            "message": f"\"{mat['material_title']}\" was marked as {status}." + (f" Reason: {reason}" if reason and status == "rejected" else ""),
            "link": f"#/material/{material_id}" if status == "approved" else "#/my-uploads",
        }, tok, "return=minimal")
        sb_post("activity_logs", {"actor_id": u["id"], "actor_name": u["full_name"], "action": f"review_{status}", "entity_type": "material", "entity_id": material_id, "summary": f"Marked \"{mat['material_title']}\" as {status}"}, tok, "return=minimal")
        self.send_json({"message": f"Material marked as {status}."})


class AdminUsersHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_admin()
        if not u:
            return
        pr, _ = sb_get("profiles", tok, {"select": "*", "order": "created_at.desc", "limit": "200"})
        ar, _ = sb_get("admin_roles", tok, {"select": "user_id,role"})
        mr, _ = sb_get("materials", tok, {"select": "user_id,download_count"})
        roles = {a["user_id"]: a["role"] for a in (ar.json() if ar.status_code == 200 else [])}
        up_cnt: dict[str, int] = defaultdict(int)
        dl_cnt: dict[str, int] = defaultdict(int)
        for m in (mr.json() if mr.status_code == 200 else []):
            up_cnt[m["user_id"]] += 1
            dl_cnt[m["user_id"]] += int(m.get("download_count") or 0)
        items = []
        for p in (pr.json() if pr.status_code == 200 else []):
            p["admin_role"] = roles.get(p["id"])
            p["upload_count"] = up_cnt[p["id"]]
            p["total_downloads"] = dl_cnt[p["id"]]
            items.append(p)
        self.send_json({"items": items})


class AdminManageUserHandler(BaseAPIHandler):
    def post(self, target_id: str):
        u, tok = self.require_admin()
        if not u:
            return
        action = (self.get_json_body().get("action") or "").strip()
        if target_id == u["id"] and action in ("suspend", "revoke_admin"):
            return self.send_error_json("Cannot modify your own admin access.")
        if action == "suspend":
            sb_patch("profiles", {"is_active": False}, tok, {"id": f"eq.{target_id}"}, "return=minimal")
        elif action == "activate":
            sb_patch("profiles", {"is_active": True}, tok, {"id": f"eq.{target_id}"}, "return=minimal")
        elif action == "make_admin":
            sb_post("admin_roles", {"user_id": target_id, "role": "admin", "assigned_by": u["id"]}, tok, "resolution=merge-duplicates,return=minimal")
        elif action == "revoke_admin":
            return self.send_error_json("Deleting admin role records is disabled.", 403)
        else:
            return self.send_error_json("Invalid action.")
        self.send_json({"message": f"Updated user ({action})."})


class AdminReportsHandler(BaseAPIHandler):
    def get(self):
        u, tok = self.require_admin()
        if not u:
            return
        rr, _ = sb_get("reports", tok, {"select": "*", "order": "created_at.desc", "limit": "150"})
        reports = rr.json() if rr.status_code == 200 else []
        mids = list({r["material_id"] for r in reports})
        ruids = list({r["reporter_id"] for r in reports})
        mats = {}
        if mids:
            mr, _ = sb_get("materials", tok, {"select": "id,material_title,student_name", "id": f"in.({','.join(mids)})"})
            mats = {m["id"]: m for m in (mr.json() if mr.status_code == 200 else [])}
        profs = {}
        if ruids:
            pr, _ = sb_get("contributor_profiles", tok, {"select": "id,full_name", "id": f"in.({','.join(ruids)})"})
            profs = {p["id"]: p for p in (pr.json() if pr.status_code == 200 else [])}
        for r in reports:
            r["material_title"] = mats.get(r["material_id"], {}).get("material_title", "Deleted material")
            r["uploader_name"] = mats.get(r["material_id"], {}).get("student_name", "—")
            r["reporter_name"] = profs.get(r["reporter_id"], {}).get("full_name", "Student")
        self.send_json({"items": reports})


class AdminResolveReportHandler(BaseAPIHandler):
    def post(self, report_id: str):
        u, tok = self.require_admin()
        if not u:
            return
        d = self.get_json_body()
        st = d.get("status", "resolved")
        sb_patch("reports", {"status": st, "admin_note": (d.get("admin_note") or "")[:500], "resolved_by": u["id"]}, tok, {"id": f"eq.{report_id}"}, "return=minimal")
        self.send_json({"message": f"Report marked as {st}."})


class AdminAnnouncementsHandler(BaseAPIHandler):
    def post(self):
        u, tok = self.require_admin()
        if not u:
            return
        d = self.get_json_body()
        title = (d.get("title") or "").strip()
        msg = (d.get("message") or "").strip()
        branch = (d.get("target_branch") or "ALL").strip()
        if not title or not msg:
            return self.send_error_json("Title and message are required.")
        params = {"select": "id", "is_active": "eq.true"}
        if branch != "ALL":
            params["branch"] = f"eq.{branch}"
        ur, _ = sb_get("profiles", tok, params)
        users = ur.json() if ur.status_code == 200 else []
        for usr in users:
            sb_post("notifications", {"user_id": usr["id"], "type": "announcement", "title": title, "message": msg, "link": "#/explore"}, tok, "return=minimal")
        sb_post("announcements", {"title": title, "message": msg, "target_branch": branch, "recipients_count": len(users), "created_by": u["id"]}, tok, "return=minimal")
        self.send_json({"message": f"Announcement sent to {len(users)} student(s)."}, 201)


class AdminCatalogEntityHandler(BaseAPIHandler):
    def post(self, entity: str):
        u, tok = self.require_admin()
        if not u:
            return
        d = self.get_json_body()
        if entity == "colleges":
            payload = {"name": d.get("name", "").strip(), "code": d.get("code", "").strip(), "city": d.get("city", "").strip(), "state": d.get("state", "").strip()}
        elif entity == "departments":
            payload = {"name": d.get("name", "").strip(), "code": d.get("code", "").strip(), "description": d.get("description", "").strip()}
        elif entity == "subjects":
            payload = {"name": d.get("name", "").strip(), "code": d.get("code", "").strip(), "department_name": d.get("department_name", "").strip(), "semester": d.get("semester", "").strip()}
        else:
            return self.send_error_json("Unknown catalog.", 404)
        r = sb_post(entity, payload, tok)
        if r.status_code not in (200, 201):
            return self.send_error_json("Could not add entry.", 400)
        self.send_json({"message": "Added successfully."}, 201)

    def delete(self, entity: str, item_id: str):
        u, _ = self.require_admin()
        if not u:
            return
        self.send_error_json("Deleting catalog data is disabled. Users can only delete their own uploaded files.", 403)


class NoCacheStaticHandler(tornado.web.StaticFileHandler):
    def set_extra_headers(self, path):
        self.set_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.set_header("Pragma", "no-cache")
        self.set_header("Expires", "0")


class SPAHandler(tornado.web.RequestHandler):
    def get(self, _path=None):
        index = PUBLIC_DIR / "index.html"
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.finish(index.read_bytes())


def make_app():
    return tornado.web.Application([
        (r"/api/config/public", PublicConfigHandler),
        (r"/api/intro-sound", IntroSoundHandler),
        (r"/api/stats", StatsHandler),
        (r"/api/catalog", CatalogHandler),
        (r"/api/home", HomeHandler),
        (r"/api/community", CommunityHandler),

        (r"/api/auth/register", RegisterHandler),
        (r"/api/auth/verify-email", VerifyStubHandler),
        (r"/api/auth/resend-verification", ResendVerificationHandler),
        (r"/api/auth/google", GoogleOAuthStartHandler),
        (r"/api/auth/session", OAuthSessionHandler),
        (r"/auth/callback", OAuthCallbackHandler),
        (r"/api/auth/login", LoginHandler),
        (r"/api/auth/logout", LogoutHandler),
        (r"/api/auth/forgot-password", ForgotPasswordHandler),
        (r"/api/auth/reset-password", VerifyStubHandler),
        (r"/api/auth/me", MeHandler),
        (r"/api/profile", ProfileHandler),
        (r"/api/profile/password", ProfilePasswordHandler),
        (r"/api/profile/history", ProfileHistoryHandler),

        (r"/api/dashboard", DashboardHandler),

        (r"/api/materials", MaterialsListCreateHandler),
        (r"/api/materials/suggestions", MaterialSuggestionsHandler),
        (r"/api/materials/mine", MyUploadsHandler),
        (r"/api/materials/([^/]+)/(download|preview)", MaterialFileHandler),
        (r"/api/materials/([^/]+)/rate", RatingHandler),
        (r"/api/materials/([^/]+)/comments", CommentsCreateHandler),
        (r"/api/materials/([^/]+)/report", ReportCreateHandler),
        (r"/api/materials/([^/]+)", MaterialDetailHandler),

        (r"/api/bookmarks", BookmarksListHandler),
        (r"/api/bookmarks/([^/]+)", BookmarkToggleHandler),
        (r"/api/comments/([^/]+)/helpful", CommentHelpfulHandler),
        (r"/api/comments/([^/]+)", CommentDeleteHandler),
        (r"/api/notifications", NotificationsListHandler),
        (r"/api/notifications/read-all", NotificationsReadAllHandler),
        (r"/api/notifications/([^/]+)/read", NotificationReadHandler),
        (r"/api/notifications/([^/]+)", NotificationReadHandler),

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

        (r"/css/(.*)", NoCacheStaticHandler, {"path": str(PUBLIC_DIR / "css")}),
        (r"/js/(.*)", NoCacheStaticHandler, {"path": str(PUBLIC_DIR / "js")}),
        (r"/assets/(.*)", NoCacheStaticHandler, {"path": str(PUBLIC_DIR / "assets")}),
        (r"/(.*)", SPAHandler),
    ])


def main():
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY in .env")
    app = make_app()
    server = HTTPServer(app, max_body_size=(MAX_UPLOAD_BYTES + 4 * 1024 * 1024))
    server.listen(PORT, address=HOST)
    print("========================================================")
    print("  STUMAT Server Running — LIVE SUPABASE MODE")
    print(f"  URL:      http://{HOST}:{PORT}")
    print(f"  Supabase: {SUPABASE_URL}")
    print(f"  Storage:  Private bucket '{BUCKET}'")
    print("========================================================")
    try:
        tornado.ioloop.IOLoop.current().start()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
