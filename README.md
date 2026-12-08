# Dairy Farm Management System

**For:** Tayyaba Yaseen (SAP 70186520) — replaces the Study Group Matcher app
on **port 5005**. **Stack:** Python Flask + SQLite (plain `sqlite3`, no ORM)
+ Jinja templates + vanilla CSS — the same house pattern as the app it
replaces, with its security gaps fixed (see `AUDIT.md`).

A complete, production-style farm system: cattle registry, daily milk
production with yield analytics, feeding schedules & feed inventory, health
& vaccination records, breeding & calving, milk sales / buyers / payments /
dues, workers, role-based dashboards, reports (PDF + CSV), global search,
notifications, activity feed, audit log, profile settings and system
configuration. Every button and form works against the real database —
no placeholders, no fake charts, no dead links.

## Project layout

```
dairy-farm/
  app.py            # the whole backend: routes, roles, CSRF, audit, PDF export
  schema.sql        # 14 tables, foreign keys with ON DELETE rules, indexes
  seed.py           # demo users (6 roles), 12 cattle, 98 milk records, sales…
  dairyfarm.db      # created by seed.py
  test_flow.py      # 114 automated end-to-end checks (see QA-CHECKLIST.md)
  AUDIT.md          # security audit of the Study Group Matcher app it replaces
  QA-CHECKLIST.md   # what was tested and what was fixed
  templates/        # 31 Jinja templates (base, dashboards, all CRUD pages…)
  static/style.css  # custom premium CSS — wheat gold / deep brown / cream
  static/uploads/   # cattle & profile photos (whitelisted, 2 MB max)
  instance/secret.key  # auto-generated random session key (not a credential)
```

## Run locally

```bash
python3 -m venv venv
source venv/bin/activate
pip install flask
python3 seed.py
python3 app.py
```

Open http://localhost:5005

To run the automated checks: `python3 test_flow.py` (reseeds the DB, then
runs 114 checks — run `python3 seed.py` afterwards to restore clean demo
data). Set a production secret with `SECRET_KEY=<random-string>`; without
it the app uses the generated key in `instance/secret.key`.

## Demo accounts

Six demo accounts are seeded in the database by `seed.py` — one per role
(Super Admin, Admin, Farm Manager, Veterinarian, Worker, Buyer). Logins are
shared with the teacher separately and are not printed in this document.
Passwords are hashed with Werkzeug (`generate_password_hash`).

## Roles & permissions (enforced on the backend)

A `PERMISSIONS` matrix in `app.py` plus a `@require_perm(...)` decorator on
every route. The sidebar hides links a role cannot use, but the backend
re-checks on every request — a hidden button is never the enforcement.

- **Super Admin** — everything, including system settings and user management.
- **Admin** — everything except system settings.
- **Farm Manager** — cattle, milk, feed, health, breeding, sales, payments,
  workers, reports. No users, audit log or settings.
- **Veterinarian** — health & breeding (edit), cattle/milk/feed (view), reports.
- **Worker** — record milk, view cattle/feed, reports. Nothing else.
- **Buyer** — sees only their own purchases and dues, plus reports.

Each role gets its own dashboard: managers see milk-today/month, herd,
sales, dues, a 14-day yield chart, yield per animal, upcoming calving and
vaccinations due; buyers see only their own purchases and balances.

## Security

- Passwords hashed (Werkzeug); login throttling — 5 failed attempts lock
  the account for 15 minutes; failed logins are audit-logged.
- CSRF token on **every** POST (verified in `before_request`); sessions are
  regenerated on login, HttpOnly + SameSite=Lax cookies, 2-hour lifetime.
- Secret key from `SECRET_KEY` env or a generated `instance/secret.key` —
  never hardcoded.
- Parameterised queries everywhere (no SQL injection); Jinja auto-escaping
  (no XSS — verified with a stored `<script>` payload test).
- Server-side validation on every field (ranges, dates, lengths, whitelisted
  sort columns); uploads whitelisted to JPG/PNG/WebP, 2 MB, randomised
  safe names via `secure_filename`.
- Audit log on every login, creation, change, deletion and export, with an
  audit-log viewer (Super Admin / Admin).
- `debug` is off unless `FLASK_DEBUG=1`.

## Design

Premium enterprise SaaS, custom CSS only — no Bootstrap. Wheat gold
(`#b98a2f`), deep brown (`#3a2a18`) and cream (`#faf5ea`); Fraunces + Inter
(Google Fonts with system fallbacks); sidebar navigation; server-rendered
SVG-style bar charts from live DB data; dark mode **and** light mode with a
working toggle (persisted in `localStorage`); responsive down to mobile;
loading/empty states on every list.

## Deploy on AWS EC2 (Ubuntu) — port 5005

1. In the EC2 console, open port **5005** in the instance's security group
   (Inbound rules → Add rule → Custom TCP, port 5005, source 0.0.0.0/0).
   (If the Study Group Matcher service is still running on 5005, stop it
   first — this app replaces it.)
2. Copy the project to the instance:
   ```bash
   scp -i my-key.pem -r dairy-farm ubuntu@<PUBLIC-IP>:~/
   ```
3. On the instance:
   ```bash
   sudo apt update && sudo apt install -y python3-venv
   cd ~/dairy-farm
   python3 -m venv venv && source venv/bin/activate
   pip install flask gunicorn
   python3 seed.py
   ```
4. Run it (keeps running after you log out):
   ```bash
   nohup gunicorn -b 0.0.0.0:5005 app:app &
   ```
   Or for a quick demo: `PORT=5005 python3 app.py`
   (do not copy the `venv/` folder to EC2 — create it there instead).
5. Share the public IP with Sir: `http://<PUBLIC-IP>:5005`

For a systemd service that auto-starts on boot, see the pattern in
`~/workspace/projects/DEPLOY-ALL-FIVE.md` (same `gunicorn -b 0.0.0.0:5005
app:app`, `Restart=always`, working directory `~/dairy-farm`).

## 2-minute class demo script

1. **Home page** — "This is a Dairy Farm Management System. One place for
   the whole farm — cattle, milk, feed, health, breeding, sales, workers."
2. **Log in as Farm Manager** —
   "Milk today, milk this month, herd size, sales and dues — and this chart
   is the real yield of the last 14 days, straight from the database."
3. **Record milk** — "Morning 8 litres, evening 7 — the total and the
   per-animal average update everywhere instantly."
4. **Cattle → Gulabo (DF-001)** — "Her whole history on one page: milk,
   vaccinations, breeding, feeding."
5. **Feed** — "Dry fodder is below its reorder level, so the dashboard
   warns us in red. Sales → a buyer with an unpaid balance — record a
   payment and the due drops to zero."
6. **Log in as Buyer** — "A buyer
   sees only their own purchases. Try opening another buyer's sale and the
   server refuses — permissions are enforced on the backend, not just by
   hiding buttons."
7. **Reports** — "Every report downloads as a real PDF or CSV of live data."
8. **Wrap up** — "Flask, SQLite, plain HTML and CSS. Fourteen tables, six
   roles, an audit log of everything anyone does."

## Run with Docker

The image seeds its own database at build time (see the `RUN python3
seed.py` step in the `Dockerfile`): the app only creates its tables when
run as `python3 app.py`, and gunicorn never takes that path, so the
container is built with the demo data already in place — exactly the
manual seed step from the EC2 deploy above. No database file is copied
into the image; `seed.py` recreates `dairyfarm.db` from `schema.sql`.

```bash
# Build the offline wheelhouse first (the Dockerfile installs from it):
python3 -m pip wheel --no-cache-dir -w vendor -r requirements.txt
docker build -t dairy-farm:latest .
docker run -d --name dairy-farm -p 5005:5005 dairy-farm:latest
```

Open http://localhost:5005 (demo accounts are seeded by `seed.py`). Stop it with
`docker stop dairy-farm && docker rm dairy-farm`. Data written while the
container runs lives inside the container and is lost when it is removed
— for persistent data, mount a volume over `/app/dairyfarm.db` (and
re-seed once with `docker exec dairy-farm python3 seed.py` if the mounted
file is empty). A `docker-compose.yml` is not included yet; the two
commands above are the whole setup.

## CI (Jenkins)

`Jenkinsfile` is a declarative pipeline (agent: any) with five stages:

1. **Checkout** — clones `file:///home/hatch/workspace/projects/dairy-farm`,
   branch `main`.
2. **Test** — installs `requirements.txt`, then `python3 -m py_compile
   app.py` plus `python3 -c "import app"` as a syntax/import check (no
   `qa_test.py` exists in this repo; output is saved to `test.log`). The
   full QA suite is `test_flow.py` — 114 end-to-end checks via the Flask
   test client — run it manually with `python3 test_flow.py`; it reseeds
   the DB first, so it is not wired into the pipeline.
3. **Docker Build** — `docker build -t dairy-farm:latest .`
4. **Smoke Test** — runs the container detached on port 5005, retries
   `curl` for up to 30 s, then `curl -f http://localhost:5005/` must
   return 200.
5. **Archive** — archives `test.log` as a build artifact.

`post: always` stops and removes the smoke-test container, so no stray
container is left behind after any run.
