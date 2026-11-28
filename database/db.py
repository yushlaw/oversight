"""SQLite access layer.

The rest of the application talks to the metadata repository only through
this module, so swapping SQLite for a real metadata store (Collibra, Purview,
DataHub, a warehouse information schema …) means re-implementing `read_df`
and `execute` — nothing in the services or the UI needs to change.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterable, Iterator, Sequence

import pandas as pd

from config import DATA_DIR, DB_PATH

SCHEMA_VERSION = "7"
TS_FORMAT = "%Y-%m-%d %H:%M:%S"

# Sample-data timestamps that move forward with the calendar so the demo
# estate always looks current. (table, column, kind, optional WHERE clause)
_REBASE_COLUMNS: list[tuple[str, str, str, str]] = [
    ("assets", "created_at", "ts", ""),
    ("assets", "updated_at", "ts", ""),
    ("assets", "last_refresh_at", "ts", ""),
    ("assets", "certified_on", "date", ""),
    ("assets", "certification_expires", "date", ""),
    ("dq_rules", "last_executed", "ts", ""),
    ("dq_exceptions", "detected_at", "ts", ""),
    ("dq_issues", "opened_at", "ts", ""),
    ("dq_issues", "resolved_at", "ts", ""),
    ("glossary_terms", "approved_on", "date", ""),
    ("audit_engagements", "start_date", "date", ""),
    ("audit_engagements", "end_date", "date", ""),
    ("audit_evidence", "evidence_date", "date", ""),
    ("usage_daily", "usage_date", "date", ""),
    ("asset_history", "changed_at", "ts", ""),
    ("comments", "created_at", "ts", "WHERE is_sample = 1"),
    ("notifications", "created_at", "ts", ""),
]


def utcnow() -> datetime:
    """Naive UTC 'now' — every timestamp in the repository is naive UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def now_str() -> str:
    return utcnow().strftime(TS_FORMAT)


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def read_df(sql: str, params: Sequence | dict = ()) -> pd.DataFrame:
    conn = connect()
    try:
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()


def read_rows(sql: str, params: Sequence | dict = ()) -> list[dict]:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def read_value(sql: str, params: Sequence | dict = (), default=None):
    conn = connect()
    try:
        row = conn.execute(sql, params).fetchone()
        return row[0] if row is not None else default
    finally:
        conn.close()


def execute(sql: str, params: Sequence | dict = ()) -> None:
    with transaction() as conn:
        conn.execute(sql, params)


def executemany(sql: str, rows: Iterable[Sequence]) -> None:
    with transaction() as conn:
        conn.executemany(sql, rows)


# ---------------------------------------------------------------- lifecycle
# The `meta` table is read on almost every service call (it carries the data
# version that keys every cache), so it is held in memory for a moment rather
# than queried each time. Anything that writes it calls `invalidate_meta()`.
_META_TTL_SECONDS = 2.0
_meta_cache: dict = {"at": 0.0, "values": None}


def invalidate_meta() -> None:
    _meta_cache["values"] = None


def _meta() -> dict[str, str]:
    now = time.monotonic()
    if _meta_cache["values"] is None or now - _meta_cache["at"] > _META_TTL_SECONDS:
        try:
            values = {r["key"]: r["value"] for r in read_rows("SELECT key, value FROM meta")} if DB_PATH.exists() else {}
        except sqlite3.Error:
            values = {}
        _meta_cache.update(at=now, values=values)
    return _meta_cache["values"]


def get_meta(key: str, default: str | None = None) -> str | None:
    return _meta().get(key, default)


def set_meta(key: str, value: str) -> None:
    execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    invalidate_meta()


def data_version() -> str:
    """Changes whenever the sample estate is re-seeded or re-based.

    Services pass this to their cached loaders so caches invalidate themselves.
    """
    return f"{get_meta('seeded_at', '0')}|{get_meta('anchor_date', '0')}"


def is_seeded() -> bool:
    if not DB_PATH.exists():
        return False
    return get_meta("schema_version") == SCHEMA_VERSION


def rebase_time() -> int:
    """Shift sample timestamps forward so 'today' is always the anchor date.

    Returns the number of days shifted. User-created rows (their comments,
    favourites, recently viewed) are left untouched.
    """
    anchor = get_meta("anchor_date")
    if not anchor:
        return 0
    today = utcnow().date()
    days = (today - datetime.strptime(anchor, "%Y-%m-%d").date()).days
    if days <= 0:
        return 0
    with transaction() as conn:
        for table, column, kind, where in _REBASE_COLUMNS:
            fn = "datetime" if kind == "ts" else "date"
            clause = f"{where} AND" if where else "WHERE"
            conn.execute(f"UPDATE {table} SET {column} = {fn}({column}, ?) {clause} {column} IS NOT NULL", (f"+{days} days",))
        # Quality history is monthly: move it by whole months so periods stay month starts.
        anchor_date = datetime.strptime(anchor, "%Y-%m-%d").date()
        months = (today.year - anchor_date.year) * 12 + today.month - anchor_date.month
        if months > 0:
            conn.execute("UPDATE dq_history SET period = date(period, ?)", (f"+{months} months",))
        conn.execute("UPDATE meta SET value = ? WHERE key = 'anchor_date'", (today.isoformat(),))
        conn.execute("UPDATE meta SET value = datetime(value, ?) WHERE key = 'seeded_at'", (f"+{days} days",))
    invalidate_meta()
    return days


def as_of() -> datetime:
    """The repository's reference 'now'.

    Sample timestamps were generated relative to the moment of seeding and are
    moved forward in whole days, so relative times ("2h ago") are measured
    against the seeding time-of-day on the current date rather than the wall
    clock. A live metadata source would simply return `utcnow()` here.
    """
    value = get_meta("seeded_at")
    return datetime.strptime(value, TS_FORMAT) if value else utcnow()


def ensure_database() -> None:
    """Create and seed the repository on first run, then keep it current."""
    if not is_seeded():
        from database.seed import seed

        seed(reset=True)
    else:
        rebase_time()
