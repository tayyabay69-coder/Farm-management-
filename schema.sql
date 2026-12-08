-- Dairy Farm Management System — database schema
-- Flask + SQLite. Run once: python3 seed.py  (rebuilds dairyfarm.db)
-- All foreign keys enforced (PRAGMA foreign_keys = ON in app.py).

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'worker'
        CHECK (role IN ('super_admin','admin','farm_manager','veterinarian','worker','buyer')),
    phone TEXT,
    photo TEXT,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    last_login TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cattle (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    breed TEXT NOT NULL,
    gender TEXT NOT NULL CHECK (gender IN ('Female','Male')),
    birth_date TEXT,
    age_years REAL NOT NULL DEFAULT 0 CHECK (age_years >= 0 AND age_years <= 30),
    status TEXT NOT NULL DEFAULT 'milking'
        CHECK (status IN ('milking','dry','calf','sick','sold','deceased')),
    health_status TEXT NOT NULL DEFAULT 'Healthy'
        CHECK (health_status IN ('Healthy','Under Treatment','Recovering','Critical')),
    photo TEXT,
    notes TEXT,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS milk_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    record_date TEXT NOT NULL,
    morning_litres REAL NOT NULL DEFAULT 0 CHECK (morning_litres >= 0 AND morning_litres <= 100),
    evening_litres REAL NOT NULL DEFAULT 0 CHECK (evening_litres >= 0 AND evening_litres <= 100),
    total_litres REAL GENERATED ALWAYS AS (morning_litres + evening_litres) STORED,
    recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (cattle_id, record_date)
);

CREATE TABLE IF NOT EXISTS feed_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'Concentrate',
    unit TEXT NOT NULL DEFAULT 'kg',
    stock_kg REAL NOT NULL DEFAULT 0 CHECK (stock_kg >= 0),
    reorder_level_kg REAL NOT NULL DEFAULT 50,
    cost_per_unit REAL NOT NULL DEFAULT 0 CHECK (cost_per_unit >= 0),
    supplier TEXT
);

CREATE TABLE IF NOT EXISTS feeding_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cattle_id INTEGER REFERENCES cattle(id) ON DELETE CASCADE,
    feed_type_id INTEGER NOT NULL REFERENCES feed_types(id) ON DELETE CASCADE,
    quantity_kg REAL NOT NULL CHECK (quantity_kg > 0 AND quantity_kg <= 100),
    feeding_time TEXT NOT NULL DEFAULT 'Morning',
    frequency TEXT NOT NULL DEFAULT 'Daily',
    start_date TEXT NOT NULL,
    end_date TEXT,
    notes TEXT,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS health_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    record_type TEXT NOT NULL
        CHECK (record_type IN ('Checkup','Vaccination','Treatment','Deworming','Other')),
    title TEXT NOT NULL,
    details TEXT,
    vet_name TEXT,
    record_date TEXT NOT NULL,
    next_due_date TEXT,
    cost REAL NOT NULL DEFAULT 0 CHECK (cost >= 0),
    recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS breeding_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL
        CHECK (event_type IN ('Insemination','Pregnancy Check','Calving','Heat Observed')),
    event_date TEXT NOT NULL,
    sire_info TEXT,
    expected_calving_date TEXT,
    calf_tag_id TEXT,
    calf_gender TEXT CHECK (calf_gender IN ('Female','Male')),
    outcome TEXT,
    notes TEXT,
    recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS buyers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact_person TEXT,
    phone TEXT,
    email TEXT,
    address TEXT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    buyer_id INTEGER NOT NULL REFERENCES buyers(id) ON DELETE CASCADE,
    sale_date TEXT NOT NULL,
    litres REAL NOT NULL CHECK (litres > 0 AND litres <= 10000),
    price_per_litre REAL NOT NULL CHECK (price_per_litre > 0),
    total_amount REAL GENERATED ALWAYS AS (litres * price_per_litre) STORED,
    payment_status TEXT NOT NULL DEFAULT 'Unpaid'
        CHECK (payment_status IN ('Paid','Partial','Unpaid')),
    notes TEXT,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    amount REAL NOT NULL CHECK (amount > 0),
    payment_date TEXT NOT NULL,
    method TEXT NOT NULL DEFAULT 'Cash'
        CHECK (method IN ('Cash','Bank Transfer','JazzCash','EasyPaisa','Cheque')),
    reference TEXT,
    received_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS workers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    role_title TEXT NOT NULL,
    phone TEXT,
    email TEXT,
    duty TEXT,
    shift TEXT NOT NULL DEFAULT 'Morning',
    salary REAL NOT NULL DEFAULT 0 CHECK (salary >= 0),
    hire_date TEXT,
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active','On Leave','Left')),
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    link TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    user_email TEXT,
    action TEXT NOT NULL,
    entity TEXT,
    entity_id INTEGER,
    details TEXT,
    ip_address TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_milk_date ON milk_records(record_date);
CREATE INDEX IF NOT EXISTS idx_milk_cattle ON milk_records(cattle_id);
CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_health_next ON health_records(next_due_date);
