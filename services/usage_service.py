"""Usage analytics: how data assets are consumed."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from config import CONSUMER_TYPES, DATASET_TYPES
from database import db
from services import catalogue_service as cat
from services import repository as repo

RANGES = {"30D": 30, "90D": 90, "6M": 182, "12M": 364}
USAGE_GROUPS = {"Dataset": "Datasets", "Consumer": "Reports & apps", "Source": "Source tables", "Pipeline": "Pipelines"}


@st.cache_resource(show_spinner=False)
def _usage(version: str) -> pd.DataFrame:
    u = repo.table("usage_daily").copy()
    f = cat.asset_frame().set_index("asset_id")
    u["group"] = u["asset_id"].map(f["group"])
    u["asset_type"] = u["asset_id"].map(f["asset_type"])
    end = u["usage_date"].max()
    u["age"] = (end - u["usage_date"]).dt.days
    return u


def usage() -> pd.DataFrame:
    return _usage(db.data_version())


def _bucket(frame: pd.DataFrame, days: int) -> pd.Series:
    """Daily points for a month, weekly beyond that — keeps every chart readable."""
    if days <= 31:
        return frame["usage_date"]
    return frame["usage_date"] - pd.to_timedelta(frame["usage_date"].dt.weekday, unit="D")


def _whole_weeks(frame: pd.DataFrame, days: int) -> pd.DataFrame:
    """Drop weeks that are only partly inside the window — a half week reads as a false dip."""
    if days <= 31:
        return frame
    return frame[frame["n_days"] == 7] if (frame["n_days"] == 7).sum() >= 2 else frame


def asset_series(asset_id: str, days: int = 182) -> pd.DataFrame:
    u = usage()
    d = u[(u["asset_id"] == asset_id) & (u["age"] < days)]
    out = d.assign(bucket=_bucket(d, days)).groupby("bucket").agg(views=("views", "sum"), queries=("queries", "sum"), users=("unique_users", "max"),
                                                              n_days=("usage_date", "nunique")).reset_index()
    return _whole_weeks(out, days).drop(columns=["n_days"])


def asset_totals(asset_id: str, days: int = 182) -> dict:
    u = usage()
    a = u[u["asset_id"] == asset_id]
    cur = a[a["age"] < days]
    prev = a[(a["age"] >= days) & (a["age"] < 2 * days)]
    views, prev_views = int(cur["views"].sum()), int(prev["views"].sum())
    return {
        "views": views, "previous": prev_views,
        "delta_pct": round((views - prev_views) / prev_views * 100, 1) if prev_views else None,
        "queries": int(cur["queries"].sum()),
        "avg_daily_users": int(round(cur["unique_users"].mean())) if len(cur) else 0,
        "peak_day": cur.loc[cur["views"].idxmax(), "usage_date"] if len(cur) and views else None,
        "peak_views": int(cur["views"].max()) if len(cur) else 0,
        "active_days": int((cur["views"] > 0).sum()),
    }


def totals(days: int = 90) -> dict:
    u = usage()
    cur, prev = u[u["age"] < days], u[(u["age"] >= days) & (u["age"] < 2 * days)]

    def pct(a: float, b: float):
        return round((a - b) / b * 100, 1) if b else None

    v, pv = int(cur["views"].sum()), int(prev["views"].sum())
    q, pq = int(cur["queries"].sum()), int(prev["queries"].sum())
    active = int(cur[cur["views"] > 0]["asset_id"].nunique())
    prev_active = int(prev[prev["views"] > 0]["asset_id"].nunique())
    users = int(round(cur.groupby("usage_date")["unique_users"].sum().mean() / 6.5))    # people overlap across assets
    prev_users = int(round(prev.groupby("usage_date")["unique_users"].sum().mean() / 6.5)) if len(prev) else 0
    return {"views": v, "views_delta": pct(v, pv), "queries": q, "queries_delta": pct(q, pq),
            "active_assets": active, "active_delta": active - prev_active, "daily_users": users, "users_delta": pct(users, prev_users)}


def series_by_group(days: int = 90) -> pd.DataFrame:
    u = usage()
    d = u[(u["age"] < days) & u["group"].isin(["Dataset", "Consumer"])]
    d = d.assign(bucket=_bucket(d, days), series=d["group"].map(USAGE_GROUPS))
    out = d.groupby(["bucket", "series"]).agg(views=("views", "sum"), n_days=("usage_date", "nunique")).reset_index()
    return _whole_weeks(out, days).drop(columns=["n_days"])


def top_assets(types: list[str], days: int = 90, n: int = 8, metric: str = "views") -> pd.DataFrame:
    """Ranking by `metric` (views or queries) with the change against the previous period."""
    u = usage()
    cur = u[(u["age"] < days) & u["asset_type"].isin(types)].groupby("asset_id")[metric].sum()
    prev = u[(u["age"] >= days) & (u["age"] < 2 * days) & u["asset_type"].isin(types)].groupby("asset_id")[metric].sum()
    f = cat.asset_frame().set_index("asset_id")
    out = cur.sort_values(ascending=False).head(n).reset_index()
    out["previous"] = out["asset_id"].map(prev).fillna(0)
    out["delta_pct"] = ((out[metric] - out["previous"]) / out["previous"].where(out["previous"] > 0) * 100).round(1)
    for col in ("name", "asset_type", "domain", "object_name", "technical_name", "owner_name"):
        out[col] = out["asset_id"].map(f[col])
    return out


def most_popular_datasets(days: int = 90, n: int = 8) -> pd.DataFrame:
    return top_assets(DATASET_TYPES, days, n)


def redundancy_candidates(days: int = 90) -> pd.DataFrame:
    """Assets worth reviewing for retirement: unused, or lightly used and falling fast."""
    u = usage()
    recent = u[u["age"] < days].groupby("asset_id")["views"].sum()
    f = cat.asset_frame()
    cand = f[f["group"].isin(["Dataset", "Consumer"])].copy()
    cand["recent_views"] = cand["asset_id"].map(recent).fillna(0)
    cand["views_per_day"] = cand["recent_views"] / days
    unused_mask = cand["views_per_day"] < 1
    fading_mask = (cand["views_per_day"] < 50) & (cand["views_trend_pct"] < -20) & ~unused_mask
    cand["kind"] = None
    cand.loc[fading_mask, "kind"] = "Low and falling"
    cand.loc[unused_mask, "kind"] = "Unused"
    out = cand[cand["kind"].notna()].copy()
    out["kind_rank"] = out["kind"].map({"Unused": 0, "Low and falling": 1})
    return out.sort_values(["kind_rank", "views_per_day"])


def most_accessed_reports(days: int = 90, n: int = 8) -> pd.DataFrame:
    return top_assets(CONSUMER_TYPES, days, n)


def declining(n: int = 6) -> pd.DataFrame:
    """Assets whose views fell by more than 15% against the prior six months."""
    f = cat.asset_frame()
    d = f[(f["group"].isin(["Dataset", "Consumer"])) & (f["views_trend_pct"] < -15) & (f["views_prev_6m"] > 200)]
    return d.sort_values("views_trend_pct").head(n)


def unused(days: int = 90) -> pd.DataFrame:
    """Datasets and reports with no meaningful access in the window."""
    u = usage()
    recent = u[u["age"] < days].groupby("asset_id")["views"].sum()
    f = cat.asset_frame()
    cand = f[f["group"].isin(["Dataset", "Consumer"])].copy()
    cand["recent_views"] = cand["asset_id"].map(recent).fillna(0)
    cand["views_per_day"] = cand["recent_views"] / days
    out = cand[(cand["views_per_day"] < 1) | ((cand["downstream_consumers"] == 0) & (cand["group"] == "Dataset") & (cand["views_per_day"] < 45))]
    return out.sort_values("recent_views")


def sparkline(asset_id: str, weeks: int = 26) -> list[int]:
    u = usage()
    d = u[(u["asset_id"] == asset_id) & (u["age"] < weeks * 7)]
    return [int(v) for v in d.assign(w=d["age"] // 7).groupby("w")["views"].sum().sort_index(ascending=False)]


def applications() -> pd.DataFrame:
    return repo.table("usage_applications").sort_values("queries_30d", ascending=False)
