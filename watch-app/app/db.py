"""SQLite storage for the prototype.

One file database, no migrations. On Render's free plan the disk is wiped on
every restart, which is fine for a demo; production would use Postgres.
"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    password_hash TEXT,             -- empty for people who only use Apple / Google / Facebook
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS identities (
    provider TEXT NOT NULL,         -- apple | google | facebook
    subject TEXT NOT NULL,          -- that provider's permanent id for the person
    user_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (provider, subject)
);
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    brand TEXT NOT NULL,
    model TEXT NOT NULL,
    reference TEXT,                 -- the maker's model number
    serial TEXT NOT NULL,
    year INTEGER,
    value_gbp INTEGER,              -- owner's own estimate, whole pounds
    challenge_time TEXT NOT NULL,   -- time the owner must set on the dial for the proof photo
    registration TEXT NOT NULL DEFAULT 'draft',   -- draft | registered
    status TEXT NOT NULL DEFAULT 'normal',        -- normal | lost | stolen
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS watches_serial ON watches(serial);
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    kind TEXT NOT NULL,             -- timecheck | photo | document
    filename TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    service_date TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quotes (
    id TEXT PRIMARY KEY,            -- the insurance provider's quote reference
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    provider TEXT NOT NULL,
    annual_pence INTEGER NOT NULL,
    excess_gbp INTEGER NOT NULL,
    payload TEXT NOT NULL,          -- full quote as JSON, shown back to the customer
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    quote_id TEXT REFERENCES quotes(id),          -- null when no insurance was chosen
    registration_pence INTEGER NOT NULL,
    insurance_pence INTEGER NOT NULL DEFAULT 0,
    stripe_session_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',       -- pending | paid
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS policies (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    order_id INTEGER NOT NULL REFERENCES orders(id),
    provider TEXT NOT NULL,
    policy_number TEXT NOT NULL,
    annual_pence INTEGER NOT NULL,
    excess_gbp INTEGER NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    payload TEXT NOT NULL
);
"""


def db_path() -> Path:
    return DATA_DIR / "gwd.sqlite3"


@contextmanager
def connect():
    """Open a connection, commit on success, always close."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    with connect() as con:
        con.executescript(SCHEMA)
        # A database made by the first prototype has no password column; add it.
        if "password_hash" not in [c["name"] for c in con.execute("PRAGMA table_info(users)")]:
            con.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
        seed(con)


def seed(con) -> None:
    """Two demo watches so the serial check has something to find on a fresh deploy."""
    if con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    con.execute("INSERT INTO users (id, email, username) VALUES (1, 'demo@example.com', 'demo-owner')")
    con.executemany(
        "INSERT INTO watches (user_id, brand, model, reference, serial, year, value_gbp,"
        " challenge_time, registration, status) VALUES (1, ?, ?, ?, ?, ?, ?, '10:10', 'registered', ?)",
        [
            ("Rolex", "Submariner Date", "126610LN", "DEMO-STOLEN-1", 2022, 9500, "stolen"),
            ("Omega", "Speedmaster Professional", "310.30.42.50.01.001", "DEMO-CLEAR-1", 2021, 5200, "normal"),
        ],
    )
