"""
STUMAT — Vercel & Production WSGI Entrypoint (Flask + httpx + Supabase)
Exposes module-level `app` callable required by Vercel Python Serverless Runtime
and Gunicorn (`gunicorn app:app`).

Connects live to Supabase Auth, PostgreSQL Data API (RLS-enforced),
and private Supabase Storage bucket `study-materials`.
Uses ONLY the safe publishable key + per-user JWTs in HttpOnly cookies.
"""

import mimetypes
import os
import re
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import httpx
from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"


def _load_dotenv():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = (
    os.environ.get("SUPABASE_PUBLISHABLE_KEY")
    or os.environ.get("SUPABASE_ANON_KEY")
    or ""
)
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "25"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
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

HTTP = httpx.Client(
    timeout=25.0,
    limits=httpx.Limits(max_connections=30, max_keepalive_connections=20),
)
POOL = ThreadPoolExecutor(max_workers=8)

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 2 * 1024 * 1024


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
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


def err(message: str, status: int = 400):
    return jsonify({"error": message}), status


def is_https() -> bool:
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    return proto == "https"


def set_auth_cookies(resp: Response, access_token: str, refresh_token: str = ""):
    sec = is_https()
    resp.set_cookie(ACCESS_COOKIE, access_token, max_age=7 * 86400, httponly=True, samesite="Lax", path="/", secure=sec)
    if refresh_token:
        resp.set_cookie(REFRESH_COOKIE, refresh_token, max_age=30 * 86400, httponly=True, samesite="Lax", path="/", secure=sec)
    return resp


def clear_auth_cookies(resp: Response):
    resp.delete_cookie(ACCESS_COOKIE, path="/")
    resp.delete_cookie(REFRESH_COOKIE, path="/")
    return resp


def resolve_session():
    if hasattr(g, "_stumat_session"):
        return g._stumat_session

    access = request.cookies.get(ACCESS_COOKIE)
    refresh = request.cookies.get(REFRESH_COOKIE)
    if not access and not refresh:
        g._stumat_session = (None, None)
        return g._stumat_session

    user_meta = None
    refreshed_tokens = None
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
            refreshed_tokens = (access, tok.get("refresh_token", refresh))
            user_meta = tok.get("user")

    if not user_meta:
        g._stumat_session = (None, None)
        return g._stumat_session

    uid = user_meta["id"]
    pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
    if pr.status_code != 200 or not pr.json():
        g._stumat_session = (None, None)
        return g._stumat_session
    prof = pr.json()[0]
    if not prof.get("is_active", True):
        g._stumat_session = (None, None)
        return g._stumat_session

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
    if refreshed_tokens:
        g._stumat_refresh_cookies = refreshed_tokens
    g._stumat_session = (user_dict, access)
    return g._stumat_session


@app.after_request
def _apply_headers(resp: Response):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if hasattr(g, "_stumat_refresh_cookies"):
        set_auth_cookies(resp, *g._stumat_refresh_cookies)
    return resp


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


# ---------------------------------------------------------------------------
# Public, Config & Catalog
# ---------------------------------------------------------------------------
@app.get("/api/config/public")
def api_config_public():
    google_enabled = False
    try:
        sr = HTTP.get(f"{SUPABASE_URL}/auth/v1/settings", headers=sb_headers(), timeout=5.0)
        if sr.status_code == 200:
            google_enabled = bool(sr.json().get("external", {}).get("google"))
    except Exception:
        pass
    return jsonify({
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


@app.get("/api/intro-sound")
def api_intro_sound():
    return jsonify({"url": None, "filename": None})


@app.get("/api/stats")
def api_stats():
    _, students = sb_get("contributor_profiles", None, {"select": "id", "limit": "1"}, count_exact=True)
    _, colleges = sb_get("colleges", None, {"select": "id", "is_active": "eq.true", "limit": "1"}, count_exact=True)
    _, departments = sb_get("departments", None, {"select": "id", "is_active": "eq.true", "limit": "1"}, count_exact=True)
    mr, approved = sb_get("materials", None, {"select": "download_count", "approval_status": "eq.approved"}, count_exact=True)
    dl_sum = sum(int(x.get("download_count") or 0) for x in (mr.json() if mr.status_code == 200 else []))
    return jsonify({
        "total_students": students or 0,
        "total_materials": approved or 0,
        "pending_materials": 0,
        "total_colleges": colleges or 0,
        "total_departments": departments or 0,
        "total_downloads": dl_sum,
    })


@app.get("/api/catalog")
def api_catalog():
    f_c = POOL.submit(sb_get, "colleges", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
    f_d = POOL.submit(sb_get, "departments", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
    f_s = POOL.submit(sb_get, "subjects", None, {"select": "*", "is_active": "eq.true", "order": "name.asc"})
    f_m = POOL.submit(sb_get, "materials", None, {"select": "upload_year", "approval_status": "eq.approved"})
    c_r, _ = f_c.result()
    d_r, _ = f_d.result()
    s_r, _ = f_s.result()
    m_r, _ = f_m.result()
    years = sorted({int(x["upload_year"]) for x in (m_r.json() if m_r.status_code == 200 else []) if x.get("upload_year")}, reverse=True)
    cy = datetime.now().year
    if cy not in years:
        years.insert(0, cy)
    return jsonify({
        "colleges": c_r.json() if c_r.status_code == 200 else [],
        "departments": d_r.json() if d_r.status_code == 200 else [],
        "subjects": s_r.json() if s_r.status_code == 200 else [],
        "upload_years": years,
        "branches": ALLOWED_BRANCHES,
        "years": ALLOWED_YEARS,
        "units": ALLOWED_UNITS,
        "material_types": ALLOWED_TYPES,
    })


@app.get("/api/home")
def api_home():
    user, tok = resolve_session()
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
    depts = []
    for d in (dept_r.json() if dept_r.status_code == 200 else []):
        d["material_count"] = dept_counts.get(d["name"], 0)
        depts.append(d)
    depts.sort(key=lambda z: (-z["material_count"], z["name"]))
    return jsonify({
        "stats": {
            "total_students": students or 0,
            "total_materials": approved or len(all_mats),
            "total_colleges": colleges or 0,
            "total_downloads": dl_sum,
        },
        "recent_materials": [enriched_map[m["id"]] for m in rec_raw if m["id"] in enriched_map],
        "most_downloaded": [enriched_map[m["id"]] for m in top_raw if m["id"] in enriched_map],
        "popular_subjects": sorted(sub_agg.values(), key=lambda z: (-z["total_downloads"], -z["material_count"]))[:8],
        "departments": depts,
        "top_contributors": [],
    })


@app.get("/api/community")
def api_community():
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
        e = lb.setdefault(uid, {
            "id": uid, "full_name": p.get("full_name") or m["student_name"],
            "college_name": p.get("college_name") or m["college_name"],
            "branch": p.get("branch") or m["branch"], "year_of_study": p.get("year_of_study") or m["year_of_study"],
            "avatar_color": p.get("avatar_color") or "#dc2626",
            "upload_count": 0, "total_downloads": 0, "_scores": [], "last_upload_at": m["created_at"],
        })
        e["upload_count"] += 1
        e["total_downloads"] += int(m.get("download_count") or 0)
        e["_scores"].extend(rat_by_mat.get(m["id"], []))
        if m["created_at"] > e["last_upload_at"]:
            e["last_upload_at"] = m["created_at"]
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
    return jsonify({
        "leaderboard": leaderboard[:15],
        "recently_active": sorted(leaderboard, key=lambda z: z["last_upload_at"], reverse=True)[:8],
        "colleges_library": sorted(
            [{"college_name": v["college_name"], "material_count": v["material_count"], "total_downloads": v["total_downloads"], "contributor_count": len(v["_u"])} for v in col_agg.values()],
            key=lambda z: (-z["material_count"], -z["total_downloads"]),
        )[:20],
        "subjects_library": sorted(sub_agg.values(), key=lambda z: (-z["material_count"], -z["total_downloads"]))[:24],
    })


# ---------------------------------------------------------------------------
# Auth & Profile
# ---------------------------------------------------------------------------
@app.post("/api/auth/register")
def api_register():
    d = request.get_json(silent=True) or {}
    full_name = (d.get("full_name") or "").strip()
    email = (d.get("email") or "").strip().lower()
    password = d.get("password") or ""
    confirm = d.get("confirm_password") or ""
    college_name = (d.get("college_name") or "").strip()
    branch = (d.get("branch") or "Other").strip()
    year_of_study = (d.get("year_of_study") or "1st Year").strip()
    if len(full_name) < 2:
        return err("Please enter your full name (at least 2 characters).")
    if not is_valid_email(email):
        return err("Please enter a valid email address.")
    if len(password) < 8 or password != confirm:
        return err("Passwords must match and be at least 8 characters long.")
    if len(college_name) < 2:
        return err("Please enter your college or university name.")
    color = AVATAR_COLORS[sum(ord(c) for c in email) % len(AVATAR_COLORS)]
    r = HTTP.post(
        f"{SUPABASE_URL}/auth/v1/signup",
        headers=sb_headers(None, {"Content-Type": "application/json"}),
        json={"email": email, "password": password, "data": {
            "full_name": full_name, "college_name": college_name,
            "branch": branch if branch in ALLOWED_BRANCHES else "Other",
            "year_of_study": year_of_study if year_of_study in ALLOWED_YEARS else "Other",
            "avatar_color": color,
        }},
    )
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code >= 400:
        return err(body.get("msg") or body.get("error_description") or "Registration failed.", r.status_code)
    access = body.get("access_token")
    if access:
        uid = body["user"]["id"]
        sb_post("colleges", {"name": college_name, "code": "".join(w[0] for w in re.findall(r"[A-Za-z]+", college_name)[:4]).upper()}, access, "resolution=ignore-duplicates,return=minimal")
        resp = jsonify({
            "message": "Account created on Supabase!",
            "user": {
                "id": uid, "full_name": full_name, "email": email, "college_name": college_name,
                "branch": branch, "year_of_study": year_of_study, "bio": "", "favorite_subjects": "",
                "avatar_color": color, "email_verified": bool(body["user"].get("email_confirmed_at")),
                "is_active": True, "notify_downloads": True, "notify_new_materials": True,
                "is_admin": False, "admin_role": None, "unread_notifications": 0,
            },
        })
        resp.status_code = 201
        return set_auth_cookies(resp, access, body.get("refresh_token", ""))
    return jsonify({"message": "Account created! Please check your email inbox to confirm your account, then sign in.", "user": None, "email_sent": True, "confirmation_required": True}), 201


@app.post("/api/auth/login")
def api_login():
    d = request.get_json(silent=True) or {}
    email = (d.get("email") or "").strip().lower()
    password = d.get("password") or ""
    if not email or not password:
        return err("Email and password are required.")
    r = HTTP.post(f"{SUPABASE_URL}/auth/v1/token?grant_type=password", headers=sb_headers(None, {"Content-Type": "application/json"}), json={"email": email, "password": password})
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or not body.get("access_token"):
        return err(body.get("error_description") or body.get("msg") or "Invalid email or password.", 401)
    access = body["access_token"]
    uid = body["user"]["id"]
    pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
    if pr.status_code != 200 or not pr.json():
        return err("Profile not found.", 404)
    prof = pr.json()[0]
    if not prof.get("is_active", True):
        return err("Your account has been suspended.", 403)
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
    resp = jsonify({"message": f"Welcome back, {prof['full_name']}!", "user": user_safe})
    return set_auth_cookies(resp, access, body.get("refresh_token", ""))


@app.post("/api/auth/logout")
def api_logout():
    _, tok = resolve_session()
    if tok:
        try:
            HTTP.post(f"{SUPABASE_URL}/auth/v1/logout", headers=sb_headers(tok))
        except Exception:
            pass
    return clear_auth_cookies(jsonify({"message": "Logged out successfully."}))


@app.get("/api/auth/me")
def api_me():
    u, _ = resolve_session()
    return jsonify({"user": u})


@app.post("/api/auth/forgot-password")
def api_forgot_pw():
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    if not is_valid_email(email):
        return err("Please enter a valid email address.")
    HTTP.post(f"{SUPABASE_URL}/auth/v1/recover", headers=sb_headers(None, {"Content-Type": "application/json"}), json={"email": email})
    return jsonify({"message": "If an account exists for that email, Supabase has sent a password reset email."})


@app.post("/api/auth/resend-verification")
def api_resend_verify():
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    if not is_valid_email(email):
        return err("Please enter your valid email address first.")
    r = HTTP.post(f"{SUPABASE_URL}/auth/v1/resend", headers=sb_headers(None, {"Content-Type": "application/json"}), json={"type": "signup", "email": email})
    if r.status_code >= 400:
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return err(body.get("msg") or body.get("error_description") or "Could not resend confirmation email.", r.status_code)
    return jsonify({"message": "Confirmation email resent! Please check your inbox."})


@app.post("/api/auth/verify-email")
@app.post("/api/auth/reset-password")
def api_auth_stub():
    return jsonify({"message": "Email verification and password resets are managed by Supabase Auth."})


@app.get("/api/auth/google")
def api_google_start():
    try:
        sr = HTTP.get(f"{SUPABASE_URL}/auth/v1/settings", headers=sb_headers(), timeout=5.0)
        enabled = sr.status_code == 200 and bool(sr.json().get("external", {}).get("google"))
    except Exception:
        enabled = False
    if not enabled:
        return redirect("/#/login?oauth_error=google_not_enabled")
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    host = request.headers.get("X-Forwarded-Host", request.host)
    redirect_to = quote(f"{proto}://{host}/auth/callback", safe="")
    return redirect(f"{SUPABASE_URL}/auth/v1/authorize?provider=google&redirect_to={redirect_to}")


@app.get("/auth/callback")
def oauth_callback():
    html = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head><meta charset="UTF-8"/><title>Signing you in — STUMAT</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#050507;color:#fafafa;font-family:Inter,system-ui,sans-serif;}
.box{padding:32px;border-radius:18px;border:1px solid #3d2228;background:#0f0f13;text-align:center;max-width:420px;}
h2{margin:0 0 8px;color:#ef4444;}p{color:#a1a1aa;font-size:14px;}</style></head>
<body><div class="box"><h2>Completing Google Sign-In...</h2><p>Securing your session on STUMAT.</p></div>
<script>(async function(){
const h=new URLSearchParams(location.hash.replace(/^#/,'')),q=new URLSearchParams(location.search);
const e=h.get('error_description')||q.get('error_description')||h.get('error')||q.get('error');
if(e){location.replace('/#/login?oauth_error='+encodeURIComponent(e));return;}
const a=h.get('access_token'),r=h.get('refresh_token')||'';
if(!a){location.replace('/#/login?oauth_error='+encodeURIComponent('No access token returned from Google.'));return;}
const res=await fetch('/api/auth/session',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({access_token:a,refresh_token:r})});
if(!res.ok){location.replace('/#/login?oauth_error='+encodeURIComponent('Could not establish session.'));return;}
location.replace('/#/dashboard');})();</script></body></html>"""
    return Response(html, mimetype="text/html")


@app.post("/api/auth/session")
def api_oauth_session():
    d = request.get_json(silent=True) or {}
    access = (d.get("access_token") or "").strip()
    refresh = (d.get("refresh_token") or "").strip()
    if not access:
        return err("Access token is required.")
    ur = HTTP.get(f"{SUPABASE_URL}/auth/v1/user", headers=sb_headers(access))
    if ur.status_code != 200:
        return err("Invalid or expired OAuth token.", 401)
    um = ur.json()
    uid = um["id"]
    pr, _ = sb_get("profiles", access, {"select": "*", "id": f"eq.{uid}"})
    prof = pr.json()[0] if (pr.status_code == 200 and pr.json()) else {"id": uid, "email": um.get("email", ""), "full_name": (um.get("user_metadata") or {}).get("full_name") or um.get("email", "").split("@")[0]}
    return set_auth_cookies(jsonify({"message": "Signed in with Google!", "user": prof}), access, refresh)


@app.put("/api/profile")
def api_profile_update():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    d = request.get_json(silent=True) or {}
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
        return err("Failed to update profile.")
    u.update(patch)
    return jsonify({"message": "Profile updated successfully.", "user": u})


@app.put("/api/profile/password")
def api_profile_password():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    d = request.get_json(silent=True) or {}
    new_pw = d.get("new_password") or ""
    if len(new_pw) < 8 or new_pw != (d.get("confirm_password") or ""):
        return err("New passwords must match and be at least 8 characters.")
    r = HTTP.put(f"{SUPABASE_URL}/auth/v1/user", headers=sb_headers(tok, {"Content-Type": "application/json"}), json={"password": new_pw})
    if r.status_code != 200:
        return err("Could not update password.")
    return jsonify({"message": "Password changed successfully."})


@app.get("/api/profile/history")
def api_profile_history():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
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
    return jsonify({"downloads": downloads, "recently_viewed": viewed})


# ---------------------------------------------------------------------------
# Dashboard & Materials
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def api_dashboard():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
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
    return jsonify({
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


@app.get("/api/materials")
def api_materials_list():
    u, tok = resolve_session()
    uid = u["id"] if u else None
    a = request.args
    q = (a.get("q") or "").strip()
    params: dict[str, Any] = {"select": "*", "approval_status": "eq.approved"}
    if q:
        like = f"*{q}*"
        params["or"] = f"(material_title.ilike.{like},subject_name.ilike.{like},subject_code.ilike.{like},college_name.ilike.{like},description.ilike.{like},branch.ilike.{like},student_name.ilike.{like})"
    for arg, col, op in (
        ("subject", "subject_name", "ilike"), ("subject_code", "subject_code", "ilike"),
        ("college", "college_name", "ilike"), ("branch", "branch", "eq"),
        ("year_of_study", "year_of_study", "eq"), ("semester", "semester", "eq"),
        ("unit", "unit_number", "eq"), ("material_type", "material_type", "eq"),
    ):
        val = (a.get(arg) or "").strip()
        if val:
            params[col] = f"{op}.*{val}*" if op == "ilike" else f"eq.{val}"
    uy = (a.get("upload_year") or "").strip()
    if uy.isdigit():
        params["upload_year"] = f"eq.{uy}"
    if a.get("collection") == "exam_prep":
        params["material_type"] = "in.(Important Questions,Previous Question Papers,Study Guides)"
    sort = a.get("sort", "latest")
    params["order"] = "download_count.desc,created_at.desc" if sort == "downloads" else "created_at.desc"
    page = max(1, int(a.get("page", 1) or 1))
    limit = min(48, max(1, int(a.get("limit", 12) or 12)))
    r, total = sb_get("materials", tok, params, count_exact=True)
    items = enrich_materials(r.json() if r.status_code == 200 else [], tok, uid)
    if sort == "rating":
        items.sort(key=lambda z: (-z["avg_rating"], -z["download_count"]))
    total_n = total if total is not None else len(items)
    start = (page - 1) * limit
    return jsonify({"items": items[start:start + limit], "total": total_n, "page": page, "limit": limit, "total_pages": max(1, (total_n + limit - 1) // limit)})


@app.post("/api/materials")
def api_materials_create():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    f = request.form
    student_name = (f.get("student_name") or u["full_name"]).strip()
    college_name = (f.get("college_name") or u["college_name"]).strip()
    branch = (f.get("branch") or u["branch"]).strip()
    year_of_study = (f.get("year_of_study") or u["year_of_study"]).strip()
    subject_name = (f.get("subject_name") or "").strip()
    subject_code = (f.get("subject_code") or "").strip()
    semester = (f.get("semester") or "Semester 1").strip()
    unit_number = (f.get("unit_number") or "").strip()
    material_type = (f.get("material_type") or "").strip()
    material_title = (f.get("material_title") or "").strip()
    description = (f.get("description") or "").strip()[:1500]
    perm = (f.get("permission_confirmed") or "").strip()
    try:
        upload_year = int(f.get("upload_year") or datetime.now().year)
    except ValueError:
        upload_year = datetime.now().year
    if not all([student_name, college_name, branch, year_of_study, subject_name, unit_number, material_type, material_title]):
        return err("Please fill in all mandatory fields across Sections A, B, and C.")
    if perm not in ("true", "1", "yes", "on"):
        return err("Please confirm permission to share this material.")
    up = request.files.get("file")
    if not up:
        return err("Please attach a study document (PDF, DOC, DOCX, PPT, or PPTX).")
    raw_name = up.filename or "document.pdf"
    body = up.read()
    ext = Path(raw_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS or not body or len(body) > MAX_UPLOAD_BYTES or not validate_file_magic(ext, body):
        return err(f"Invalid file. Allowed: PDF, DOC, DOCX, PPT, PPTX up to {MAX_UPLOAD_MB} MB.")
    mat_id = str(uuid.uuid4())
    safe_name = sanitize_filename(raw_name)
    supa_path = f"{u['id']}/{mat_id}{ext}"
    mime = ALLOWED_EXTENSIONS[ext]
    sr = HTTP.post(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{supa_path}", headers=sb_headers(tok, {"Content-Type": mime, "x-upsert": "true"}), content=body)
    if sr.status_code not in (200, 201):
        return err(f"Storage upload failed: {sr.text[:200]}", 500)
    payload = {
        "id": mat_id, "user_id": u["id"], "student_name": student_name, "college_name": college_name,
        "branch": branch, "year_of_study": year_of_study, "subject_name": subject_name,
        "subject_code": subject_code, "semester": semester, "unit_number": unit_number,
        "material_type": material_type, "material_title": material_title, "description": description,
        "upload_year": upload_year, "file_path": supa_path, "file_name": safe_name,
        "file_size": len(body), "mime_type": mime, "approval_status": "approved",
    }
    mr = sb_post("materials", payload, tok)
    if mr.status_code not in (200, 201):
        HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{supa_path}", headers=sb_headers(tok))
        return err(f"Database insert failed: {mr.text[:200]}", 500)
    sb_post("colleges", {"name": college_name, "code": "".join(w[0] for w in re.findall(r"[A-Za-z]+", college_name)[:4]).upper()}, tok, "resolution=ignore-duplicates,return=minimal")
    sb_post("subjects", {"name": subject_name, "code": subject_code, "department_name": branch, "semester": semester}, tok, "resolution=ignore-duplicates,return=minimal")
    sb_post("notifications", {"user_id": u["id"], "type": "approved", "title": "Material Published!", "message": f"\"{material_title}\" is now live on STUMAT for all students.", "link": f"#/material/{mat_id}"}, tok, "return=minimal")
    return jsonify({"message": "Material published! It is now live on STUMAT for all students.", "material": enrich_materials(mr.json(), tok, u["id"])[0]}), 201


@app.get("/api/materials/suggestions")
def api_material_suggestions():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"suggestions": []})
    like = f"*{q}*"
    r, _ = sb_get("materials", None, {"select": "material_title,subject_name,subject_code,college_name", "approval_status": "eq.approved", "or": f"(material_title.ilike.{like},subject_name.ilike.{like},subject_code.ilike.{like},college_name.ilike.{like})", "limit": "12"})
    suggestions, seen, ql = [], set(), q.lower()
    for row in (r.json() if r.status_code == 200 else []):
        for field, kind in (("subject_name", "Subject"), ("material_title", "Title"), ("subject_code", "Code"), ("college_name", "College")):
            val = (row.get(field) or "").strip()
            if val and ql in val.lower() and (kind, val.lower()) not in seen:
                seen.add((kind, val.lower()))
                suggestions.append({"text": val, "kind": kind})
    return jsonify({"suggestions": suggestions[:10]})


@app.get("/api/materials/mine")
def api_materials_mine():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    flt = (request.args.get("status") or "").strip()
    all_r, _ = sb_get("materials", tok, {"select": "*", "user_id": f"eq.{u['id']}", "order": "created_at.desc"})
    all_items = all_r.json() if all_r.status_code == 200 else []
    summary = {
        "total": len(all_items),
        "approved": sum(1 for m in all_items if m["approval_status"] == "approved"),
        "pending": sum(1 for m in all_items if m["approval_status"] == "pending"),
        "rejected": sum(1 for m in all_items if m["approval_status"] == "rejected"),
        "total_downloads": sum(int(m.get("download_count") or 0) for m in all_items),
    }
    return jsonify({"items": enrich_materials([m for m in all_items if not flt or m["approval_status"] == flt], tok, u["id"]), "summary": summary})


@app.get("/api/materials/<material_id>")
def api_material_detail(material_id: str):
    u, tok = resolve_session()
    uid = u["id"] if u else None
    is_admin = bool(u and u.get("is_admin"))
    mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
    if mr.status_code != 200 or not mr.json():
        return err("Material not found.", 404)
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
    comments = [{
        "id": c["id"], "material_id": c["material_id"], "user_id": c["user_id"],
        "content": c["content"], "helpful_count": c.get("helpful_count", 0), "created_at": c["created_at"],
        "full_name": profs.get(c["user_id"], {}).get("full_name", "Student"),
        "college_name": profs.get(c["user_id"], {}).get("college_name", ""),
        "branch": profs.get(c["user_id"], {}).get("branch", ""),
        "year_of_study": profs.get(c["user_id"], {}).get("year_of_study", ""),
        "avatar_color": profs.get(c["user_id"], {}).get("avatar_color", "#dc2626"),
        "user_helpful": c["id"] in voted, "can_delete": False,
    } for c in c_rows]
    rel_r, _ = sb_get("materials", tok, {"select": "*", "approval_status": "eq.approved", "id": f"neq.{material_id}", "or": f"(subject_name.eq.{raw['subject_name']},branch.eq.{raw['branch']})", "order": "download_count.desc", "limit": "4"})
    return jsonify({"material": mat, "comments": comments, "related": enrich_materials(rel_r.json() if rel_r.status_code == 200 else [], tok, uid)})


@app.put("/api/materials/<material_id>")
def api_material_update(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
    if mr.status_code != 200 or not mr.json():
        return err("Material not found.", 404)
    row = mr.json()[0]
    if row["user_id"] != u["id"] and not u.get("is_admin"):
        return err("You can only edit your own materials.", 403)
    fields = ("material_title", "subject_name", "subject_code", "semester", "unit_number", "material_type", "branch", "year_of_study", "college_name", "description")
    src = request.form if request.content_type and "multipart/form-data" in request.content_type else (request.get_json(silent=True) or {})
    patch = {k: (src.get(k) if src.get(k) is not None else row[k]) for k in fields}
    up = request.files.get("file")
    if up:
        raw_name = up.filename or "document.pdf"
        body = up.read()
        ext = Path(raw_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS or not validate_file_magic(ext, body) or len(body) > MAX_UPLOAD_BYTES:
            return err("Invalid replacement document.")
        new_path = f"{row['user_id']}/{uuid.uuid4()}{ext}"
        sr = HTTP.post(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{new_path}", headers=sb_headers(tok, {"Content-Type": ALLOWED_EXTENSIONS[ext], "x-upsert": "true"}), content=body)
        if sr.status_code not in (200, 201):
            return err("Storage upload failed.", 500)
        HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{row['file_path']}", headers=sb_headers(tok))
        patch.update({"file_path": new_path, "file_name": sanitize_filename(raw_name), "file_size": len(body), "mime_type": ALLOWED_EXTENSIONS[ext]})
    pr = sb_patch("materials", patch, tok, {"id": f"eq.{material_id}"})
    if pr.status_code != 200:
        return err("Failed to update material.")
    return jsonify({"message": "Material updated successfully.", "material": enrich_materials(pr.json(), tok, u["id"])[0]})


@app.delete("/api/materials/<material_id>")
def api_material_delete(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    mr, _ = sb_get("materials", tok, {"select": "id,user_id,file_path", "id": f"eq.{material_id}"})
    if mr.status_code != 200 or not mr.json():
        return err("Material not found.", 404)
    row = mr.json()[0]
    if row["user_id"] != u["id"]:
        return err("Only the uploader can delete their own uploaded file.", 403)
    dr = sb_delete("materials", tok, {"id": f"eq.{material_id}"})
    if dr.status_code not in (200, 204):
        return err("Delete failed.", 403)
    HTTP.delete(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{row['file_path']}", headers=sb_headers(tok))
    return jsonify({"message": "Your uploaded file has been deleted."})


@app.get("/api/materials/<material_id>/<action>")
def api_material_file(material_id: str, action: str):
    if action not in ("download", "preview"):
        return err("Not found.", 404)
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    mr, _ = sb_get("materials", tok, {"select": "*", "id": f"eq.{material_id}"})
    if mr.status_code != 200 or not mr.json():
        return err("Material not found.", 404)
    row = mr.json()[0]
    if row["approval_status"] != "approved" and row["user_id"] != u["id"] and not u.get("is_admin"):
        return err("Access denied.", 403)
    encoded = quote(row["file_path"], safe="/")
    fr = HTTP.get(f"{SUPABASE_URL}/storage/v1/object/authenticated/{BUCKET}/{encoded}", headers=sb_headers(tok))
    if fr.status_code != 200:
        return err("Document not found in Supabase Storage.", 404)
    if action == "download":
        sb_rpc("record_download", {"p_material_id": material_id}, tok)
        sb_rpc("notify_material_event", {"p_material_id": material_id, "p_event": "download"}, tok)
        disp = "attachment"
    else:
        disp = "inline"
    safe_name = sanitize_filename(row["file_name"]).replace('"', "")
    mime = row.get("mime_type") or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return Response(fr.content, mimetype=mime, headers={"Content-Disposition": f'{disp}; filename="{safe_name}"', "Content-Length": str(len(fr.content))})


# ---------------------------------------------------------------------------
# Bookmarks, Ratings, Comments, Reports, Notifications (Strict No-Delete)
# ---------------------------------------------------------------------------
@app.get("/api/bookmarks")
def api_bookmarks():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    br, _ = sb_get("bookmarks", tok, {"select": "material_id", "user_id": f"eq.{u['id']}", "order": "created_at.desc"})
    ids = [b["material_id"] for b in (br.json() if br.status_code == 200 else [])]
    if not ids:
        return jsonify({"items": []})
    mr, _ = sb_get("materials", tok, {"select": "*", "id": f"in.({','.join(ids)})"})
    by_id = {m["id"]: m for m in enrich_materials(mr.json() if mr.status_code == 200 else [], tok, u["id"])}
    return jsonify({"items": [by_id[i] for i in ids if i in by_id]})


@app.post("/api/bookmarks/<material_id>")
def api_bookmark_add(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    er, _ = sb_get("bookmarks", tok, {"select": "id", "user_id": f"eq.{u['id']}", "material_id": f"eq.{material_id}"})
    if er.status_code == 200 and er.json():
        return jsonify({"bookmarked": True, "message": "Already bookmarked. Deleting saved data is disabled."})
    sb_post("bookmarks", {"user_id": u["id"], "material_id": material_id}, tok, "return=minimal")
    return jsonify({"bookmarked": True, "message": "Saved to your bookmarks!"})


@app.delete("/api/bookmarks/<material_id>")
@app.delete("/api/comments/<comment_id>")
@app.delete("/api/notifications/<nid>")
def api_delete_blocked(**_kwargs):
    u, _ = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    return err("Deleting data is disabled. You can only delete your own uploaded files.", 403)


@app.post("/api/materials/<material_id>/rate")
def api_rate(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    try:
        score = int((request.get_json(silent=True) or {}).get("score", 0))
    except Exception:
        score = 0
    if not (1 <= score <= 5):
        return err("Rating must be between 1 and 5 stars.")
    sb_post("ratings", {"material_id": material_id, "user_id": u["id"], "score": score}, tok, "resolution=merge-duplicates,return=minimal")
    rr, _ = sb_get("ratings", tok, {"select": "score", "material_id": f"eq.{material_id}"})
    scores = [int(x["score"]) for x in (rr.json() if rr.status_code == 200 else [])]
    return jsonify({"message": "Thanks for rating!", "user_rating": score, "avg_rating": round(sum(scores) / len(scores), 1) if scores else 0.0, "rating_count": len(scores)})


@app.post("/api/materials/<material_id>/comments")
def api_comment_create(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    content = ((request.get_json(silent=True) or {}).get("content") or "").strip()
    if len(content) < 2 or len(content) > 2000:
        return err("Comment must be between 2 and 2000 characters.")
    r = sb_post("comments", {"material_id": material_id, "user_id": u["id"], "content": content}, tok)
    if r.status_code not in (200, 201):
        return err("Could not post comment.")
    sb_rpc("notify_material_event", {"p_material_id": material_id, "p_event": "comment"}, tok)
    return jsonify({"message": "Comment posted!", "comment": r.json()[0]}), 201


@app.post("/api/comments/<comment_id>/helpful")
def api_comment_helpful(comment_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    r = sb_rpc("toggle_comment_helpful", {"p_comment_id": comment_id}, tok)
    if r.status_code != 200:
        return err("Could not update vote.")
    return jsonify(r.json())


@app.post("/api/materials/<material_id>/report")
def api_report(material_id: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    d = request.get_json(silent=True) or {}
    reason = (d.get("reason") or "").strip()
    if not reason:
        return err("Please select a reason.")
    r = sb_post("reports", {"material_id": material_id, "reporter_id": u["id"], "reason": reason, "details": (d.get("details") or "").strip()[:1000], "status": "open"}, tok, "return=minimal")
    if r.status_code not in (200, 201, 204):
        return err("Could not submit report.")
    return jsonify({"message": "Report submitted. Moderators will review it promptly."}), 201


@app.get("/api/notifications")
def api_notifications():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    params = {"select": "*", "user_id": f"eq.{u['id']}", "order": "created_at.desc", "limit": "80"}
    if request.args.get("filter") == "unread":
        params["is_read"] = "eq.false"
    nr, _ = sb_get("notifications", tok, params)
    _, unread = sb_get("notifications", tok, {"select": "id", "user_id": f"eq.{u['id']}", "is_read": "eq.false", "limit": "1"}, count_exact=True)
    return jsonify({"items": nr.json() if nr.status_code == 200 else [], "unread_count": unread or 0})


@app.post("/api/notifications/<nid>/read")
def api_notification_read(nid: str):
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    sb_patch("notifications", {"is_read": True}, tok, {"id": f"eq.{nid}", "user_id": f"eq.{u['id']}"}, "return=minimal")
    return jsonify({"message": "Marked as read."})


@app.post("/api/notifications/read-all")
def api_notifications_read_all():
    u, tok = resolve_session()
    if not u:
        return err("Please sign in to continue.", 401)
    sb_patch("notifications", {"is_read": True}, tok, {"user_id": f"eq.{u['id']}", "is_read": "eq.false"}, "return=minimal")
    return jsonify({"message": "All notifications marked as read."})


# ---------------------------------------------------------------------------
# Admin Endpoints
# ---------------------------------------------------------------------------
def _require_admin():
    u, tok = resolve_session()
    if not u:
        return None, None, err("Please sign in to continue.", 401)
    if not u.get("is_admin"):
        return None, None, err("Administrator privileges are required.", 403)
    return u, tok, None


@app.get("/api/admin/overview")
def api_admin_overview():
    u, tok, fail = _require_admin()
    if fail:
        return fail
    _, students = sb_get("profiles", tok, {"select": "id", "limit": "1"}, count_exact=True)
    _, colleges = sb_get("colleges", tok, {"select": "id", "limit": "1"}, count_exact=True)
    _, depts = sb_get("departments", tok, {"select": "id", "limit": "1"}, count_exact=True)
    _, subs = sb_get("subjects", tok, {"select": "id", "limit": "1"}, count_exact=True)
    mr, _ = sb_get("materials", tok, {"select": "approval_status,download_count"})
    mats = mr.json() if mr.status_code == 200 else []
    _, open_rep = sb_get("reports", tok, {"select": "id", "status": "eq.open", "limit": "1"}, count_exact=True)
    act_r, _ = sb_get("activity_logs", tok, {"select": "*", "order": "created_at.desc", "limit": "30"})
    ann_r, _ = sb_get("announcements", tok, {"select": "*", "order": "created_at.desc", "limit": "15"})
    return jsonify({
        "stats": {
            "total_students": students or 0, "total_colleges": colleges or 0,
            "total_departments": depts or 0, "total_subjects": subs or 0,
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


@app.get("/api/admin/materials")
def api_admin_materials():
    u, tok, fail = _require_admin()
    if fail:
        return fail
    st = request.args.get("status", "all")
    params = {"select": "*", "order": "created_at.desc", "limit": "200"}
    if st in ("pending", "approved", "rejected"):
        params["approval_status"] = f"eq.{st}"
    r, _ = sb_get("materials", tok, params)
    return jsonify({"items": enrich_materials(r.json() if r.status_code == 200 else [], tok, u["id"])})


@app.post("/api/admin/materials/<material_id>/review")
def api_admin_review(material_id: str):
    u, tok, fail = _require_admin()
    if fail:
        return fail
    d = request.get_json(silent=True) or {}
    status = d.get("status", "")
    reason = (d.get("rejection_reason") or "").strip()[:500]
    if status not in ("approved", "rejected", "pending"):
        return err("Invalid status.")
    pr = sb_patch("materials", {"approval_status": status, "rejection_reason": reason if status == "rejected" else "", "reviewed_by": u["id"]}, tok, {"id": f"eq.{material_id}"})
    if pr.status_code != 200 or not pr.json():
        return err("Material not found.", 404)
    mat = pr.json()[0]
    sb_post("notifications", {"user_id": mat["user_id"], "type": status, "title": "Material Approved!" if status == "approved" else "Material Needs Revision", "message": f"\"{mat['material_title']}\" was marked as {status}.", "link": f"#/material/{material_id}" if status == "approved" else "#/my-uploads"}, tok, "return=minimal")
    return jsonify({"message": f"Material marked as {status}."})


@app.get("/api/admin/users")
def api_admin_users():
    u, tok, fail = _require_admin()
    if fail:
        return fail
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
    return jsonify({"items": items})


@app.post("/api/admin/users/<target_id>/manage")
def api_admin_manage_user(target_id: str):
    u, tok, fail = _require_admin()
    if fail:
        return fail
    action = ((request.get_json(silent=True) or {}).get("action") or "").strip()
    if action == "suspend" and target_id != u["id"]:
        sb_patch("profiles", {"is_active": False}, tok, {"id": f"eq.{target_id}"}, "return=minimal")
    elif action == "activate":
        sb_patch("profiles", {"is_active": True}, tok, {"id": f"eq.{target_id}"}, "return=minimal")
    elif action == "make_admin":
        sb_post("admin_roles", {"user_id": target_id, "role": "admin", "assigned_by": u["id"]}, tok, "resolution=merge-duplicates,return=minimal")
    else:
        return err("Action not allowed.", 403)
    return jsonify({"message": f"Updated user ({action})."})


@app.get("/api/admin/reports")
def api_admin_reports():
    u, tok, fail = _require_admin()
    if fail:
        return fail
    rr, _ = sb_get("reports", tok, {"select": "*", "order": "created_at.desc", "limit": "150"})
    reports = rr.json() if rr.status_code == 200 else []
    mids = list({r["material_id"] for r in reports})
    ruids = list({r["reporter_id"] for r in reports})
    mats = {m["id"]: m for m in (sb_get("materials", tok, {"select": "id,material_title,student_name", "id": f"in.({','.join(mids)})"})[0].json() if mids else [])}
    profs = {p["id"]: p for p in (sb_get("contributor_profiles", tok, {"select": "id,full_name", "id": f"in.({','.join(ruids)})"})[0].json() if ruids else [])}
    for r in reports:
        r["material_title"] = mats.get(r["material_id"], {}).get("material_title", "Deleted material")
        r["uploader_name"] = mats.get(r["material_id"], {}).get("student_name", "—")
        r["reporter_name"] = profs.get(r["reporter_id"], {}).get("full_name", "Student")
    return jsonify({"items": reports})


@app.post("/api/admin/reports/<report_id>/resolve")
def api_admin_resolve_report(report_id: str):
    u, tok, fail = _require_admin()
    if fail:
        return fail
    d = request.get_json(silent=True) or {}
    st = d.get("status", "resolved")
    sb_patch("reports", {"status": st, "admin_note": (d.get("admin_note") or "")[:500], "resolved_by": u["id"]}, tok, {"id": f"eq.{report_id}"}, "return=minimal")
    return jsonify({"message": f"Report marked as {st}."})


@app.post("/api/admin/announcements")
def api_admin_announcement():
    u, tok, fail = _require_admin()
    if fail:
        return fail
    d = request.get_json(silent=True) or {}
    title, msg, branch = (d.get("title") or "").strip(), (d.get("message") or "").strip(), (d.get("target_branch") or "ALL").strip()
    if not title or not msg:
        return err("Title and message are required.")
    params = {"select": "id", "is_active": "eq.true"}
    if branch != "ALL":
        params["branch"] = f"eq.{branch}"
    ur, _ = sb_get("profiles", tok, params)
    users = ur.json() if ur.status_code == 200 else []
    for usr in users:
        sb_post("notifications", {"user_id": usr["id"], "type": "announcement", "title": title, "message": msg, "link": "#/explore"}, tok, "return=minimal")
    sb_post("announcements", {"title": title, "message": msg, "target_branch": branch, "recipients_count": len(users), "created_by": u["id"]}, tok, "return=minimal")
    return jsonify({"message": f"Announcement sent to {len(users)} student(s)."}), 201


@app.post("/api/admin/catalog/<entity>")
def api_admin_catalog_add(entity: str):
    u, tok, fail = _require_admin()
    if fail:
        return fail
    d = request.get_json(silent=True) or {}
    if entity == "colleges":
        payload = {"name": (d.get("name") or "").strip(), "code": (d.get("code") or "").strip(), "city": (d.get("city") or "").strip(), "state": (d.get("state") or "").strip()}
    elif entity == "departments":
        payload = {"name": (d.get("name") or "").strip(), "code": (d.get("code") or "").strip(), "description": (d.get("description") or "").strip()}
    elif entity == "subjects":
        payload = {"name": (d.get("name") or "").strip(), "code": (d.get("code") or "").strip(), "department_name": (d.get("department_name") or "").strip(), "semester": (d.get("semester") or "").strip()}
    else:
        return err("Unknown catalog.", 404)
    r = sb_post(entity, payload, tok)
    if r.status_code not in (200, 201):
        return err("Could not add entry.")
    return jsonify({"message": "Added successfully."}), 201


@app.delete("/api/admin/catalog/<entity>/<item_id>")
def api_admin_catalog_delete(entity: str, item_id: str):
    u, _, fail = _require_admin()
    if fail:
        return fail
    return err("Deleting catalog data is disabled. Users can only delete their own uploaded files.", 403)


# ---------------------------------------------------------------------------
# Static Frontend Serving & SPA Fallback (with no-cache headers)
# ---------------------------------------------------------------------------
@app.get("/css/<path:filename>")
def serve_css(filename: str):
    r = send_from_directory(PUBLIC_DIR / "css", filename)
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.get("/js/<path:filename>")
def serve_js(filename: str):
    r = send_from_directory(PUBLIC_DIR / "js", filename)
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.get("/assets/<path:filename>")
def serve_assets(filename: str):
    return send_from_directory(PUBLIC_DIR / "assets", filename)


@app.get("/")
@app.get("/<path:path>")
def serve_spa(path: str = ""):
    r = send_from_directory(PUBLIC_DIR, "index.html")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    host = "0.0.0.0" if os.environ.get("RENDER") else os.environ.get("HOST", "127.0.0.1")
    app.run(host=host, port=port, debug=False)
