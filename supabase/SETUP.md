# Supabase Setup Guide — One_-day-_Batters

Out of the box, **One_-day-_Batters** runs as a complete, self-contained full-stack web application using the local Python + SQLite backend (`server.py` + `db.py`) so every feature works immediately with zero external setup.

When you are ready to deploy with **Supabase** (PostgreSQL + Supabase Auth + Storage + Row Level Security), follow these steps:

## 1. Create a Supabase Project
1. Go to [supabase.com](https://supabase.com) and create a new project.
2. Under **Project Settings → API**, copy:
   - **Project URL** (`https://xxxx.supabase.co`)
   - **Anon / Publishable Key** (safe for frontend)
   - **NEVER** paste the `service_role` key into frontend files.

## 2. Run the Database Schema & Seed
1. Open **SQL Editor** in your Supabase dashboard.
2. Paste and run `supabase/schema.sql`.
   This creates all 12 tables:
   `profiles`, `colleges`, `departments`, `subjects`, `materials`, `bookmarks`, `comments`, `ratings`, `notifications`, `reports`, `admin_roles`, `downloads`, plus indexes, triggers, the `public_profiles` safe view, the `record_download` RPC, Row Level Security (RLS) policies, and the private `study-materials` Storage bucket with policies.
3. Paste and run `supabase/seed.sql` to populate initial colleges, departments, and subjects.

## 3. Configure Authentication & Email Verification
1. Go to **Authentication → Providers → Email**.
2. Enable **Confirm email** so students must verify their email before signing in.
3. Under **Authentication → URL Configuration**, add your site URL and redirect URLs (e.g., `http://127.0.0.1:8000` and your production domain).
4. Optional: configure custom SMTP under **Authentication → Email Templates / SMTP Settings**.

## 4. Assign Your First Admin Account
1. Register your account normally on the website.
2. In Supabase **Table Editor → profiles**, copy your user `id` (UUID).
3. Run in SQL Editor:
   ```sql
   insert into public.admin_roles (user_id, role)
   values ('YOUR-USER-UUID-HERE', 'super_admin');
   ```

## 5. Secure Storage Settings
The `study-materials` bucket created by `schema.sql` is **private** (`public = false`) with:
- Max file size: **25 MB**
- Allowed MIME types: PDF, DOC, DOCX, PPT, PPTX
- Read policy: authenticated users can access approved materials, their own uploads, or all files if admin.
- Upload policy: authenticated users can upload only under their own `{user_id}/...` prefix.
- Always generate short-lived signed URLs (`createSignedUrl(path, 60)`) for previews/downloads.

## 6. Connect Frontend Config (Never Expose Service Keys)
Update `public/js/config.js` with your `supabaseUrl` and `supabaseAnonKey`.
(In local mode, leave them empty and run `python server.py`.)
