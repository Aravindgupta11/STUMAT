# STUMAT (Student Material Hub)

> **Learn Together. Share Knowledge. Grow Together.**  
> *"One Student Shares. Thousands of Students Learn."*

A complete, modern, responsive, full-stack student-to-student educational material-sharing platform built with a **navy blue, white & royal purple** SaaS interface, light & dark mode, secure authentication, admin approval workflow, real file uploads/previews/downloads, advanced multi-filter search, bookmarks, ratings, comments, reporting, notifications, and full **Supabase PostgreSQL + RLS + Storage** schema readiness.

---

## Quick Start (Runs Immediately — Zero External Setup Required)

```powershell
python seed.py
python server.py
```

Open **http://127.0.0.1:8000** in your browser.

> Your environment already has Python 3.14, `tornado`, and `argon2-cffi` installed — no extra packages or Node.js are required.

### Seeded Demo Accounts (Local Mode)
| Role | Email | Password |
| :--- | :--- | :--- |
| **Administrator** | `admin@onedaybatters.edu` | `Admin@12345` |
| **Student** | `aarav@aec.edu` | `Student@123` |
| **Student** | `ananya@nitt.edu` | `Student@123` |
| **Student** | `rohan@jntuh.edu` | `Student@123` |
| **Student** | `priya@vit.edu` | `Student@123` |

*(You can also register brand-new student accounts directly on the website. All statistics shown on the site are computed live from the database.)*

---

## Project Structure

```
.
├── server.py               # Tornado full-stack backend (REST API, auth, RBAC, rate limits, secure uploads/downloads)
├── db.py                   # SQLite schema mirroring all 12 Supabase tables + indexes + sessions + audit logs
├── seed.py                 # Idempotent seed script creating demo accounts & real valid PDF study materials
├── requirements.txt        # tornado, argon2-cffi
├── .env.example            # Optional SMTP, port, rate-limit, and Supabase configuration
├── data/app.db             # Auto-created SQLite database
├── uploads/                # Private disk storage (served ONLY via authenticated endpoints)
├── supabase/
│   ├── schema.sql          # Full PostgreSQL schema, 12 tables, triggers, indexes, RLS & Storage policies
│   ├── seed.sql            # Initial colleges, departments & subjects for Supabase
│   └── SETUP.md            # Step-by-step Supabase deployment guide
└── public/
    ├── index.html          # SPA shell
    ├── css/styles.css      # Light/Dark SaaS design system & responsive layouts
    └── js/
        ├── config.js       # Public app config (never put service_role keys here)
        ├── icons.js        # Inline SVG icons (works offline)
        ├── api.js          # REST API client with XHR upload progress
        ├── ui.js           # Modals, toasts, cards, skeletons, previewer, sidebar shell
        ├── app.js          # Client-side hash router, navbar, mobile drawer, Ctrl+K search
        └── pages/          # home, auth, dashboard, explore, detail, upload, my-uploads, bookmarks, community, notifications, profile, admin
```

---

## Key Features Implemented

- **Homepage:** Hero section, live DB stats, recently uploaded, most downloaded, popular subjects, browse by department, how it works, why choose us, footer pages (About, Contact, Privacy, Terms).
- **Secure Auth:** Register (all 7 fields), Argon2id password hashing, HttpOnly SameSite=Lax DB-backed sessions, email verification tokens, forgot & reset password flows, logout.
- **Student Dashboard:** Sidebar with all 8 required items, personalized welcome, live stats, upload statuses, bookmarks, recommendations, notifications, quick actions.
- **3-Section Upload Wizard:** Auto-filled Student Info, Subject Info, Material Upload Info with drag-and-drop, PDF/DOC/DOCX/PPT/PPTX extension + magic-byte validation, 25 MB limit, upload progress bar, local PDF preview, remove file, confirmation summary screen, and `SUBMIT MATERIAL` button.
- **Advanced Search & Multi-Filtering:** Search suggestions + simultaneous filters for Subject, Code, College, Branch, Year of Study, Semester, Unit, Material Type, Upload Year, Exam Prep Mode, Sorting, and Pagination.
- **Document Library & Details:** Authenticated inline PDF preview & secure download tracking, bookmarks, 1–5 star ratings, comments with helpful votes, report modal, related recommendations.
- **My Uploads & Bookmarks:** Track Pending/Approved/Rejected statuses + moderator notes, edit details, replace file, delete, download stats, manage saved bookmarks.
- **Community & Notifications:** Contributor leaderboard, recently active contributors, college-wise library, subject collections, notification centre with read/unread filtering.
- **Admin Dashboard:** Protected server-side via `admin_roles`. Overview & live activity log, pending approval queue with inline document preview & approve/reject reason, all materials moderation, student account management (suspend/activate/admin role), reports resolution, colleges/departments/subjects CRUD, and targeted announcements.

---

## Supabase Cloud Migration

See [`supabase/SETUP.md`](supabase/SETUP.md) for instructions to deploy PostgreSQL tables (`profiles`, `colleges`, `departments`, `subjects`, `materials`, `bookmarks`, `comments`, `ratings`, `notifications`, `reports`, `admin_roles`, `downloads`), Row Level Security policies, private Storage bucket policies, and Auth email verification.
