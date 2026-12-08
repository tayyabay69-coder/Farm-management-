"""Seed demo data for the Dairy Farm Management System.

Run:  python3 seed.py   (deletes dairyfarm.db and rebuilds it)

Demo logins (documented in README.md):
  Super Admin:  admin@dairyfarm.local   / admin123
  Admin:        manager-admin@dairyfarm.local / student123
  Farm Manager: manager@dairyfarm.local / student123
  Veterinarian: vet@dairyfarm.local     / student123
  Worker:       worker@dairyfarm.local  / student123
  Buyer:        buyer@dairyfarm.local   / student123
"""

import os
import random
import sqlite3
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "dairyfarm.db")
TODAY = date(2026, 12, 7)

USERS = [
    ("Super Admin", "admin@dairyfarm.local", "super_admin", "admin123", "+92 300 1111111"),
    ("Ayesha Admin", "manager-admin@dairyfarm.local", "admin", "student123", "+92 300 2222222"),
    ("Tayyaba Yaseen", "manager@dairyfarm.local", "farm_manager", "student123", "+92 300 3333333"),
    ("Dr. Bilal Vet", "vet@dairyfarm.local", "veterinarian", "student123", "+92 300 4444444"),
    ("Usman Worker", "worker@dairyfarm.local", "worker", "student123", "+92 300 5555555"),
    ("Hassan Buyer", "buyer@dairyfarm.local", "buyer", "student123", "+92 300 6666666"),
]

CATTLE = [
    # tag, name, breed, gender, age, status, health
    ("DF-001", "Gulabo", "Sahiwal", "Female", 5.0, "milking", "Healthy"),
    ("DF-002", "Chandni", "Sahiwal", "Female", 4.0, "milking", "Healthy"),
    ("DF-003", "Rani", "Friesian Cross", "Female", 6.0, "milking", "Healthy"),
    ("DF-004", "Noor", "Jersey Cross", "Female", 3.0, "milking", "Healthy"),
    ("DF-005", "Meena", "Sahiwal", "Female", 7.0, "dry", "Healthy"),
    ("DF-006", "Soni", "Red Sindhi", "Female", 2.0, "milking", "Under Treatment"),
    ("DF-007", "Lali", "Friesian Cross", "Female", 5.0, "milking", "Healthy"),
    ("DF-008", "Kali", "Sahiwal", "Female", 8.0, "dry", "Healthy"),
    ("DF-009", "Choti", "Jersey Cross", "Female", 1.0, "calf", "Healthy"),
    ("DF-010", "Bholu", "Sahiwal", "Male", 1.0, "calf", "Healthy"),
    ("DF-011", "Heera", "Sahiwal", "Female", 4.0, "sick", "Critical"),
    ("DF-012", "Moti", "Red Sindhi", "Female", 3.0, "milking", "Recovering"),
]

FEED_TYPES = [
    ("Wanda (Concentrate)", "Concentrate", "kg", 320.0, 100.0, 85.0, "Punjab Feeds, Lahore"),
    ("Green Fodder (Barseem)", "Fodder", "kg", 1500.0, 500.0, 12.0, "Local Farm, Burewala"),
    ("Dry Fodder (Hay)", "Fodder", "kg", 45.0, 100.0, 25.0, "Local Farm, Burewala"),
    ("Cotton Seed Cake", "Concentrate", "kg", 180.0, 80.0, 95.0, "Punjab Feeds, Lahore"),
    ("Mineral Mixture", "Supplement", "kg", 25.0, 20.0, 450.0, "Vet Pharma, Lahore"),
    ("Maize Silage", "Silage", "kg", 900.0, 300.0, 18.0, "Silage Traders, Vehari"),
]

BUYERS = [
    ("Al-Noor Dairy Shop", "Hassan Raza", "+92 321 7777777", "hassan@alnoor.pk", "Main Bazaar, Burewala", "buyer@dairyfarm.local"),
    ("Fresh Milk Traders", "Imran Sheikh", "+92 333 8888888", "imran@freshmilk.pk", "Grain Market, Lahore", None),
    ("City Milk Centre", "Sara Ahmed", "+92 345 9999999", "sara@citymilk.pk", "Model Town, Lahore", None),
]

WORKERS = [
    ("Usman Worker", "Milker", "+92 300 5555555", "worker@dairyfarm.local", "Morning & evening milking", "Morning", 45000, "2025-01-15", "Active", "worker@dairyfarm.local"),
    ("Ali Raza", "Feeder", "+92 311 1234567", "ali@farm.local", "Feeding & fodder cutting", "Morning", 38000, "2025-03-01", "Active", None),
    ("Ahmed Khan", "Cleaner", "+92 312 2345678", "ahmed@farm.local", "Shed cleaning & waste", "Evening", 35000, "2025-06-10", "Active", None),
    ("Fatima Noor", "Calf Caretaker", "+92 313 3456789", "fatima@farm.local", "Calf feeding & care", "Morning", 40000, "2026-02-01", "On Leave", None),
]


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    with open(os.path.join(BASE_DIR, "schema.sql")) as f:
        db.executescript(f.read())

    user_ids = {}
    for name, email, role, pw, phone in USERS:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, role, phone) VALUES (?,?,?,?,?)",
            (name, email, generate_password_hash(pw), role, phone))
        user_ids[email] = cur.lastrowid

    db.executemany(
        "INSERT INTO settings (key, value) VALUES (?,?)",
        [("farm_name", "Usman Dairy Farm"),
         ("farm_location", "Burewala, Punjab, Pakistan"),
         ("milk_price_per_litre", "180"),
         ("currency", "PKR"),
         ("low_stock_alert", "1"),
         ("records_per_page", "10")])

    cattle_ids = {}
    for tag, name, breed, gender, age, status, health in CATTLE:
        cur = db.execute(
            "INSERT INTO cattle (tag_id, name, breed, gender, age_years, status, health_status, created_by)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (tag, name, breed, gender, age, status, health, user_ids["manager@dairyfarm.local"]))
        cattle_ids[tag] = cur.lastrowid

    # Milk: 14 days of records for milking cows, realistic yields.
    random.seed(42)
    base_yield = {"DF-001": 14, "DF-002": 12, "DF-003": 18, "DF-004": 11,
                  "DF-006": 9, "DF-007": 15, "DF-012": 10}
    for day_off in range(13, -1, -1):
        d = TODAY - timedelta(days=day_off)
        for tag, base in base_yield.items():
            total = round(base + random.uniform(-1.5, 1.5), 1)
            morning = round(total * 0.55, 1)
            evening = round(total - morning, 1)
            db.execute(
                "INSERT INTO milk_records (cattle_id, record_date, morning_litres, evening_litres, recorded_by)"
                " VALUES (?,?,?,?,?)",
                (cattle_ids[tag], d.isoformat(), morning, evening, user_ids["worker@dairyfarm.local"]))

    feed_ids = {}
    for name, cat, unit, stock, reorder, cost, supplier in FEED_TYPES:
        cur = db.execute(
            "INSERT INTO feed_types (name, category, unit, stock_kg, reorder_level_kg, cost_per_unit, supplier)"
            " VALUES (?,?,?,?,?,?,?)", (name, cat, unit, stock, reorder, cost, supplier))
        feed_ids[name] = cur.lastrowid

    for tag, feed, qty, time in [
            ("DF-001", "Wanda (Concentrate)", 4.0, "Morning"),
            ("DF-001", "Green Fodder (Barseem)", 20.0, "Morning"),
            ("DF-003", "Wanda (Concentrate)", 5.0, "Morning"),
            ("DF-003", "Maize Silage", 15.0, "Evening"),
            ("DF-002", "Cotton Seed Cake", 2.0, "Evening"),
            ("DF-007", "Wanda (Concentrate)", 4.5, "Morning"),
            ("DF-009", "Mineral Mixture", 0.2, "Morning")]:
        db.execute(
            "INSERT INTO feeding_schedules (cattle_id, feed_type_id, quantity_kg, feeding_time, start_date, created_by)"
            " VALUES (?,?,?,?,?,?)",
            (cattle_ids[tag], feed_ids[feed], qty, time, (TODAY - timedelta(days=30)).isoformat(),
             user_ids["manager@dairyfarm.local"]))

    health = [
        ("DF-001", "Vaccination", "FMD Vaccination", "Foot-and-mouth disease vaccine, dose 1.", "Dr. Bilal Vet", -20, 160, 2500),
        ("DF-003", "Vaccination", "HS Vaccination", "Haemorrhagic septicaemia vaccine.", "Dr. Bilal Vet", -15, 165, 1800),
        ("DF-006", "Treatment", "Mastitis Treatment", "Antibiotic course, 5 days. Milk withheld.", "Dr. Bilal Vet", -3, None, 4200),
        ("DF-011", "Treatment", "Fever & Weakness", "IV fluids and antibiotics. Isolated in sick pen.", "Dr. Bilal Vet", -1, None, 6500),
        ("DF-012", "Checkup", "Post-Calving Checkup", "Uterus normal, appetite returning.", "Dr. Bilal Vet", -5, None, 1200),
        ("DF-002", "Deworming", "Quarterly Deworming", "Albendazole oral dose.", "Dr. Bilal Vet", -10, 80, 900),
        ("DF-005", "Checkup", "Dry Period Checkup", "Healthy, due to calve in 6 weeks.", "Dr. Bilal Vet", -7, None, 1000),
    ]
    for tag, rtype, title, details, vet, off, due_in, cost in health:
        d = TODAY + timedelta(days=off)
        due = (TODAY + timedelta(days=due_in)).isoformat() if due_in else None
        db.execute(
            "INSERT INTO health_records (cattle_id, record_type, title, details, vet_name, record_date, next_due_date, cost, recorded_by)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (cattle_ids[tag], rtype, title, details, vet, d.isoformat(), due, cost, user_ids["vet@dairyfarm.local"]))

    breeding = [
        ("DF-001", "Insemination", -120, "Sahiwal Bull SB-07 (AI)", 155, None, None, "Confirmed pregnant"),
        ("DF-005", "Pregnancy Check", -45, None, 40, None, None, "Pregnant, 7 months"),
        ("DF-012", "Calving", -18, None, None, "DF-013", "Female", "Healthy calf born"),
        ("DF-003", "Insemination", -30, "Friesian Bull FR-12 (AI)", 245, None, None, "Awaiting pregnancy check"),
        ("DF-002", "Heat Observed", -2, None, None, None, None, "Heat observed, AI scheduled"),
    ]
    for tag, etype, off, sire, calve_in, calf, cgender, outcome in breeding:
        d = TODAY + timedelta(days=off)
        calve = (TODAY + timedelta(days=calve_in)).isoformat() if calve_in else None
        db.execute(
            "INSERT INTO breeding_records (cattle_id, event_type, event_date, sire_info, expected_calving_date, calf_tag_id, calf_gender, outcome, recorded_by)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (cattle_ids[tag], etype, d.isoformat(), sire, calve, calf, cgender, outcome, user_ids["manager@dairyfarm.local"]))

    buyer_ids = {}
    for name, person, phone, email, addr, uemail in BUYERS:
        cur = db.execute(
            "INSERT INTO buyers (name, contact_person, phone, email, address, user_id) VALUES (?,?,?,?,?,?)",
            (name, person, phone, email, addr, user_ids.get(uemail) if uemail else None))
        buyer_ids[name] = cur.lastrowid

    # Sales: 14 days, ~85-95 litres/day sold at Rs 180/L.
    sale_ids = []
    for day_off in range(13, -1, -1):
        d = TODAY - timedelta(days=day_off)
        litres = round(random.uniform(82, 95), 1)
        buyer = list(buyer_ids.values())[day_off % 3]
        status = "Paid" if day_off > 2 else ("Partial" if day_off == 2 else "Unpaid")
        cur = db.execute(
            "INSERT INTO sales (buyer_id, sale_date, litres, price_per_litre, payment_status, created_by)"
            " VALUES (?,?,?,?,?,?)",
            (buyer, d.isoformat(), litres, 180.0, status, user_ids["manager@dairyfarm.local"]))
        sale_ids.append((cur.lastrowid, litres * 180.0, status))

    for sale_id, total, status in sale_ids:
        if status == "Paid":
            db.execute("INSERT INTO payments (sale_id, amount, payment_date, method, received_by) VALUES (?,?,?,?,?)",
                       (sale_id, round(total, 2), TODAY.isoformat(), "Bank Transfer", user_ids["manager@dairyfarm.local"]))
        elif status == "Partial":
            db.execute("INSERT INTO payments (sale_id, amount, payment_date, method, received_by) VALUES (?,?,?,?,?)",
                       (sale_id, round(total * 0.5, 2), TODAY.isoformat(), "Cash", user_ids["manager@dairyfarm.local"]))

    for name, title, phone, email, duty, shift, salary, hire, status, uemail in WORKERS:
        db.execute(
            "INSERT INTO workers (name, role_title, phone, email, duty, shift, salary, hire_date, status, user_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (name, title, phone, email, duty, shift, salary, hire, status,
             user_ids.get(uemail) if uemail else None))

    # Notifications + a few audit entries
    for uid in user_ids.values():
        db.execute("INSERT INTO notifications (user_id, title, message, link) VALUES (?,?,?,?)",
                   (uid, "Welcome to Dairy Farm", "Your demo account is ready. Explore your dashboard.", "/dashboard"))
    db.execute("INSERT INTO notifications (user_id, title, message, link) VALUES (?,?,?,?)",
               (user_ids["vet@dairyfarm.local"], "Vaccination due soon",
                "FMD booster for Gulabo (DF-001) is due in about 5 months — review the health calendar.", "/health"))
    db.execute("INSERT INTO notifications (user_id, title, message, link) VALUES (?,?,?,?)",
               (user_ids["manager@dairyfarm.local"], "Low feed stock",
                "Dry Fodder (Hay) is below its reorder level (45 kg left).", "/feed"))
    db.execute("INSERT INTO audit_log (user_id, user_email, action, entity, details) VALUES (?,?,?,?,?)",
               (user_ids["admin@dairyfarm.local"], "admin@dairyfarm.local", "seed", "system", "Demo database seeded."))

    db.commit()
    for t in ["users", "cattle", "milk_records", "feed_types", "feeding_schedules",
              "health_records", "breeding_records", "buyers", "sales", "payments",
              "workers", "notifications"]:
        print(t, db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    db.close()


if __name__ == "__main__":
    main()
