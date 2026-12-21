"""SQLite access (standard library only)."""
import sqlite3
from contextlib import contextmanager

from . import config, seed

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    zone TEXT NOT NULL,
    criticality REAL NOT NULL CHECK (criticality BETWEEN 0 AND 1),
    redundancy REAL NOT NULL DEFAULT 0 CHECK (redundancy BETWEEN 0 AND 1),
    description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS dependencies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL REFERENCES assets(id),
    target TEXT NOT NULL REFERENCES assets(id),
    strength REAL NOT NULL CHECK (strength > 0 AND strength <= 1),
    note TEXT DEFAULT '',
    UNIQUE (source, target)
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL REFERENCES assets(id),
    incident_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    description TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    method TEXT NOT NULL,
    created_at TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL REFERENCES assets(id),
    ts TEXT NOT NULL,
    temperature REAL NOT NULL,
    pressure REAL NOT NULL,
    vibration REAL NOT NULL,
    energy REAL NOT NULL,
    anomaly_score REAL NOT NULL,
    is_anomaly INTEGER NOT NULL,
    injected INTEGER NOT NULL DEFAULT 0
);
"""

DROP = """
DROP TABLE IF EXISTS analysis_runs;
DROP TABLE IF EXISTS telemetry;
DROP TABLE IF EXISTS incidents;
DROP TABLE IF EXISTS dependencies;
DROP TABLE IF EXISTS assets;
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(config.db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(reset: bool = False) -> None:
    with get_conn() as conn:
        if reset:
            conn.executescript(DROP)
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0:
            seed.seed_database(conn)
