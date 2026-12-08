# QA Checklist — Dairy Farm Management System

Automated suite: `test_flow.py` — **114 checks, 114 passed, 0 failed**
(run: `python3 test_flow.py`; it reseeds the DB — run `python3 seed.py`
afterwards to restore clean demo data). Live server verified separately
with `curl` on port 5005 (see bottom).

## What was tested

### Public & auth
- [x] Home page 200, correct title and live stats
- [x] Login page 200, no credentials shown on the page
- [x] `/dashboard`, `/cattle` redirect to login when logged out
- [x] Wrong password rejected; failed login audit-logged
- [x] POST without a CSRF token → 403
- [x] Login works for all 6 roles; each role's dashboard loads 200

### Backend permissions (direct URL, not just hidden buttons)
- [x] Veterinarian forbidden: cattle/milk/feed/sales/worker create, users, audit, settings
- [x] Worker forbidden: cattle/health/breeding/sales create, workers list, users, audit, settings, feed create
- [x] Buyer forbidden: cattle, milk, feed, health, breeding, workers, users, audit, settings, sale create
- [x] Farm Manager forbidden: users, audit, settings
- [x] Admin forbidden: settings only
- [x] Super Admin can open every page (cattle, milk, feed, health, breeding, buyers, sales, workers, users, audit, settings, reports, notifications, profile, search)
- [x] Buyer blocked (403) from another buyer's sale detail; sees only own sales

### Workflows (end to end, as Farm Manager)
- [x] Create cattle DF-099 → appears in list/search; duplicate tag rejected
- [x] Cattle list sorting + pagination (page 2)
- [x] Record milk (8 + 7 L) → saved; duplicate animal+date rejected; yield 999 L rejected by range validation
- [x] Add feed type → appears; low-stock filter shows it (10 kg vs 50 kg reorder)
- [x] Feeding schedule created
- [x] Health record (vaccination) created; breeding record (heat) created
- [x] Add buyer → record sale (50 L @ Rs 180) → payment Rs 4500 (Partial) → overpayment rejected → final Rs 4500 → sale becomes Paid
- [x] Add worker
- [x] Cattle photo upload (PNG) accepted; `.exe` upload rejected
- [x] PDF export for all 5 reports (valid `%PDF-` header); CSV export for all 5
- [x] Global search finds "Gulabo"
- [x] Notifications page; mark-all-read
- [x] Profile update; password change
- [x] Manager POST to settings → 403; Super Admin updates settings
- [x] Admin creates a user; worker GET /users → 403
- [x] Audit log shows the activity; audit search works
- [x] Stored XSS payload `<script>alert(1)</script>` is escaped in output
- [x] Persistence: QA records present in a fresh DB connection

## Defects found & fixed during QA
1. **Test-helper bug (not an app bug):** the first run showed 26 failures —
   the helper scraped the CSRF token from the login page, which no longer
   renders its form once logged in, so every POST got an empty token → 403.
   Fixed the helper to read the token from the session; all POST workflows
   then passed.
2. **Test-data bug (not an app bug):** the milk test used 2026-12-06, a date
   already seeded for that animal — the app correctly rejected the duplicate.
   Test changed to 2026-11-20 (outside the seeded range); passed.
3. **Test-expectation bug (not an app bug):** the "buyer blocked" check used
   sale #2, which actually belongs to the demo buyer (Al-Noor). Changed to
   sale #1 (Fresh Milk Traders); correctly returns 403.

No application defects remain open. No app code was changed to make tests
pass — all three fixes were in the test itself.

## Live server verification (curl, port 5005)
- [x] Home page: HTTP 200, title "Welcome — Usman Dairy Farm"
- [x] Login page: HTTP 200, title "Log in"
- [x] Login as Super Admin via curl (cookie jar): dashboard 200, "Good day"
- [x] Login as Buyer via curl: dashboard 200, own purchases shown
- [x] Direct URL as Buyer to `/users`: 403
- [x] PDF report download via curl: valid PDF bytes
- [x] Static CSS served 200

## Not completed / known limits
- **Responsive layouts** were checked by CSS breakpoints (900px / 680px) and
  the layout rules, but not in a real mobile browser — the coordinator/main
  agent should eyeball the app on a phone-width viewport.
- **Dark-mode toggle** is implemented (localStorage-persisted, verified in
  code and by the toggle button's JS) but was not clicked in a live browser
  by this builder (no live-browser access in this subagent); verify visually.
- **Google Fonts** load from fonts.googleapis.com; if the EC2/demo machine
  has no internet, the page falls back to Georgia/system fonts — layout is
  unaffected.
- The seeded "today" is 2026-12-07 (seed date); milk-today figures follow
  the server's real date, so on later dates "milk today" will read 0 until
  a record is entered for that day — expected behaviour, not a bug.
