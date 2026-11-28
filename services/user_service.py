"""Per-user state: favourites, recently viewed, notifications and preferences.

Persisted in SQLite so it survives restarts. A multi-user deployment would
key these tables by the authenticated user.
"""
from __future__ import annotations

import pandas as pd

from config import CURRENT_USER_ID
from database import db
from services import catalogue_service as cat
from services import repository as repo

DEFAULT_SETTINGS = {
    "landing_view": "home",
    "notify_quality": "1",
    "notify_lineage": "1",
    "notify_governance": "1",
    "notify_audit": "1",
    "lineage_default_direction": "both",
    "lineage_default_depth": "1",
}


def current_user() -> dict:
    return repo.owners_by_id()[CURRENT_USER_ID]


# ---------------------------------------------------------------- favourites
def favorite_ids() -> list[str]:
    return [r["asset_id"] for r in db.read_rows("SELECT asset_id FROM user_favorites ORDER BY added_at DESC")]


def is_favorite(asset_id: str) -> bool:
    return db.read_value("SELECT 1 FROM user_favorites WHERE asset_id = ?", (asset_id,)) is not None


def toggle_favorite(asset_id: str) -> bool:
    """Returns True when the asset is a favourite after the call."""
    if not cat.get_asset(asset_id):
        return False
    if is_favorite(asset_id):
        db.execute("DELETE FROM user_favorites WHERE asset_id = ?", (asset_id,))
        return False
    db.execute("INSERT INTO user_favorites (asset_id, added_at) VALUES (?, ?)", (asset_id, db.as_of().strftime(db.TS_FORMAT)))
    return True


def favorites() -> list[dict]:
    rows = db.read_rows("SELECT asset_id, added_at FROM user_favorites ORDER BY added_at DESC")
    out = []
    for r in rows:
        a = cat.get_asset(r["asset_id"])
        if a:
            out.append({**a, "added_at": pd.Timestamp(r["added_at"])})
    return out


# ---------------------------------------------------------------- recently viewed
def record_view(asset_id: str) -> None:
    if not cat.get_asset(asset_id):
        return
    db.execute("INSERT INTO user_recent (asset_id, accessed_at) VALUES (?, ?) "
               "ON CONFLICT(asset_id) DO UPDATE SET accessed_at = excluded.accessed_at", (asset_id, db.as_of().strftime(db.TS_FORMAT)))


def recent(limit: int = 20) -> list[dict]:
    rows = db.read_rows("SELECT asset_id, accessed_at, rowid FROM user_recent ORDER BY accessed_at DESC, rowid DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        a = cat.get_asset(r["asset_id"])
        if a:
            out.append({**a, "accessed_at": pd.Timestamp(r["accessed_at"])})
    return out


def clear_recent() -> None:
    db.execute("DELETE FROM user_recent")


# ---------------------------------------------------------------- notifications
def notifications(limit: int = 12) -> list[dict]:
    rows = db.read_rows("SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,))
    for r in rows:
        r["created_at"] = pd.Timestamp(r["created_at"])
        r["when"] = cat.rel_time(r["created_at"])
    return rows


def unread_count() -> int:
    return int(db.read_value("SELECT COUNT(*) FROM notifications WHERE is_read = 0", default=0))


def mark_read(notification_id: int) -> str | None:
    target = db.read_value("SELECT target FROM notifications WHERE notification_id = ?", (notification_id,))
    db.execute("UPDATE notifications SET is_read = 1 WHERE notification_id = ?", (notification_id,))
    return target


def mark_all_read() -> None:
    db.execute("UPDATE notifications SET is_read = 1")


# ---------------------------------------------------------------- preferences
def settings() -> dict[str, str]:
    stored = {r["key"]: r["value"] for r in db.read_rows("SELECT key, value FROM user_settings")}
    return {**DEFAULT_SETTINGS, **stored}


def setting(key: str) -> str:
    return settings().get(key, "")


def set_setting(key: str, value: str) -> None:
    db.execute("INSERT INTO user_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))
