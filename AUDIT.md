# Security Audit — Study Group Matcher (the app this system replaces)

Audited: `~/workspace/projects/study-group-matcher/` — `app.py`, `schema.sql`,
`seed.py`, `templates/`, `static/style.css`. Date: 2026-12-07.
Auditor's note: this audit records what the old app did right and wrong so
the Dairy Farm system can keep the good house pattern (Flask + SQLite +
Jinja + vanilla CSS, `seed.py` rebuilds the DB, `PORT` env var, gunicorn
deploy) and fix every weakness below.

## What the old app did RIGHT (kept)

| Area | Evidence |
|---|---|
| Password hashing | `werkzeug.security.generate_password_hash` / `check_password_hash` in `app.py` and `seed.py` — no plaintext passwords. |
| SQL injection | All queries use `?` parameterised placeholders; no string-built SQL with user input (the `LIKE` patterns are passed as parameters). |
| XSS | Jinja auto-escaping is on by default; templates use `{{ ... }}` (no `\|safe` anywhere). |
| Foreign keys | `PRAGMA foreign_keys = ON` per connection; schema uses `REFERENCES`. |
| Input validation | Some: required fields checked, `group_size` clamped to 2–6, duplicate-email check. |
| Session | Flask signed cookie session, `session["user_id"]` only. |

## Weaknesses found (all fixed in the Dairy Farm build)

### 1. No CSRF protection — HIGH
Every state-changing route is a plain `<form method="POST">` with no token
(`join`, `approve`, `decline`, `close`, `message`, `profile`, `register`,
`login`, admin delete). Any site the user visits while logged in could
submit those forms cross-origin. **Fix:** per-session CSRF token, verified
on every POST; all forms carry it.

### 2. Hardcoded development secret key — HIGH
`app.secret_key = "study-group-matcher-dev-key"` committed in source, with
only a comment saying to change it. Anyone with the source can forge
sessions. **Fix:** secret key from the `SECRET_KEY` environment variable;
a random per-install key is generated and stored outside the repo if none
is set; no production credential is hardcoded.

### 3. `debug=True` in production entry point — MEDIUM
`app.run(..., debug=True)` — the Werkzeug debugger exposes an interactive
console on error. **Fix:** debug only when `FLASK_DEBUG=1`; EC2 runs under
gunicorn.

### 4. Backend permission enforcement is thin — MEDIUM
- `is_admin` is a bare integer flag on the user row; there is no role model
  at all, so no least-privilege separation.
- `/admin` checks `is_admin`, but there is no central `require_role`
  decorator — each route re-implements its own check (or none).
- Several GET routes that change nothing are fine, but **all** authorisation
  is ad-hoc; a missed check on a new route silently opens it.
- **Fix:** a role enum (`super_admin`, `admin`, `farm_manager`,
  `veterinarian`, `worker`, `buyer`), a central `PERMISSIONS` matrix, and a
  `@require_roles(...)` decorator applied to every route. The UI hides
  buttons by role, but the backend re-checks on every request — hiding a
  button is never the enforcement.

### 5. No audit logging — MEDIUM
No record of who created, changed or deleted anything. An admin deleting a
request (`/admin/delete-request`) leaves no trace. **Fix:** an `audit_log`
table (actor, action, entity, entity id, details, IP, timestamp) written on
every mutation, plus an audit-log viewer for Super Admin / Admin.

### 6. No rate limiting / login throttling — MEDIUM
Login accepts unlimited attempts; no lockout, no failed-login logging.
**Fix:** failed logins are logged to the audit log and a short lockout
applies after 5 failed attempts in 15 minutes (per account).

### 7. Foreign keys declared but not enforced on delete — LOW
Schema uses `REFERENCES` but no `ON DELETE CASCADE/SET NULL`, so deleting a
user/request leaves orphans unless the code deletes children manually
(admin delete does this by hand for 2 tables — easy to miss a third).
**Fix:** explicit `ON DELETE CASCADE` / `SET NULL` clauses in the schema.

### 8. No file-upload handling at all — N/A in old app, NEW risk here
The old app had no uploads. The Dairy Farm app adds cattle photos, so:
whitelist extensions (`.jpg .jpeg .png .webp`), 2 MB limit,
`werkzeug.utils.secure_filename`, randomised stored names, uploads served
from a dedicated folder, never executed.

### 9. Weak session hygiene — LOW
No `SESSION_COOKIE_HTTPONLY` / `SAMESITE` / `PERMANENT_SESSION_LIFETIME`
settings, no session regeneration on login (session fixation), logout only
clears the cookie. **Fix:** secure cookie flags set, `session.permanent`
with a 2-hour lifetime, session cleared and regenerated on login/logout.

### 10. No input length limits / sanitisation beyond strip — LOW
Free-text fields (`note`, message `text`) have no length cap and are stored
raw. **Fix:** max lengths enforced server-side on every field, numeric
ranges validated (e.g. milk litres 0–100, age 0–30), dates validated,
whitelisted sort/filter values only.

### 11. No pagination — LOW
`/browse` and `/admin` return every row. **Fix:** sorting + pagination on
every list table (page size 10, whitelisted sort columns).

## Summary
The old app's password hashing and parameterised queries were sound. Its
real gaps were CSRF, a hardcoded secret, debug mode, ad-hoc authorisation
with no roles, and zero audit trail — all of which the Dairy Farm system
addresses by design (see `README.md`, "Security" section).
