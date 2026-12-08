"""End-to-end QA for the Dairy Farm Management System (Flask test client).

Run:  python3 test_flow.py   (reseeds the DB first)
Covers: public pages, login per role, backend permission enforcement by
direct URL, every form workflow, CSRF rejection, PDF/CSV export, uploads,
persistence, notifications, audit log, search.
"""
import io
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
os.chdir(BASE)

import seed  # noqa: E402
seed.main()

import app as appmod  # noqa: E402
from app import app  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  %s" % name)
    else:
        FAIL += 1
        print("FAIL  %s  %s" % (name, extra))


def csrf(client):
    with client.session_transaction() as sess:
        return sess.get("_csrf", "")


def login(client, email, pw):
    client.get("/login")  # seeds the session CSRF token via the context processor
    token = csrf(client)
    return client.post("/login", data={"email": email, "password": pw,
                                       "csrf_token": token}, follow_redirects=True)


LOGINS = {
    "super_admin": ("admin@dairyfarm.local", "admin123"),
    "admin": ("manager-admin@dairyfarm.local", "student123"),
    "farm_manager": ("manager@dairyfarm.local", "student123"),
    "veterinarian": ("vet@dairyfarm.local", "student123"),
    "worker": ("worker@dairyfarm.local", "student123"),
    "buyer": ("buyer@dairyfarm.local", "student123"),
}

client = app.test_client()

# --- public pages
r = client.get("/")
check("home 200", r.status_code == 200, str(r.status_code))
check("home title", b"Dairy Farm" in r.data)
r = client.get("/login")
check("login page 200 + title", r.status_code == 200 and b"Log in" in r.data)
r = client.get("/dashboard")
check("dashboard redirects when logged out", r.status_code == 302)
r = client.get("/cattle")
check("cattle redirects when logged out", r.status_code == 302)

# --- wrong password + CSRF
r = client.post("/login", data={"email": "admin@dairyfarm.local",
                                "password": "wrong", "csrf_token": csrf(client)},
                follow_redirects=True)
check("wrong password rejected", b"Wrong email or password" in r.data)
r = client.post("/login", data={"email": "admin@dairyfarm.local", "password": "admin123"})
check("POST without CSRF token -> 403", r.status_code == 403, str(r.status_code))

# --- per-role login + dashboard
for role, (email, pw) in LOGINS.items():
    c = app.test_client()
    r = login(c, email, pw)
    check("login %s" % role, r.status_code == 200 and b"Dashboard" in r.data or b"Good day" in r.data,
          str(r.status_code))
    r = c.get("/dashboard")
    check("dashboard %s 200" % role, r.status_code == 200, str(r.status_code))

# --- permission matrix by direct URL (403 expected where forbidden)
FORBIDDEN = {
    "veterinarian": ["/cattle/new", "/milk/new", "/feed/type/new", "/sales/new",
                     "/workers/new", "/users", "/audit", "/settings"],
    "worker": ["/cattle/new", "/health/new", "/breeding/new", "/sales/new",
               "/workers", "/users", "/audit", "/settings", "/feed/type/new"],
    "buyer": ["/cattle", "/milk", "/feed", "/health", "/breeding", "/workers",
              "/users", "/audit", "/settings", "/cattle/new", "/sales/new"],
    "farm_manager": ["/users", "/audit", "/settings"],
    "admin": ["/settings"],
}
for role, urls in FORBIDDEN.items():
    c = app.test_client()
    login(c, *LOGINS[role])
    for u in urls:
        r = c.get(u)
        check("%s forbidden %s" % (role, u), r.status_code == 403, str(r.status_code))

# --- super admin can open everything
c = app.test_client()
login(c, *LOGINS["super_admin"])
for u in ["/cattle", "/milk", "/feed", "/health", "/breeding", "/buyers",
          "/sales", "/workers", "/users", "/audit", "/settings", "/reports",
          "/notifications", "/profile", "/search?q=Gulabo"]:
    r = c.get(u)
    check("super_admin GET %s" % u, r.status_code == 200, str(r.status_code))

# --- workflows as farm manager
m = app.test_client()
login(m, *LOGINS["farm_manager"])
tok = csrf(m)

def post(path, data, files=None):
    d = dict(data)
    d["csrf_token"] = tok
    return m.post(path, data=d, content_type="multipart/form-data" if files else None,
                  follow_redirects=True)

r = post("/cattle/new", {"tag_id": "DF-099", "name": "TestCow", "breed": "Sahiwal",
                         "gender": "Female", "age_years": "3", "status": "milking",
                         "health_status": "Healthy", "notes": "QA cow"})
check("create cattle", b"DF-099" in r.data, r.data[:200].decode(errors="ignore"))
r = post("/cattle/new", {"tag_id": "DF-099", "name": "Dup", "breed": "Sahiwal",
                         "gender": "Female", "age_years": "3"})
check("duplicate tag rejected", b"already exists" in r.data)
r = m.get("/cattle?q=TestCow")
check("cattle search finds new animal", b"TestCow" in r.data)
r = m.get("/cattle?sort=age_years&dir=asc&page=2")
check("cattle pagination page 2", r.status_code == 200)

r = post("/milk/new", {"cattle_id": "1", "record_date": "2026-11-20",
                       "morning_litres": "8", "evening_litres": "7"})
check("record milk", b"Milk record saved" in r.data)
r = post("/milk/new", {"cattle_id": "1", "record_date": "2026-11-20",
                       "morning_litres": "8", "evening_litres": "7"})
check("duplicate milk date rejected", b"already exists" in r.data)
r = post("/milk/new", {"cattle_id": "1", "record_date": "2026-12-05",
                       "morning_litres": "999", "evening_litres": "7"})
check("milk yield range validated", b"between 0 and 100" in r.data)

r = post("/feed/type/new", {"name": "QA Feed", "category": "Concentrate",
                            "stock_kg": "10", "reorder_level_kg": "50",
                            "cost_per_unit": "10", "supplier": "QA"})
check("add feed type", b"Feed type added" in r.data)
r = m.get("/feed?low=1")
check("low-stock filter shows QA feed", b"QA Feed" in r.data)
r = post("/feed/schedule/new", {"cattle_id": "1", "feed_type_id": "1",
                                "quantity_kg": "3", "feeding_time": "Morning",
                                "frequency": "Daily", "start_date": "2026-12-07"})
check("feeding schedule", b"Feeding schedule saved" in r.data)

r = post("/health/new", {"cattle_id": "1", "record_type": "Vaccination",
                         "title": "QA Vaccine", "record_date": "2026-12-07",
                         "cost": "100"})
check("health record", b"Health record saved" in r.data)
r = post("/breeding/new", {"cattle_id": "1", "event_type": "Heat Observed",
                           "event_date": "2026-12-07", "outcome": "QA"})
check("breeding record", b"Breeding record saved" in r.data)
r = post("/buyers/new", {"name": "QA Buyer", "contact_person": "QA",
                         "phone": "+92 300 0000000"})
check("add buyer", b"Buyer added" in r.data)
r = post("/sales/new", {"buyer_id": "1", "sale_date": "2026-12-07",
                        "litres": "50", "price_per_litre": "180"})
check("record sale", b"Sale recorded" in r.data)
r = m.get("/sales")
check("sales list shows new sale", b"50.0 L" in r.data or b"50" in r.data)
# payment on the newest sale (find its id)
import sqlite3
db = sqlite3.connect(os.path.join(BASE, "dairyfarm.db"))
sale_id = db.execute("SELECT id FROM sales ORDER BY id DESC LIMIT 1").fetchone()[0]
db.close()
r = post("/sales/%d/payment" % sale_id, {"amount": "4500", "payment_date": "2026-12-07",
                                         "method": "Cash"})
check("record payment (partial)", b"Payment of Rs 4500 recorded" in r.data)
r = m.get("/sales/%d" % sale_id)
check("sale detail shows partial", b"Partial" in r.data)
r = post("/sales/%d/payment" % sale_id, {"amount": "999999", "payment_date": "2026-12-07"})
check("overpayment rejected", b"no more than the amount still due" in r.data)
r = post("/sales/%d/payment" % sale_id, {"amount": "4500", "payment_date": "2026-12-07"})
check("final payment settles sale", b"Payment of Rs 4500 recorded" in r.data)
r = m.get("/sales/%d" % sale_id)
check("sale now Paid", b"Paid" in r.data)

r = post("/workers/new", {"name": "QA Worker", "role_title": "Milker",
                          "salary": "40000", "shift": "Morning", "status": "Active"})
check("add worker", b"Worker added" in r.data)

# --- uploads: valid image + rejected extension
png = (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100), "cow.png")
r = m.post("/cattle/new", data={"csrf_token": tok, "tag_id": "DF-100", "name": "PhotoCow",
                                "breed": "Sahiwal", "gender": "Female", "age_years": "2",
                                "status": "calf", "health_status": "Healthy",
                                "photo": png}, content_type="multipart/form-data",
           follow_redirects=True)
check("cattle photo upload accepted", b"DF-100" in r.data)
exe = (io.BytesIO(b"MZ" + b"\x00" * 100), "evil.exe")
r = m.post("/cattle/new", data={"csrf_token": tok, "tag_id": "DF-101", "name": "BadCow",
                                "breed": "Sahiwal", "gender": "Female", "age_years": "2",
                                "status": "calf", "health_status": "Healthy",
                                "photo": exe}, content_type="multipart/form-data",
           follow_redirects=True)
check("exe upload rejected", b"must be a JPG, PNG or WebP" in r.data)

# --- reports, search, notifications, profile, settings, audit
for kind in ["milk", "sales", "cattle", "health", "dues"]:
    r = m.get("/reports/%s.pdf" % kind)
    check("PDF %s" % kind, r.status_code == 200 and r.data[:5] == b"%PDF-",
          str(r.status_code) + " " + r.data[:20].decode(errors="ignore"))
    r = m.get("/reports/%s.csv" % kind)
    check("CSV %s" % kind, r.status_code == 200 and b"," in r.data)
r = m.get("/search?q=Gulabo")
check("global search", b"Gulabo" in r.data)
r = m.get("/notifications")
check("notifications page", r.status_code == 200)
r = post("/notifications/read-all", {})
check("mark all notifications read", b"marked as read" in r.data)
r = post("/profile", {"name": "Tayyaba Yaseen", "phone": "+92 300 3333333"})
check("profile update", b"Profile updated" in r.data)
r = post("/profile/password", {"current_password": "student123",
                               "new_password": "student123"})
check("password change (same pw)", b"Password changed" in r.data)

# settings: manager forbidden, super admin allowed
r = post("/settings", {"farm_name": "Hack Farm", "milk_price_per_litre": "180"})
check("manager cannot POST settings", r.status_code == 403, str(r.status_code))
s = app.test_client()
login(s, *LOGINS["super_admin"])
tok_s = csrf(s)
r = s.post("/settings", data={"csrf_token": tok_s, "farm_name": "Usman Dairy Farm",
                              "farm_location": "Burewala", "milk_price_per_litre": "185",
                              "currency": "PKR"}, follow_redirects=True)
check("super admin updates settings", b"Settings saved" in r.data)
r = s.post("/settings", data={"csrf_token": tok_s, "farm_name": "Usman Dairy Farm",
                              "farm_location": "Burewala", "milk_price_per_litre": "185",
                              "currency": "PKR"}, follow_redirects=True)
# restore price 180 for demo consistency
db = sqlite3.connect(os.path.join(BASE, "dairyfarm.db"))
db.execute("UPDATE settings SET value='180' WHERE key='milk_price_per_litre'")
db.commit()
db.close()

# users: admin can create, worker cannot
a = app.test_client()
login(a, *LOGINS["admin"])
tok_a = csrf(a)
r = a.post("/users/new", data={"csrf_token": tok_a, "name": "QA User",
                               "email": "qa@dairyfarm.local", "role": "worker",
                               "password": "qa12345"}, follow_redirects=True)
check("admin creates user", b"User created" in r.data)
w = app.test_client()
login(w, *LOGINS["worker"])
r = w.get("/users")
check("worker forbidden /users", r.status_code == 403, str(r.status_code))

# audit log records the activity
r = s.get("/audit")
check("audit log shows activity", b"create" in r.data.lower() and r.status_code == 200)
r = s.get("/audit?q=QA")
check("audit search", r.status_code == 200)

# buyer sees only own sales
b = app.test_client()
login(b, *LOGINS["buyer"])
r = b.get("/sales")
check("buyer sales page scoped", r.status_code == 200 and b"Al-Noor" in r.data)
r = b.get("/sales/1")
check("buyer blocked from another buyer's sale", r.status_code == 403, str(r.status_code))

# XSS: stored payload must be escaped
r = post("/buyers/new", {"name": "<script>alert(1)</script>", "contact_person": "x"})
check("xss payload stored safely (escaped in list)",
      b"<script>alert(1)</script>" not in m.get("/buyers?q=script").data)

# persistence: data survives a fresh connection
db = sqlite3.connect(os.path.join(BASE, "dairyfarm.db"))
n = db.execute("SELECT COUNT(*) FROM cattle WHERE tag_id IN ('DF-099','DF-100')").fetchone()[0]
check("persistence (2 QA cattle in DB)", n == 2, str(n))
db.close()

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
