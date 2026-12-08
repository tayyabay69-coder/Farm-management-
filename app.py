"""Dairy Farm Management System — Tayyaba Yaseen (SAP 70186520).

Replaces the Study Group Matcher app on port 5005.
Stack: Flask + SQLite (plain sqlite3) + Jinja + vanilla CSS — same house
pattern as the app it replaces, with the security gaps from AUDIT.md fixed:
CSRF tokens on every POST, env-based secret key, role-based backend
permissions on every route, audit logging, login throttling, secure uploads.

Run:  python3 seed.py && python3 app.py   ->  http://localhost:5005
Deploy: see README.md (gunicorn on EC2, port 5005).
"""

import os
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timedelta

from flask import (
    Flask, g, redirect, render_template, request, session, url_for,
    flash, abort, send_file, Response
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "dairyfarm.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# --- secret key: env first, else a persistent random key in instance/ ---
_key_file = os.path.join(BASE_DIR, "instance", "secret.key")
if os.environ.get("SECRET_KEY"):
    app.secret_key = os.environ["SECRET_KEY"]
elif os.path.exists(_key_file):
    with open(_key_file) as f:
        app.secret_key = f.read().strip()
else:
    os.makedirs(os.path.dirname(_key_file), exist_ok=True)
    app.secret_key = secrets.token_hex(32)
    with open(_key_file, "w") as f:
        f.write(app.secret_key)

app.config.update(
    PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,  # 2 MB uploads
)
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
PER_PAGE = 10
TODAY = date.today

ROLES = ["super_admin", "admin", "farm_manager", "veterinarian", "worker", "buyer"]
ROLE_LABELS = {
    "super_admin": "Super Admin", "admin": "Admin",
    "farm_manager": "Farm Manager", "veterinarian": "Veterinarian",
    "worker": "Worker", "buyer": "Buyer",
}

# Permission matrix — enforced on the BACKEND by @require_perm.
_ALL = {"cattle_view", "cattle_edit", "milk_view", "milk_edit", "feed_view",
        "feed_edit", "health_view", "health_edit", "breeding_view",
        "breeding_edit", "sales_view", "sales_edit", "payments_edit",
        "workers_view", "workers_edit", "users_manage", "settings_manage",
        "audit_view", "reports_view"}
PERMISSIONS = {
    "super_admin": set(_ALL),
    "admin": set(_ALL) - {"settings_manage"},
    "farm_manager": {"cattle_view", "cattle_edit", "milk_view", "milk_edit",
                     "feed_view", "feed_edit", "health_view", "health_edit",
                     "breeding_view", "breeding_edit", "sales_view",
                     "sales_edit", "payments_edit", "workers_view",
                     "workers_edit", "reports_view"},
    "veterinarian": {"cattle_view", "milk_view", "feed_view", "health_view",
                     "health_edit", "breeding_view", "breeding_edit",
                     "reports_view"},
    "worker": {"cattle_view", "milk_view", "milk_edit", "feed_view",
               "reports_view"},
    "buyer": {"sales_view", "reports_view"},
}


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    if not os.path.exists(DB_PATH):
        with app.app_context():
            db = get_db()
            with open(os.path.join(BASE_DIR, "schema.sql")) as f:
                db.executescript(f.read())
            db.commit()


def setting(key, default=""):
    row = get_db().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


# ---------------------------------------------------------------- helpers
def current_user():
    if "user_id" not in session:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?",
                            (session["user_id"],)).fetchone()


def can(perm):
    user = current_user()
    return bool(user) and perm in PERMISSIONS.get(user["role"], set())


def require_perm(perm):
    def deco(fn):
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if perm not in PERMISSIONS.get(user["role"], set()):
                abort(403)
            return fn(*args, **kwargs)
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco


def login_required(fn):
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.context_processor
def inject_globals():
    user = current_user()
    unread = 0
    if user:
        unread = get_db().execute(
            "SELECT COUNT(*) n FROM notifications WHERE user_id=? AND is_read=0",
            (user["id"],)).fetchone()["n"]
    return {"csrf_token": csrf_token(), "current_user_obj": user,
            "unread_count": unread, "role_labels": ROLE_LABELS,
            "farm_name": setting("farm_name", "Dairy Farm"),
            "today": TODAY().isoformat()}


@app.before_request
def check_csrf():
    if request.method == "POST":
        token = request.form.get("csrf_token", "")
        if not token or token != session.get("_csrf"):
            abort(403)


def audit(action, entity=None, entity_id=None, details=""):
    user = current_user()
    db = get_db()
    db.execute(
        "INSERT INTO audit_log (user_id, user_email, action, entity, entity_id, details, ip_address)"
        " VALUES (?,?,?,?,?,?,?)",
        (user["id"] if user else None, user["email"] if user else "anonymous",
         action, entity, entity_id, details[:500],
         request.remote_addr or ""))
    db.commit()


def notify(user_id, title, message, link=""):
    db = get_db()
    db.execute("INSERT INTO notifications (user_id, title, message, link) VALUES (?,?,?,?)",
               (user_id, title, message, link))
    db.commit()


def notify_roles(roles, title, message, link=""):
    db = get_db()
    rows = db.execute(
        "SELECT id FROM users WHERE role IN (%s)" % ",".join("?" * len(roles)),
        roles).fetchall()
    for r in rows:
        db.execute("INSERT INTO notifications (user_id, title, message, link) VALUES (?,?,?,?)",
                   (r["id"], title, message, link))
    db.commit()


def clean(text, max_len=500):
    return (text or "").strip()[:max_len]


def parse_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def valid_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return value
    except (TypeError, ValueError):
        return None


def save_upload(file_storage):
    """Whitelisted, size-limited, safe-named upload. Returns stored name or None."""
    if not file_storage or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return None
    name = secure_filename(file_storage.filename)
    stored = uuid.uuid4().hex[:12] + "_" + name
    file_storage.save(os.path.join(UPLOAD_DIR, stored))
    return stored


def paginate(query, params, page, sort_col, sort_dir, allowed_sorts, default_sort):
    """Whitelisted sorting + pagination. Returns (rows, page, total_pages, total)."""
    if sort_col not in allowed_sorts:
        sort_col = default_sort
    if sort_dir not in ("asc", "desc"):
        sort_dir = "desc"
    db = get_db()
    total = db.execute("SELECT COUNT(*) n FROM (%s)" % query, params).fetchone()["n"]
    total_pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = max(1, min(page, total_pages))
    rows = db.execute(
        "%s ORDER BY %s %s LIMIT ? OFFSET ?" % (query, sort_col, sort_dir),
        params + [PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
    return rows, page, total_pages, total


def page_args(default_sort):
    return (request.args.get("q", "").strip(),
            request.args.get("sort", default_sort),
            request.args.get("dir", "desc"),
            parse_int(request.args.get("page"), 1) or 1)


# ---------------------------------------------------------------- PDF reports
def build_pdf(title, subtitle, headers, rows):
    """Minimal dependency-free PDF writer (Helvetica, A4 portrait)."""
    def esc(s):
        return str(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    lines = []
    y = 800
    content = []
    content.append("BT /F2 18 Tf 60 %d Td (%s) Tj ET" % (y, esc(title)))
    y -= 24
    content.append("BT /F1 10 Tf 60 %d Td (%s) Tj ET" % (y, esc(subtitle)))
    y -= 30
    header = "  |  ".join(headers)
    content.append("BT /F2 10 Tf 60 %d Td (%s) Tj ET" % (y, esc(header)))
    y -= 16
    content.append("BT /F1 10 Tf 60 %d Td (%s) Tj ET" % (y, esc("-" * 110)))
    y -= 18
    for row in rows:
        if y < 60:
            content.append("BT /F1 9 Tf 60 800 Td (continued...) Tj ET")
            y = 800
        text = "  |  ".join("" if v is None else str(v) for v in row)
        content.append("BT /F1 9 Tf 60 %d Td (%s) Tj ET" % (y, esc(text[:160])))
        y -= 15
    stream = "\n".join(content).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)
    return bytes(out)


# ---------------------------------------------------------------- auth / landing
@app.route("/")
def index():
    db = get_db()
    user = current_user()
    stats = {
        "cattle": db.execute("SELECT COUNT(*) n FROM cattle WHERE status NOT IN ('sold','deceased')").fetchone()["n"],
        "milk_today": db.execute(
            "SELECT COALESCE(SUM(total_litres),0) t FROM milk_records WHERE record_date=?",
            (TODAY().isoformat(),)).fetchone()["t"],
        "buyers": db.execute("SELECT COUNT(*) n FROM buyers").fetchone()["n"],
    }
    return render_template("index.html", user=user, stats=stats)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        now = datetime.now()
        if user and user["locked_until"]:
            try:
                locked = datetime.fromisoformat(user["locked_until"])
            except ValueError:
                locked = None
            if locked and locked > now:
                flash("Account locked after too many failed logins. Try again in a few minutes.")
                return redirect(url_for("login"))
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            session["_csrf"] = secrets.token_hex(16)
            db.execute("UPDATE users SET failed_logins=0, locked_until=NULL, last_login=? WHERE id=?",
                       (now.isoformat(timespec="seconds"), user["id"]))
            db.commit()
            audit("login", "user", user["id"], "Logged in")
            return redirect(url_for("dashboard"))
        if user:
            fails = (user["failed_logins"] or 0) + 1
            lock = None
            if fails >= 5:
                lock = (now + timedelta(minutes=15)).isoformat()
                fails = 0
            db.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?",
                       (fails, lock, user["id"]))
            db.commit()
            audit("failed_login", "user", user["id"], "Failed login attempt")
        flash("Wrong email or password.")
        return redirect(url_for("login"))
    return render_template("login.html", user=current_user())


@app.route("/logout")
def logout():
    user = current_user()
    if user:
        audit("logout", "user", user["id"], "Logged out")
    session.clear()
    return redirect(url_for("index"))


# ---------------------------------------------------------------- dashboard
@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    user = current_user()
    today = TODAY().isoformat()
    month_start = TODAY().replace(day=1).isoformat()
    milk_today = db.execute(
        "SELECT COALESCE(SUM(total_litres),0) t FROM milk_records WHERE record_date=?",
        (today,)).fetchone()["t"]
    milk_month = db.execute(
        "SELECT COALESCE(SUM(total_litres),0) t FROM milk_records WHERE record_date>=?",
        (month_start,)).fetchone()["t"]
    herd = db.execute(
        "SELECT COUNT(*) n FROM cattle WHERE status NOT IN ('sold','deceased')").fetchone()["n"]
    milking = db.execute("SELECT COUNT(*) n FROM cattle WHERE status='milking'").fetchone()["n"]
    sick = db.execute("SELECT COUNT(*) n FROM cattle WHERE status='sick' OR health_status IN ('Critical','Under Treatment')").fetchone()["n"]
    low_feed = db.execute(
        "SELECT * FROM feed_types WHERE stock_kg <= reorder_level_kg ORDER BY stock_kg").fetchall()
    sales_month = db.execute(
        "SELECT COALESCE(SUM(total_amount),0) t FROM sales WHERE sale_date>=?",
        (month_start,)).fetchone()["t"]
    paid_month = db.execute(
        "SELECT COALESCE(SUM(p.amount),0) t FROM payments p JOIN sales s ON s.id=p.sale_id WHERE s.sale_date>=?",
        (month_start,)).fetchone()["t"]
    dues = db.execute(
        "SELECT COALESCE(SUM(s.total_amount),0) - COALESCE(SUM(p.paid),0) t "
        "FROM sales s LEFT JOIN (SELECT sale_id, SUM(amount) paid FROM payments GROUP BY sale_id) p "
        "ON p.sale_id=s.id").fetchone()["t"]
    # Last 14 days milk trend (real data) for the SVG chart
    trend = db.execute(
        "SELECT record_date d, SUM(total_litres) t FROM milk_records "
        "WHERE record_date >= date(?, '-13 days') GROUP BY record_date ORDER BY record_date",
        (today,)).fetchall()
    # Yield per animal, last 7 days
    per_animal = db.execute(
        "SELECT c.tag_id, c.name, COALESCE(SUM(m.total_litres),0) total, COUNT(m.id) days "
        "FROM cattle c LEFT JOIN milk_records m ON m.cattle_id=c.id AND m.record_date>=date(?, '-6 days') "
        "WHERE c.status='milking' GROUP BY c.id ORDER BY total DESC",
        (today,)).fetchall()
    upcoming_calving = db.execute(
        "SELECT b.*, c.tag_id, c.name FROM breeding_records b JOIN cattle c ON c.id=b.cattle_id "
        "WHERE b.expected_calving_date IS NOT NULL AND b.expected_calving_date >= ? "
        "ORDER BY b.expected_calving_date LIMIT 5", (today,)).fetchall()
    due_vaccines = db.execute(
        "SELECT h.*, c.tag_id, c.name FROM health_records h JOIN cattle c ON c.id=h.cattle_id "
        "WHERE h.next_due_date IS NOT NULL AND h.next_due_date <= date(?, '+30 days') "
        "ORDER BY h.next_due_date LIMIT 5", (today,)).fetchall()
    recent_activity = db.execute(
        "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT 8").fetchall()
    # Buyer sees only their own sales
    my_sales = []
    if user["role"] == "buyer":
        buyer = db.execute("SELECT * FROM buyers WHERE user_id=?", (user["id"],)).fetchone()
        if buyer:
            my_sales = db.execute(
                "SELECT s.*, COALESCE(SUM(p.amount),0) paid FROM sales s "
                "LEFT JOIN payments p ON p.sale_id=s.id WHERE s.buyer_id=? "
                "GROUP BY s.id ORDER BY s.sale_date DESC LIMIT 10", (buyer["id"],)).fetchall()
    return render_template("dashboard.html", user=user, milk_today=milk_today,
                           milk_month=milk_month, herd=herd, milking=milking,
                           sick=sick, low_feed=low_feed, sales_month=sales_month,
                           paid_month=paid_month, dues=dues, trend=trend,
                           per_animal=per_animal, upcoming_calving=upcoming_calving,
                           due_vaccines=due_vaccines, recent_activity=recent_activity,
                           my_sales=my_sales)


# ---------------------------------------------------------------- cattle
@app.route("/cattle")
@require_perm("cattle_view")
def cattle_list():
    q, sort, direction, page = page_args("tag_id")
    status = request.args.get("status", "")
    breed = request.args.get("breed", "")
    sql = "SELECT * FROM cattle WHERE 1=1"
    params = []
    if q:
        sql += " AND (lower(tag_id) LIKE ? OR lower(name) LIKE ? OR lower(breed) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 3
    if status:
        sql += " AND status=?"
        params.append(status)
    if breed:
        sql += " AND breed=?"
        params.append(breed)
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"tag_id": "tag_id", "name": "name", "breed": "breed",
         "age_years": "age_years", "status": "status"}, "tag_id")
    breeds = get_db().execute("SELECT DISTINCT breed FROM cattle ORDER BY breed").fetchall()
    return render_template("cattle_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction, status=status, breed=breed, breeds=breeds)


@app.route("/cattle/new", methods=["GET", "POST"])
@require_perm("cattle_edit")
def cattle_new():
    if request.method == "POST":
        tag = clean(request.form.get("tag_id"), 20).upper()
        name = clean(request.form.get("name"), 60)
        breed = clean(request.form.get("breed"), 60)
        gender = request.form.get("gender", "")
        age = parse_float(request.form.get("age_years"))
        status = request.form.get("status", "milking")
        health = request.form.get("health_status", "Healthy")
        birth = valid_date(request.form.get("birth_date") or "")
        if not tag or not name or not breed or gender not in ("Female", "Male") \
                or age is None or not (0 <= age <= 30) \
                or status not in ("milking", "dry", "calf", "sick", "sold", "deceased") \
                or health not in ("Healthy", "Under Treatment", "Recovering", "Critical"):
            flash("Please check the form — tag, name, breed, gender and a valid age (0–30) are required.")
            return redirect(url_for("cattle_new"))
        db = get_db()
        if db.execute("SELECT id FROM cattle WHERE tag_id=?", (tag,)).fetchone():
            flash("That tag ID already exists.")
            return redirect(url_for("cattle_new"))
        photo = save_upload(request.files.get("photo"))
        if request.files.get("photo") and request.files["photo"].filename and not photo:
            flash("Photo must be a JPG, PNG or WebP image under 2 MB.")
            return redirect(url_for("cattle_new"))
        cur = db.execute(
            "INSERT INTO cattle (tag_id, name, breed, gender, birth_date, age_years, status, health_status, photo, notes, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (tag, name, breed, gender, birth, age, status, health, photo,
             clean(request.form.get("notes"), 1000), current_user()["id"]))
        db.commit()
        audit("create", "cattle", cur.lastrowid, "Registered %s (%s)" % (name, tag))
        flash("Animal %s registered." % tag)
        return redirect(url_for("cattle_detail", cattle_id=cur.lastrowid))
    return render_template("cattle_form.html", user=current_user(), animal=None)


@app.route("/cattle/<int:cattle_id>")
@require_perm("cattle_view")
def cattle_detail(cattle_id):
    db = get_db()
    animal = db.execute("SELECT * FROM cattle WHERE id=?", (cattle_id,)).fetchone()
    if not animal:
        abort(404)
    milk = db.execute("SELECT * FROM milk_records WHERE cattle_id=? ORDER BY record_date DESC LIMIT 14",
                      (cattle_id,)).fetchall()
    avg = db.execute("SELECT COALESCE(AVG(total_litres),0) a FROM milk_records WHERE cattle_id=?",
                     (cattle_id,)).fetchone()["a"]
    health = db.execute("SELECT * FROM health_records WHERE cattle_id=? ORDER BY record_date DESC LIMIT 10",
                        (cattle_id,)).fetchall()
    breeding = db.execute("SELECT * FROM breeding_records WHERE cattle_id=? ORDER BY event_date DESC LIMIT 10",
                          (cattle_id,)).fetchall()
    feeding = db.execute(
        "SELECT f.*, t.name feed_name FROM feeding_schedules f JOIN feed_types t ON t.id=f.feed_type_id "
        "WHERE f.cattle_id=? ORDER BY f.start_date DESC LIMIT 10", (cattle_id,)).fetchall()
    return render_template("cattle_detail.html", user=current_user(), animal=animal,
                           milk=milk, avg=avg, health=health, breeding=breeding, feeding=feeding)


@app.route("/cattle/<int:cattle_id>/edit", methods=["GET", "POST"])
@require_perm("cattle_edit")
def cattle_edit(cattle_id):
    db = get_db()
    animal = db.execute("SELECT * FROM cattle WHERE id=?", (cattle_id,)).fetchone()
    if not animal:
        abort(404)
    if request.method == "POST":
        name = clean(request.form.get("name"), 60)
        breed = clean(request.form.get("breed"), 60)
        age = parse_float(request.form.get("age_years"))
        status = request.form.get("status", "milking")
        health = request.form.get("health_status", "Healthy")
        if not name or not breed or age is None or not (0 <= age <= 30) \
                or status not in ("milking", "dry", "calf", "sick", "sold", "deceased") \
                or health not in ("Healthy", "Under Treatment", "Recovering", "Critical"):
            flash("Please check the form values.")
            return redirect(url_for("cattle_edit", cattle_id=cattle_id))
        photo = animal["photo"]
        new_photo = save_upload(request.files.get("photo"))
        if new_photo:
            photo = new_photo
        db.execute(
            "UPDATE cattle SET name=?, breed=?, age_years=?, status=?, health_status=?, photo=?, notes=? WHERE id=?",
            (name, breed, age, status, health, photo, clean(request.form.get("notes"), 1000), cattle_id))
        db.commit()
        audit("update", "cattle", cattle_id, "Updated %s" % animal["tag_id"])
        flash("Animal updated.")
        return redirect(url_for("cattle_detail", cattle_id=cattle_id))
    return render_template("cattle_form.html", user=current_user(), animal=animal)


@app.route("/cattle/<int:cattle_id>/delete", methods=["POST"])
@require_perm("cattle_edit")
def cattle_delete(cattle_id):
    db = get_db()
    animal = db.execute("SELECT * FROM cattle WHERE id=?", (cattle_id,)).fetchone()
    if not animal:
        abort(404)
    db.execute("DELETE FROM cattle WHERE id=?", (cattle_id,))
    db.commit()
    audit("delete", "cattle", cattle_id, "Deleted %s (%s)" % (animal["name"], animal["tag_id"]))
    flash("Animal removed (its milk, health and breeding records were removed with it).")
    return redirect(url_for("cattle_list"))


# ---------------------------------------------------------------- milk
@app.route("/milk")
@require_perm("milk_view")
def milk_list():
    q, sort, direction, page = page_args("record_date")
    date_from = request.args.get("from", "")
    date_to = request.args.get("to", "")
    sql = ("SELECT m.*, c.tag_id, c.name FROM milk_records m JOIN cattle c ON c.id=m.cattle_id WHERE 1=1")
    params = []
    if q:
        sql += " AND (lower(c.tag_id) LIKE ? OR lower(c.name) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 2
    if valid_date(date_from):
        sql += " AND m.record_date>=?"
        params.append(date_from)
    if valid_date(date_to):
        sql += " AND m.record_date<=?"
        params.append(date_to)
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"record_date": "m.record_date", "total_litres": "m.total_litres",
         "tag_id": "c.tag_id"}, "m.record_date")
    total_litres = get_db().execute(
        "SELECT COALESCE(SUM(total_litres),0) t FROM milk_records").fetchone()["t"]
    return render_template("milk_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction, date_from=date_from, date_to=date_to,
                           total_litres=total_litres)


@app.route("/milk/new", methods=["GET", "POST"])
@require_perm("milk_edit")
def milk_new():
    db = get_db()
    animals = db.execute("SELECT * FROM cattle WHERE status='milking' ORDER BY tag_id").fetchall()
    if request.method == "POST":
        cattle_id = parse_int(request.form.get("cattle_id"))
        rec_date = valid_date(request.form.get("record_date") or "")
        morning = parse_float(request.form.get("morning_litres"))
        evening = parse_float(request.form.get("evening_litres"))
        if not cattle_id or not rec_date or morning is None or evening is None \
                or not (0 <= morning <= 100) or not (0 <= evening <= 100):
            flash("Choose an animal, a valid date and yields between 0 and 100 litres.")
            return redirect(url_for("milk_new"))
        if not db.execute("SELECT id FROM cattle WHERE id=?", (cattle_id,)).fetchone():
            flash("Unknown animal.")
            return redirect(url_for("milk_new"))
        try:
            cur = db.execute(
                "INSERT INTO milk_records (cattle_id, record_date, morning_litres, evening_litres, notes, recorded_by)"
                " VALUES (?,?,?,?,?,?)",
                (cattle_id, rec_date, morning, evening, clean(request.form.get("notes"), 500),
                 current_user()["id"]))
            db.commit()
        except sqlite3.IntegrityError:
            flash("A milk record already exists for that animal on that date — edit it from the list instead.")
            return redirect(url_for("milk_new"))
        audit("create", "milk_record", cur.lastrowid,
              "Milk %.1f L on %s" % (morning + evening, rec_date))
        flash("Milk record saved: %.1f litres." % (morning + evening))
        return redirect(url_for("milk_list"))
    return render_template("milk_form.html", user=current_user(), animals=animals,
                           today=TODAY().isoformat())


@app.route("/milk/<int:record_id>/delete", methods=["POST"])
@require_perm("milk_edit")
def milk_delete(record_id):
    db = get_db()
    db.execute("DELETE FROM milk_records WHERE id=?", (record_id,))
    db.commit()
    audit("delete", "milk_record", record_id, "Deleted milk record")
    flash("Milk record deleted.")
    return redirect(url_for("milk_list"))


# ---------------------------------------------------------------- feed
@app.route("/feed")
@require_perm("feed_view")
def feed_list():
    db = get_db()
    q, sort, direction, page = page_args("name")
    sql = "SELECT * FROM feed_types WHERE 1=1"
    params = []
    if q:
        sql += " AND lower(name) LIKE ?"
        params.append("%" + q.lower() + "%")
    if request.args.get("low") == "1":
        sql += " AND stock_kg <= reorder_level_kg"
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"name": "name", "stock_kg": "stock_kg", "cost_per_unit": "cost_per_unit"}, "name")
    schedules = db.execute(
        "SELECT f.*, t.name feed_name, c.tag_id, c.name cattle_name "
        "FROM feeding_schedules f JOIN feed_types t ON t.id=f.feed_type_id "
        "LEFT JOIN cattle c ON c.id=f.cattle_id ORDER BY f.start_date DESC LIMIT 20").fetchall()
    return render_template("feed_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction, schedules=schedules,
                           low_only=request.args.get("low") == "1")


@app.route("/feed/type/new", methods=["GET", "POST"])
@require_perm("feed_edit")
def feed_type_new():
    if request.method == "POST":
        name = clean(request.form.get("name"), 80)
        stock = parse_float(request.form.get("stock_kg"))
        reorder = parse_float(request.form.get("reorder_level_kg"))
        cost = parse_float(request.form.get("cost_per_unit"))
        if not name or stock is None or stock < 0 or reorder is None or reorder < 0 \
                or cost is None or cost < 0:
            flash("Name and non-negative stock, reorder level and cost are required.")
            return redirect(url_for("feed_type_new"))
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO feed_types (name, category, unit, stock_kg, reorder_level_kg, cost_per_unit, supplier)"
                " VALUES (?,?,?,?,?,?,?)",
                (name, clean(request.form.get("category"), 40) or "Concentrate",
                 clean(request.form.get("unit"), 10) or "kg", stock, reorder, cost,
                 clean(request.form.get("supplier"), 100)))
            db.commit()
        except sqlite3.IntegrityError:
            flash("A feed type with that name already exists.")
            return redirect(url_for("feed_type_new"))
        audit("create", "feed_type", cur.lastrowid, "Added feed %s" % name)
        flash("Feed type added.")
        return redirect(url_for("feed_list"))
    return render_template("feed_type_form.html", user=current_user(), feed=None)


@app.route("/feed/type/<int:feed_id>/edit", methods=["GET", "POST"])
@require_perm("feed_edit")
def feed_type_edit(feed_id):
    db = get_db()
    feed = db.execute("SELECT * FROM feed_types WHERE id=?", (feed_id,)).fetchone()
    if not feed:
        abort(404)
    if request.method == "POST":
        stock = parse_float(request.form.get("stock_kg"))
        reorder = parse_float(request.form.get("reorder_level_kg"))
        cost = parse_float(request.form.get("cost_per_unit"))
        name = clean(request.form.get("name"), 80)
        if not name or stock is None or stock < 0 or reorder is None or reorder < 0 \
                or cost is None or cost < 0:
            flash("Please check the values.")
            return redirect(url_for("feed_type_edit", feed_id=feed_id))
        db.execute(
            "UPDATE feed_types SET name=?, category=?, stock_kg=?, reorder_level_kg=?, cost_per_unit=?, supplier=? WHERE id=?",
            (name, clean(request.form.get("category"), 40), stock, reorder, cost,
             clean(request.form.get("supplier"), 100), feed_id))
        db.commit()
        audit("update", "feed_type", feed_id, "Updated feed %s (stock %.1f kg)" % (name, stock))
        if stock <= reorder:
            notify_roles(["farm_manager", "admin", "super_admin"],
                         "Low feed stock", "%s is at %.1f kg (reorder level %.1f kg)." % (name, stock, reorder), "/feed")
        flash("Feed type updated.")
        return redirect(url_for("feed_list"))
    return render_template("feed_type_form.html", user=current_user(), feed=feed)


@app.route("/feed/schedule/new", methods=["GET", "POST"])
@require_perm("feed_edit")
def feed_schedule_new():
    db = get_db()
    animals = db.execute("SELECT * FROM cattle ORDER BY tag_id").fetchall()
    feeds = db.execute("SELECT * FROM feed_types ORDER BY name").fetchall()
    if request.method == "POST":
        cattle_id = parse_int(request.form.get("cattle_id"))
        feed_id = parse_int(request.form.get("feed_type_id"))
        qty = parse_float(request.form.get("quantity_kg"))
        start = valid_date(request.form.get("start_date") or "")
        if not feed_id or qty is None or not (0 < qty <= 100) or not start \
                or not db.execute("SELECT id FROM feed_types WHERE id=?", (feed_id,)).fetchone():
            flash("Choose a feed, a quantity (0–100 kg) and a valid start date.")
            return redirect(url_for("feed_schedule_new"))
        cur = db.execute(
            "INSERT INTO feeding_schedules (cattle_id, feed_type_id, quantity_kg, feeding_time, frequency, start_date, end_date, notes, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (cattle_id or None, feed_id, qty, request.form.get("feeding_time", "Morning"),
             request.form.get("frequency", "Daily"), start,
             valid_date(request.form.get("end_date") or ""), clean(request.form.get("notes"), 500),
             current_user()["id"]))
        db.commit()
        audit("create", "feeding_schedule", cur.lastrowid, "Feeding schedule %.1f kg" % qty)
        flash("Feeding schedule saved.")
        return redirect(url_for("feed_list"))
    return render_template("feed_schedule_form.html", user=current_user(),
                           animals=animals, feeds=feeds, today=TODAY().isoformat())


@app.route("/feed/schedule/<int:sched_id>/delete", methods=["POST"])
@require_perm("feed_edit")
def feed_schedule_delete(sched_id):
    db = get_db()
    db.execute("DELETE FROM feeding_schedules WHERE id=?", (sched_id,))
    db.commit()
    audit("delete", "feeding_schedule", sched_id, "Deleted feeding schedule")
    flash("Feeding schedule deleted.")
    return redirect(url_for("feed_list"))


# ---------------------------------------------------------------- health
@app.route("/health")
@require_perm("health_view")
def health_list():
    q, sort, direction, page = page_args("record_date")
    rtype = request.args.get("type", "")
    sql = ("SELECT h.*, c.tag_id, c.name FROM health_records h JOIN cattle c ON c.id=h.cattle_id WHERE 1=1")
    params = []
    if q:
        sql += " AND (lower(c.tag_id) LIKE ? OR lower(h.title) LIKE ? OR lower(h.vet_name) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 3
    if rtype:
        sql += " AND h.record_type=?"
        params.append(rtype)
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"record_date": "h.record_date", "record_type": "h.record_type",
         "tag_id": "c.tag_id"}, "h.record_date")
    return render_template("health_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction, rtype=rtype)


@app.route("/health/new", methods=["GET", "POST"])
@require_perm("health_edit")
def health_new():
    db = get_db()
    animals = db.execute("SELECT * FROM cattle ORDER BY tag_id").fetchall()
    if request.method == "POST":
        cattle_id = parse_int(request.form.get("cattle_id"))
        rtype = request.form.get("record_type", "")
        title = clean(request.form.get("title"), 120)
        rec_date = valid_date(request.form.get("record_date") or "")
        cost = parse_float(request.form.get("cost"), 0) or 0
        if not cattle_id or rtype not in ("Checkup", "Vaccination", "Treatment", "Deworming", "Other") \
                or not title or not rec_date or cost < 0:
            flash("Animal, record type, title, valid date and a non-negative cost are required.")
            return redirect(url_for("health_new"))
        cur = db.execute(
            "INSERT INTO health_records (cattle_id, record_type, title, details, vet_name, record_date, next_due_date, cost, recorded_by)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (cattle_id, rtype, title, clean(request.form.get("details"), 1000),
             clean(request.form.get("vet_name"), 80) or current_user()["name"],
             rec_date, valid_date(request.form.get("next_due_date") or ""), cost,
             current_user()["id"]))
        db.commit()
        audit("create", "health_record", cur.lastrowid, "%s: %s" % (rtype, title))
        flash("Health record saved.")
        return redirect(url_for("health_list"))
    return render_template("health_form.html", user=current_user(), animals=animals,
                           today=TODAY().isoformat())


@app.route("/health/<int:record_id>/delete", methods=["POST"])
@require_perm("health_edit")
def health_delete(record_id):
    db = get_db()
    db.execute("DELETE FROM health_records WHERE id=?", (record_id,))
    db.commit()
    audit("delete", "health_record", record_id, "Deleted health record")
    flash("Health record deleted.")
    return redirect(url_for("health_list"))


# ---------------------------------------------------------------- breeding
@app.route("/breeding")
@require_perm("breeding_view")
def breeding_list():
    q, sort, direction, page = page_args("event_date")
    sql = ("SELECT b.*, c.tag_id, c.name FROM breeding_records b JOIN cattle c ON c.id=b.cattle_id WHERE 1=1")
    params = []
    if q:
        sql += " AND (lower(c.tag_id) LIKE ? OR lower(b.event_type) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 2
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"event_date": "b.event_date", "event_type": "b.event_type",
         "tag_id": "c.tag_id"}, "b.event_date")
    return render_template("breeding_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction)


@app.route("/breeding/new", methods=["GET", "POST"])
@require_perm("breeding_edit")
def breeding_new():
    db = get_db()
    animals = db.execute("SELECT * FROM cattle WHERE gender='Female' ORDER BY tag_id").fetchall()
    if request.method == "POST":
        cattle_id = parse_int(request.form.get("cattle_id"))
        etype = request.form.get("event_type", "")
        event_date = valid_date(request.form.get("event_date") or "")
        if not cattle_id or etype not in ("Insemination", "Pregnancy Check", "Calving", "Heat Observed") \
                or not event_date:
            flash("Animal, event type and a valid date are required.")
            return redirect(url_for("breeding_new"))
        cur = db.execute(
            "INSERT INTO breeding_records (cattle_id, event_type, event_date, sire_info, expected_calving_date, calf_tag_id, calf_gender, outcome, notes, recorded_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cattle_id, etype, event_date, clean(request.form.get("sire_info"), 120),
             valid_date(request.form.get("expected_calving_date") or ""),
             clean(request.form.get("calf_tag_id"), 20) or None,
             request.form.get("calf_gender") or None,
             clean(request.form.get("outcome"), 200), clean(request.form.get("notes"), 500),
             current_user()["id"]))
        db.commit()
        audit("create", "breeding_record", cur.lastrowid, "%s on %s" % (etype, event_date))
        if etype == "Calving":
            notify_roles(["farm_manager", "admin", "super_admin"],
                         "New calf born", "Calving recorded — see breeding records.", "/breeding")
        flash("Breeding record saved.")
        return redirect(url_for("breeding_list"))
    return render_template("breeding_form.html", user=current_user(), animals=animals,
                           today=TODAY().isoformat())


@app.route("/breeding/<int:record_id>/delete", methods=["POST"])
@require_perm("breeding_edit")
def breeding_delete(record_id):
    db = get_db()
    db.execute("DELETE FROM breeding_records WHERE id=?", (record_id,))
    db.commit()
    audit("delete", "breeding_record", record_id, "Deleted breeding record")
    flash("Breeding record deleted.")
    return redirect(url_for("breeding_list"))


# ---------------------------------------------------------------- buyers & sales
@app.route("/buyers")
@require_perm("sales_view")
def buyers_list():
    db = get_db()
    user = current_user()
    q, sort, direction, page = page_args("name")
    sql = ("SELECT b.*, COALESCE(SUM(s.total_amount),0) total_bought, "
           "COALESCE(SUM(s.total_amount),0) - COALESCE(SUM(p.paid),0) due "
           "FROM buyers b LEFT JOIN sales s ON s.buyer_id=b.id "
           "LEFT JOIN (SELECT sale_id, SUM(amount) paid FROM payments GROUP BY sale_id) p ON p.sale_id=s.id "
           "WHERE 1=1")
    params = []
    if user["role"] == "buyer":
        sql += " AND b.user_id=?"
        params.append(user["id"])
    if q:
        sql += " AND (lower(b.name) LIKE ? OR lower(b.contact_person) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 2
    sql += " GROUP BY b.id"
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"name": "b.name", "total_bought": "total_bought"}, "b.name")
    return render_template("buyers_list.html", user=user, rows=rows, page=page,
                           pages=pages, total=total, q=q, sort=sort, direction=direction)


@app.route("/buyers/new", methods=["GET", "POST"])
@require_perm("sales_edit")
def buyer_new():
    if request.method == "POST":
        name = clean(request.form.get("name"), 100)
        if not name:
            flash("Buyer name is required.")
            return redirect(url_for("buyer_new"))
        db = get_db()
        cur = db.execute(
            "INSERT INTO buyers (name, contact_person, phone, email, address) VALUES (?,?,?,?,?)",
            (name, clean(request.form.get("contact_person"), 80),
             clean(request.form.get("phone"), 20), clean(request.form.get("email"), 100),
             clean(request.form.get("address"), 200)))
        db.commit()
        audit("create", "buyer", cur.lastrowid, "Added buyer %s" % name)
        flash("Buyer added.")
        return redirect(url_for("buyers_list"))
    return render_template("buyer_form.html", user=current_user(), buyer=None)


@app.route("/sales")
@require_perm("sales_view")
def sales_list():
    db = get_db()
    user = current_user()
    q, sort, direction, page = page_args("sale_date")
    status = request.args.get("status", "")
    sql = ("SELECT s.*, b.name buyer_name, COALESCE(SUM(p.amount),0) paid "
           "FROM sales s JOIN buyers b ON b.id=s.buyer_id "
           "LEFT JOIN payments p ON p.sale_id=s.id WHERE 1=1")
    params = []
    if user["role"] == "buyer":
        sql += " AND b.user_id=?"
        params.append(user["id"])
    if q:
        sql += " AND lower(b.name) LIKE ?"
        params.append("%" + q.lower() + "%")
    if status:
        sql += " AND s.payment_status=?"
        params.append(status)
    sql += " GROUP BY s.id"
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"sale_date": "s.sale_date", "total_amount": "s.total_amount",
         "buyer_name": "b.name"}, "s.sale_date")
    totals = db.execute(
        "SELECT COALESCE(SUM(total_amount),0) sold FROM sales").fetchone()
    dues = db.execute(
        "SELECT COALESCE(SUM(s.total_amount),0) - COALESCE(SUM(p.paid),0) t "
        "FROM sales s LEFT JOIN (SELECT sale_id, SUM(amount) paid FROM payments GROUP BY sale_id) p "
        "ON p.sale_id=s.id").fetchone()["t"]
    return render_template("sales_list.html", user=user, rows=rows, page=page,
                           pages=pages, total=total, q=q, sort=sort,
                           direction=direction, status=status,
                           total_sold=totals["sold"], total_dues=dues)


@app.route("/sales/new", methods=["GET", "POST"])
@require_perm("sales_edit")
def sale_new():
    db = get_db()
    buyers = db.execute("SELECT * FROM buyers ORDER BY name").fetchall()
    if request.method == "POST":
        buyer_id = parse_int(request.form.get("buyer_id"))
        sale_date = valid_date(request.form.get("sale_date") or "")
        litres = parse_float(request.form.get("litres"))
        price = parse_float(request.form.get("price_per_litre"))
        if not buyer_id or not sale_date or litres is None or not (0 < litres <= 10000) \
                or price is None or price <= 0:
            flash("Buyer, valid date, litres (0–10,000) and a price above 0 are required.")
            return redirect(url_for("sale_new"))
        cur = db.execute(
            "INSERT INTO sales (buyer_id, sale_date, litres, price_per_litre, notes, created_by)"
            " VALUES (?,?,?,?,?,?)",
            (buyer_id, sale_date, litres, price,
             clean(request.form.get("notes"), 500), current_user()["id"]))
        db.commit()
        audit("create", "sale", cur.lastrowid,
              "Sale %.1f L @ Rs %.0f = Rs %.0f" % (litres, price, litres * price))
        flash("Sale recorded: Rs %.0f." % (litres * price))
        return redirect(url_for("sales_list"))
    return render_template("sale_form.html", user=current_user(), buyers=buyers,
                           today=TODAY().isoformat(),
                           default_price=setting("milk_price_per_litre", "180"))


@app.route("/sales/<int:sale_id>")
@require_perm("sales_view")
def sale_detail(sale_id):
    db = get_db()
    user = current_user()
    sale = db.execute(
        "SELECT s.*, b.name buyer_name, b.phone buyer_phone FROM sales s "
        "JOIN buyers b ON b.id=s.buyer_id WHERE s.id=?", (sale_id,)).fetchone()
    if not sale:
        abort(404)
    if user["role"] == "buyer":
        buyer = db.execute("SELECT id FROM buyers WHERE user_id=?", (user["id"],)).fetchone()
        if not buyer or buyer["id"] != sale["buyer_id"]:
            abort(403)
    payments = db.execute(
        "SELECT p.*, u.name received_by_name FROM payments p LEFT JOIN users u ON u.id=p.received_by "
        "WHERE p.sale_id=? ORDER BY p.payment_date DESC", (sale_id,)).fetchall()
    paid = sum(p["amount"] for p in payments)
    return render_template("sale_detail.html", user=user, sale=sale,
                           payments=payments, paid=paid, due=sale["total_amount"] - paid)


@app.route("/sales/<int:sale_id>/payment", methods=["POST"])
@require_perm("payments_edit")
def sale_payment(sale_id):
    db = get_db()
    sale = db.execute("SELECT * FROM sales WHERE id=?", (sale_id,)).fetchone()
    if not sale:
        abort(404)
    amount = parse_float(request.form.get("amount"))
    pay_date = valid_date(request.form.get("payment_date") or "")
    paid_so_far = db.execute("SELECT COALESCE(SUM(amount),0) t FROM payments WHERE sale_id=?",
                             (sale_id,)).fetchone()["t"]
    if amount is None or amount <= 0 or not pay_date or amount > sale["total_amount"] - paid_so_far + 0.01:
        flash("Payment must be above 0, dated, and no more than the amount still due.")
        return redirect(url_for("sale_detail", sale_id=sale_id))
    db.execute(
        "INSERT INTO payments (sale_id, amount, payment_date, method, reference, received_by)"
        " VALUES (?,?,?,?,?,?)",
        (sale_id, amount, pay_date, request.form.get("method", "Cash"),
         clean(request.form.get("reference"), 80), current_user()["id"]))
    new_paid = paid_so_far + amount
    status = "Paid" if new_paid >= sale["total_amount"] - 0.01 else "Partial"
    db.execute("UPDATE sales SET payment_status=? WHERE id=?", (status, sale_id))
    db.commit()
    audit("create", "payment", sale_id, "Payment Rs %.0f for sale #%d" % (amount, sale_id))
    flash("Payment of Rs %.0f recorded." % amount)
    return redirect(url_for("sale_detail", sale_id=sale_id))


@app.route("/sales/<int:sale_id>/delete", methods=["POST"])
@require_perm("sales_edit")
def sale_delete(sale_id):
    db = get_db()
    db.execute("DELETE FROM sales WHERE id=?", (sale_id,))
    db.commit()
    audit("delete", "sale", sale_id, "Deleted sale")
    flash("Sale deleted (its payments were removed too).")
    return redirect(url_for("sales_list"))


# ---------------------------------------------------------------- workers
@app.route("/workers")
@require_perm("workers_view")
def workers_list():
    q, sort, direction, page = page_args("name")
    sql = "SELECT * FROM workers WHERE 1=1"
    params = []
    if q:
        sql += " AND (lower(name) LIKE ? OR lower(role_title) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 2
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"name": "name", "salary": "salary", "role_title": "role_title"}, "name")
    return render_template("workers_list.html", user=current_user(), rows=rows,
                           page=page, pages=pages, total=total, q=q, sort=sort,
                           direction=direction)


@app.route("/workers/new", methods=["GET", "POST"])
@require_perm("workers_edit")
def worker_new():
    if request.method == "POST":
        name = clean(request.form.get("name"), 80)
        salary = parse_float(request.form.get("salary"), 0) or 0
        if not name or salary < 0:
            flash("Worker name and a non-negative salary are required.")
            return redirect(url_for("worker_new"))
        db = get_db()
        cur = db.execute(
            "INSERT INTO workers (name, role_title, phone, email, duty, shift, salary, hire_date, status)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (name, clean(request.form.get("role_title"), 60) or "Worker",
             clean(request.form.get("phone"), 20), clean(request.form.get("email"), 100),
             clean(request.form.get("duty"), 300), request.form.get("shift", "Morning"),
             salary, valid_date(request.form.get("hire_date") or ""),
             request.form.get("status", "Active")))
        db.commit()
        audit("create", "worker", cur.lastrowid, "Added worker %s" % name)
        flash("Worker added.")
        return redirect(url_for("workers_list"))
    return render_template("worker_form.html", user=current_user(), worker=None)


@app.route("/workers/<int:worker_id>/edit", methods=["GET", "POST"])
@require_perm("workers_edit")
def worker_edit(worker_id):
    db = get_db()
    worker = db.execute("SELECT * FROM workers WHERE id=?", (worker_id,)).fetchone()
    if not worker:
        abort(404)
    if request.method == "POST":
        name = clean(request.form.get("name"), 80)
        salary = parse_float(request.form.get("salary"), 0) or 0
        if not name or salary < 0:
            flash("Please check the values.")
            return redirect(url_for("worker_edit", worker_id=worker_id))
        db.execute(
            "UPDATE workers SET name=?, role_title=?, phone=?, email=?, duty=?, shift=?, salary=?, hire_date=?, status=? WHERE id=?",
            (name, clean(request.form.get("role_title"), 60),
             clean(request.form.get("phone"), 20), clean(request.form.get("email"), 100),
             clean(request.form.get("duty"), 300), request.form.get("shift", "Morning"),
             salary, valid_date(request.form.get("hire_date") or ""),
             request.form.get("status", "Active"), worker_id))
        db.commit()
        audit("update", "worker", worker_id, "Updated worker %s" % name)
        flash("Worker updated.")
        return redirect(url_for("workers_list"))
    return render_template("worker_form.html", user=current_user(), worker=worker)


@app.route("/workers/<int:worker_id>/delete", methods=["POST"])
@require_perm("workers_edit")
def worker_delete(worker_id):
    db = get_db()
    db.execute("DELETE FROM workers WHERE id=?", (worker_id,))
    db.commit()
    audit("delete", "worker", worker_id, "Deleted worker")
    flash("Worker removed.")
    return redirect(url_for("workers_list"))


# ---------------------------------------------------------------- search
@app.route("/search")
@login_required
def global_search():
    q = request.args.get("q", "").strip()
    user = current_user()
    results = {"cattle": [], "buyers": [], "workers": [], "health": []}
    if q:
        db = get_db()
        like = "%" + q.lower() + "%"
        if can("cattle_view"):
            results["cattle"] = db.execute(
                "SELECT * FROM cattle WHERE lower(tag_id) LIKE ? OR lower(name) LIKE ? OR lower(breed) LIKE ? LIMIT 10",
                (like, like, like)).fetchall()
        if can("health_view"):
            results["health"] = db.execute(
                "SELECT h.*, c.tag_id FROM health_records h JOIN cattle c ON c.id=h.cattle_id "
                "WHERE lower(h.title) LIKE ? LIMIT 10", (like,)).fetchall()
        if can("sales_view"):
            results["buyers"] = db.execute(
                "SELECT * FROM buyers WHERE lower(name) LIKE ? OR lower(contact_person) LIKE ? LIMIT 10",
                (like, like)).fetchall()
        if can("workers_view"):
            results["workers"] = db.execute(
                "SELECT * FROM workers WHERE lower(name) LIKE ? OR lower(role_title) LIKE ? LIMIT 10",
                (like, like)).fetchall()
    return render_template("search.html", user=user, q=q, results=results)


# ---------------------------------------------------------------- notifications
@app.route("/notifications")
@login_required
def notifications():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
        (current_user()["id"],)).fetchall()
    return render_template("notifications.html", user=current_user(), rows=rows)


@app.route("/notifications/read/<int:notif_id>", methods=["POST"])
@login_required
def notification_read(notif_id):
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",
               (notif_id, current_user()["id"]))
    db.commit()
    return redirect(url_for("notifications"))


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def notifications_read_all():
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (current_user()["id"],))
    db.commit()
    flash("All notifications marked as read.")
    return redirect(url_for("notifications"))


# ---------------------------------------------------------------- profile & settings & users
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    user = current_user()
    if request.method == "POST":
        name = clean(request.form.get("name"), 80)
        phone = clean(request.form.get("phone"), 20)
        if not name:
            flash("Name is required.")
            return redirect(url_for("profile"))
        photo = user["photo"]
        new_photo = save_upload(request.files.get("photo"))
        if new_photo:
            photo = new_photo
        db.execute("UPDATE users SET name=?, phone=?, photo=? WHERE id=?",
                   (name, phone, photo, user["id"]))
        db.commit()
        audit("update", "user", user["id"], "Updated own profile")
        flash("Profile updated.")
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)


@app.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    db = get_db()
    user = current_user()
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    if not check_password_hash(user["password_hash"], current):
        flash("Current password is wrong.")
        return redirect(url_for("profile"))
    if len(new) < 6:
        flash("New password must be at least 6 characters.")
        return redirect(url_for("profile"))
    db.execute("UPDATE users SET password_hash=? WHERE id=?",
               (generate_password_hash(new), user["id"]))
    db.commit()
    audit("update", "user", user["id"], "Changed own password")
    flash("Password changed.")
    return redirect(url_for("profile"))


@app.route("/settings", methods=["GET", "POST"])
@require_perm("settings_manage")
def settings_page():
    db = get_db()
    if request.method == "POST":
        price = parse_float(request.form.get("milk_price_per_litre"))
        if price is None or price <= 0:
            flash("Milk price must be above 0.")
            return redirect(url_for("settings_page"))
        for key, value in [
                ("farm_name", clean(request.form.get("farm_name"), 100) or "Dairy Farm"),
                ("farm_location", clean(request.form.get("farm_location"), 150)),
                ("milk_price_per_litre", str(price)),
                ("currency", clean(request.form.get("currency"), 10) or "PKR")]:
            db.execute("INSERT INTO settings (key, value) VALUES (?,?) "
                       "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        db.commit()
        audit("update", "settings", None, "Updated farm settings")
        flash("Settings saved.")
        return redirect(url_for("settings_page"))
    rows = {r["key"]: r["value"] for r in db.execute("SELECT * FROM settings").fetchall()}
    return render_template("settings.html", user=current_user(), settings=rows)


@app.route("/users")
@require_perm("users_manage")
def users_list():
    db = get_db()
    rows = db.execute("SELECT * FROM users ORDER BY role, name").fetchall()
    return render_template("users_list.html", user=current_user(), rows=rows)


@app.route("/users/new", methods=["GET", "POST"])
@require_perm("users_manage")
def user_new():
    if request.method == "POST":
        name = clean(request.form.get("name"), 80)
        email = clean(request.form.get("email"), 100).lower()
        role = request.form.get("role", "worker")
        password = request.form.get("password", "")
        if not name or not email or "@" not in email or role not in ROLES or len(password) < 6:
            flash("Name, a valid email, a role and a password of 6+ characters are required.")
            return redirect(url_for("user_new"))
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, role, phone) VALUES (?,?,?,?,?)",
                (name, email, generate_password_hash(password), role, clean(request.form.get("phone"), 20)))
            db.commit()
        except sqlite3.IntegrityError:
            flash("That email is already registered.")
            return redirect(url_for("user_new"))
        audit("create", "user", cur.lastrowid, "Created user %s (%s)" % (name, role))
        flash("User created.")
        return redirect(url_for("users_list"))
    return render_template("user_form.html", user=current_user(), roles=ROLES)


@app.route("/users/<int:user_id>/delete", methods=["POST"])
@require_perm("users_manage")
def user_delete(user_id):
    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not target:
        abort(404)
    if target["id"] == current_user()["id"]:
        flash("You cannot delete your own account.")
        return redirect(url_for("users_list"))
    if target["role"] == "super_admin":
        flash("The Super Admin account cannot be deleted.")
        return redirect(url_for("users_list"))
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.commit()
    audit("delete", "user", user_id, "Deleted user %s" % target["email"])
    flash("User deleted.")
    return redirect(url_for("users_list"))


@app.route("/audit")
@require_perm("audit_view")
def audit_view():
    q, sort, direction, page = page_args("created_at")
    sql = "SELECT * FROM audit_log WHERE 1=1"
    params = []
    if q:
        sql += " AND (lower(action) LIKE ? OR lower(entity) LIKE ? OR lower(user_email) LIKE ? OR lower(details) LIKE ?)"
        params += ["%" + q.lower() + "%"] * 4
    rows, page, pages, total = paginate(
        sql, params, page, sort, direction,
        {"created_at": "created_at", "action": "action", "user_email": "user_email"},
        "created_at")
    return render_template("audit.html", user=current_user(), rows=rows, page=page,
                           pages=pages, total=total, q=q, sort=sort, direction=direction)


# ---------------------------------------------------------------- reports
@app.route("/reports")
@require_perm("reports_view")
def reports():
    db = get_db()
    today = TODAY().isoformat()
    month = TODAY().replace(day=1).isoformat()
    summary = {
        "milk_today": db.execute("SELECT COALESCE(SUM(total_litres),0) t FROM milk_records WHERE record_date=?", (today,)).fetchone()["t"],
        "milk_month": db.execute("SELECT COALESCE(SUM(total_litres),0) t FROM milk_records WHERE record_date>=?", (month,)).fetchone()["t"],
        "sales_month": db.execute("SELECT COALESCE(SUM(total_amount),0) t FROM sales WHERE sale_date>=?", (month,)).fetchone()["t"],
        "dues": db.execute("SELECT COALESCE(SUM(s.total_amount),0) - COALESCE(SUM(p.paid),0) t FROM sales s LEFT JOIN (SELECT sale_id, SUM(amount) paid FROM payments GROUP BY sale_id) p ON p.sale_id=s.id").fetchone()["t"],
        "herd": db.execute("SELECT COUNT(*) n FROM cattle WHERE status NOT IN ('sold','deceased')").fetchone()["n"],
        "health_cost_month": db.execute("SELECT COALESCE(SUM(cost),0) t FROM health_records WHERE record_date>=?", (month,)).fetchone()["t"],
    }
    return render_template("reports.html", user=current_user(), summary=summary)


def report_rows(kind):
    db = get_db()
    if kind == "milk":
        rows = db.execute(
            "SELECT m.record_date, c.tag_id, c.name, m.morning_litres, m.evening_litres, m.total_litres "
            "FROM milk_records m JOIN cattle c ON c.id=m.cattle_id ORDER BY m.record_date DESC LIMIT 200").fetchall()
        return ("Milk Production Report", ["Date", "Tag", "Animal", "Morning L", "Evening L", "Total L"],
                [[r["record_date"], r["tag_id"], r["name"], r["morning_litres"], r["evening_litres"], r["total_litres"]] for r in rows])
    if kind == "sales":
        rows = db.execute(
            "SELECT s.sale_date, b.name, s.litres, s.price_per_litre, s.total_amount, s.payment_status "
            "FROM sales s JOIN buyers b ON b.id=s.buyer_id ORDER BY s.sale_date DESC LIMIT 200").fetchall()
        return ("Milk Sales Report", ["Date", "Buyer", "Litres", "Price/L", "Total Rs", "Status"],
                [[r["sale_date"], r["name"], r["litres"], r["price_per_litre"], round(r["total_amount"], 2), r["payment_status"]] for r in rows])
    if kind == "cattle":
        rows = db.execute("SELECT tag_id, name, breed, gender, age_years, status, health_status FROM cattle ORDER BY tag_id").fetchall()
        return ("Herd Register", ["Tag", "Name", "Breed", "Gender", "Age", "Status", "Health"],
                [[r["tag_id"], r["name"], r["breed"], r["gender"], r["age_years"], r["status"], r["health_status"]] for r in rows])
    if kind == "health":
        rows = db.execute(
            "SELECT h.record_date, c.tag_id, h.record_type, h.title, h.vet_name, h.cost "
            "FROM health_records h JOIN cattle c ON c.id=h.cattle_id ORDER BY h.record_date DESC LIMIT 200").fetchall()
        return ("Health & Vaccination Report", ["Date", "Tag", "Type", "Title", "Vet", "Cost Rs"],
                [[r["record_date"], r["tag_id"], r["record_type"], r["title"], r["vet_name"], r["cost"]] for r in rows])
    if kind == "dues":
        rows = db.execute(
            "SELECT b.name, s.sale_date, s.total_amount, COALESCE(SUM(p.amount),0) paid, "
            "s.total_amount - COALESCE(SUM(p.amount),0) due FROM sales s JOIN buyers b ON b.id=s.buyer_id "
            "LEFT JOIN payments p ON p.sale_id=s.id GROUP BY s.id HAVING due > 0 ORDER BY s.sale_date").fetchall()
        return ("Outstanding Dues Report", ["Buyer", "Sale Date", "Total Rs", "Paid Rs", "Due Rs"],
                [[r["name"], r["sale_date"], round(r["total_amount"], 2), round(r["paid"], 2), round(r["due"], 2)] for r in rows])
    abort(404)


@app.route("/reports/<kind>.pdf")
@require_perm("reports_view")
def report_pdf(kind):
    title, headers, rows = report_rows(kind)
    pdf = build_pdf(title, "%s — generated %s" % (setting("farm_name", "Dairy Farm"), TODAY().isoformat()),
                    headers, rows)
    audit("export", "report", None, "Downloaded PDF: %s" % title)
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=%s-report.pdf" % kind})


@app.route("/reports/<kind>.csv")
@require_perm("reports_view")
def report_csv(kind):
    import csv
    import io
    title, headers, rows = report_rows(kind)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([title])
    w.writerow(headers)
    w.writerows(rows)
    audit("export", "report", None, "Downloaded CSV: %s" % title)
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=%s-report.csv" % kind})


# ---------------------------------------------------------------- errors & main
@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", user=current_user(),
                           code=403, message="You do not have permission to open this page."), 403


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", user=current_user(),
                           code=404, message="That page or record does not exist."), 404


@app.errorhandler(413)
def too_large(_e):
    flash("File too large — uploads are limited to 2 MB.")
    return redirect(request.referrer or url_for("dashboard"))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5005)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
