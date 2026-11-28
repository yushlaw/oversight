"""Cached, read-only access to the raw repository tables.

Every service builds on these frames. They are cached per data version as
shared resources, so callers must treat them as immutable (derive, never
mutate in place).
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from database import db

_TABLES = [
    "owners", "domains", "assets", "asset_tags", "columns", "column_profiles", "lineage_edges", "column_lineage", "job_column_refs",
    "dq_rules", "dq_exceptions", "dq_issues", "dq_scores", "dq_history", "glossary_terms", "glossary_links",
    "audit_engagements", "engagement_assets", "audit_evidence", "usage_daily", "usage_consumers",
    "usage_applications", "asset_history",
]
_DATETIME_COLUMNS = {
    "assets": ["created_at", "updated_at", "last_refresh_at", "certified_on", "certification_expires"],
    "dq_rules": ["last_executed"],
    "dq_exceptions": ["detected_at"],
    "dq_issues": ["opened_at", "resolved_at"],
    "dq_history": ["period"],
    "glossary_terms": ["approved_on"],
    "audit_engagements": ["start_date", "end_date"],
    "audit_evidence": ["evidence_date"],
    "usage_daily": ["usage_date"],
    "asset_history": ["changed_at"],
}


@st.cache_resource(show_spinner=False)
def _load(version: str) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for name in _TABLES:
        frame = db.read_df(f"SELECT * FROM {name}")
        for col in _DATETIME_COLUMNS.get(name, []):
            frame[col] = pd.to_datetime(frame[col], errors="coerce")
        out[name] = frame
    return out


def tables() -> dict[str, pd.DataFrame]:
    return _load(db.data_version())


def table(name: str) -> pd.DataFrame:
    return tables()[name]


def now() -> pd.Timestamp:
    return pd.Timestamp(db.as_of())


def owners_by_id() -> dict[str, dict]:
    return _owners(db.data_version())


@st.cache_resource(show_spinner=False)
def _owners(version: str) -> dict[str, dict]:
    return {r["owner_id"]: r for r in table("owners").to_dict("records")}


def owner_name(owner_id) -> str | None:
    if owner_id is None or pd.isna(owner_id):
        return None
    rec = owners_by_id().get(owner_id)
    return rec["name"] if rec else None


def clean(value):
    """Normalise pandas/NumPy scalars and missing values for templating and JSON."""
    if value is None:
        return None
    if isinstance(value, (list, tuple, dict, set)):
        return value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item") and not isinstance(value, (pd.Timestamp,)):
        try:
            return value.item()
        except (ValueError, AttributeError):
            return value
    return value


def record(row: pd.Series | dict) -> dict:
    items = row.items() if isinstance(row, dict) else row.to_dict().items()
    return {k: clean(v) for k, v in items}
