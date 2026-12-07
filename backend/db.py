# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DATA = Path(os.environ.get("WATCHHAIR_DATA") or "/data")

SCHEMA = """
CREATE TABLE IF NOT EXISTS movement_in(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  move_no TEXT NOT NULL,
  caliber TEXT NOT NULL,
  qty REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS hairspring_pick(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hair_no TEXT NOT NULL,
  move_no TEXT NOT NULL,
  spring_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS balance_fit(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bal_no TEXT NOT NULL,
  hair_no TEXT NOT NULL,
  amp_deg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS isochron_test(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  iso_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  delta_s REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS position_test(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pos_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  pos_delta REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS temp_comp(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  temp_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  comp_ppm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS rate_run(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rate_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  spd_s REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS final_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  rate_no TEXT NOT NULL,
  seal_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  trace_no TEXT DEFAULT '',
  valid_from TEXT DEFAULT '',
  valid_to TEXT DEFAULT '',
  seal_state TEXT DEFAULT '草稿',
  intent_no TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS issue_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  intent_no TEXT NOT NULL,
  cert_no TEXT NOT NULL,
  rate_no TEXT NOT NULL,
  seal_code TEXT DEFAULT '',
  trace_no TEXT DEFAULT '',
  valid_from TEXT DEFAULT '',
  valid_to TEXT DEFAULT '',
  cert_id INTEGER,
  outcome TEXT NOT NULL,
  case_tag TEXT DEFAULT '',
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cert_archive(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_id INTEGER NOT NULL,
  cert_no TEXT NOT NULL,
  rate_no TEXT NOT NULL,
  trace_no TEXT DEFAULT '',
  valid_from TEXT DEFAULT '',
  valid_to TEXT DEFAULT '',
  seal_state TEXT DEFAULT '残签',
  missing TEXT DEFAULT '',
  readonly INTEGER DEFAULT 1,
  actor TEXT,
  archived_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
"""

# indexes reference post-scaffold columns; create AFTER _migrate so legacy DBs upgrade.
INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_issued_rate
  ON issue_ledger(rate_no) WHERE outcome = '已签发';
CREATE UNIQUE INDEX IF NOT EXISTS ux_cert_formal_rate
  ON final_cert(rate_no) WHERE seal_state = '正式';
CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_intent
  ON issue_ledger(intent_no);
"""

# columns added after the initial scaffold; applied to pre-existing DBs.
_ADDED_COLUMNS = {
    "final_cert": {
        "trace_no": "TEXT DEFAULT ''",
        "valid_from": "TEXT DEFAULT ''",
        "valid_to": "TEXT DEFAULT ''",
        "seal_state": "TEXT DEFAULT '草稿'",
        "intent_no": "TEXT DEFAULT ''",
    },
}


def data_dir() -> Path:
    """Resolve the data dir at call time so tests can repoint WATCHHAIR_DATA."""
    return Path(os.environ.get("WATCHHAIR_DATA") or DEFAULT_DATA)


def db_path() -> Path:
    return data_dir() / "watchhair.sqlite3"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    d = data_dir()
    d.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    # 小库单机：WAL + NORMAL 既保一致性又免每次提交强刷盘。
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    for table, cols in _ADDED_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, decl in cols.items():
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.executescript(INDEXES)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
