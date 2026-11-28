"""Data quality: scores, rules, exceptions and issues."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from config import DQ_DIMENSIONS
from database import db
from services import catalogue_service as cat
from services import repository as repo


@st.cache_resource(show_spinner=False)
def _rules(version: str) -> pd.DataFrame:
    r = repo.table("dq_rules").copy()
    f = cat.asset_frame().set_index("asset_id")
    r["asset_name"] = r["asset_id"].map(f["name"])
    r["object_name"] = r["asset_id"].map(f["object_name"])
    r["domain"] = r["asset_id"].map(f["domain"])
    r["owner_name"] = r["owner_id"].map(repo.owner_name)
    r["status_rank"] = r["status"].map({"Fail": 0, "Warning": 1, "Pass": 2})
    r["search_blob"] = (r["rule_id"] + " " + r["name"] + " " + r["asset_name"] + " " + r["object_name"].fillna("") + " "
                        + r["column_name"].fillna("") + " " + r["dimension"] + " " + r["description"]).str.lower()
    return r.sort_values(["status_rank", "rule_id"]).reset_index(drop=True)


def rules(asset_id: str | None = None, status: str | None = None, dimension: str | None = None, query: str = "") -> pd.DataFrame:
    r = _rules(db.data_version())
    mask = pd.Series(True, index=r.index)
    if asset_id:
        mask &= r["asset_id"] == asset_id
    if status and status != "All":
        mask &= r["status"] == status
    if dimension and dimension != "All":
        mask &= r["dimension"] == dimension
    for token in query.lower().split():
        mask &= r["search_blob"].str.contains(token, regex=False)
    return r[mask]


def rule(rule_id: str) -> dict | None:
    r = _rules(db.data_version())
    hit = r[r["rule_id"] == rule_id]
    return repo.record(hit.iloc[0]) if len(hit) else None


def exceptions(rule_id: str) -> pd.DataFrame:
    e = repo.table("dq_exceptions")
    return e[e["rule_id"] == rule_id].sort_values("detected_at", ascending=False)


@st.cache_resource(show_spinner=False)
def _issues(version: str) -> pd.DataFrame:
    i = repo.table("dq_issues").copy()
    f = cat.asset_frame().set_index("asset_id")
    i["asset_name"] = i["asset_id"].map(f["name"])
    i["object_name"] = i["asset_id"].map(f["object_name"])
    i["assignee_name"] = i["assignee_id"].map(repo.owner_name)
    i["severity_rank"] = i["severity"].map({"Critical": 0, "High": 1, "Medium": 2, "Low": 3})
    return i


def issues(open_only: bool | None = None, asset_id: str | None = None) -> pd.DataFrame:
    i = _issues(db.data_version())
    if asset_id:
        i = i[i["asset_id"] == asset_id]
    if open_only is True:
        return i[i["status"] != "Resolved"].sort_values(["severity_rank", "opened_at"])
    if open_only is False:
        return i[i["status"] == "Resolved"].sort_values("resolved_at", ascending=False)
    return i.sort_values("opened_at", ascending=False)


def issue_for_rule(rule_id: str) -> dict | None:
    i = _issues(db.data_version())
    hit = i[i["rule_id"] == rule_id].sort_values("opened_at", ascending=False)
    return repo.record(hit.iloc[0]) if len(hit) else None


def history(asset_id: str = "*", dimension: str = "Overall") -> pd.DataFrame:
    h = repo.table("dq_history")
    return h[(h["asset_id"] == asset_id) & (h["dimension"] == dimension)].sort_values("period")


def dimension_scores(asset_id: str | None = None) -> list[dict]:
    """Current and previous-period score per dimension (enterprise-wide when no asset is given)."""
    key = asset_id or "*"
    out = []
    for dim in DQ_DIMENSIONS:
        h = history(key, dim)
        if h.empty:
            continue
        current = float(h["score"].iloc[-1])
        previous = float(h["score"].iloc[-2]) if len(h) > 1 else current
        out.append({"dimension": dim, "score": current, "previous": previous, "delta": round(current - previous, 2)})
    return out


def summary() -> dict:
    f = cat.asset_frame()
    datasets = f[f["dq_score"].notna()]
    overall = history("*", "Overall")
    r = _rules(db.data_version())
    open_issues = issues(open_only=True)
    resolved = issues(open_only=False)
    recent_cut = repo.now() - pd.Timedelta(days=14)
    return {
        "score": float(overall["score"].iloc[-1]),
        "previous": float(overall["score"].iloc[-2]),
        "monitored": int(len(datasets)),
        "failing": int((datasets["dq_status"] == "Failing").sum()),
        "warning": int((datasets["dq_status"] == "Warning").sum()),
        "rules": int(len(r)),
        "rules_passed": int((r["status"] == "Pass").sum()),
        "rules_failed": int((r["status"] == "Fail").sum()),
        "rules_warning": int((r["status"] == "Warning").sum()),
        "open_issues": int(len(open_issues)),
        "critical_issues": int((open_issues["severity"].isin(["Critical", "High"])).sum()),
        "resolved_recent": int((resolved["resolved_at"] >= recent_cut).sum()),
        "exceptions": int(r.loc[r["status"] != "Pass", "records_failed"].sum()),
    }


def failing_datasets() -> pd.DataFrame:
    f = cat.asset_frame()
    out = f[f["dq_status"].isin(["Failing", "Warning"])].copy()
    out["status_rank"] = out["dq_status"].map({"Failing": 0, "Warning": 1})
    return out.sort_values(["status_rank", "dq_score"])
