"""Audit intelligence: engagements, data dependencies, evidence and risk indicators."""
from __future__ import annotations

import networkx as nx
import pandas as pd
import streamlit as st

from config import CONSUMER_TYPES, SENSITIVE_LEVELS
from database import db
from services import catalogue_service as cat
from services import lineage_service as lin
from services import quality_service as dq
from services import repository as repo


@st.cache_resource(show_spinner=False)
def _engagements(version: str) -> pd.DataFrame:
    t = repo.tables()
    e = t["audit_engagements"].copy()
    e["lead_name"] = e["lead_id"].map(repo.owner_name)
    e["domain"] = e["domain_id"].map(t["domains"].set_index("domain_id")["name"])
    ea = t["engagement_assets"]
    f = cat.asset_frame().set_index("asset_id")
    ea = ea.assign(group=ea["asset_id"].map(f["group"]), dq_status=ea["asset_id"].map(f["dq_status"]),
                   cert=ea["asset_id"].map(f["certification_status"]))
    datasets = ea[ea["usage_role"] == "Required dataset"]
    e["dataset_count"] = e["engagement_id"].map(datasets.groupby("engagement_id").size()).fillna(0).astype(int)
    e["output_count"] = e["engagement_id"].map(ea[ea["usage_role"] != "Required dataset"].groupby("engagement_id").size()).fillna(0).astype(int)
    e["failing_count"] = e["engagement_id"].map(datasets[datasets["dq_status"] == "Failing"].groupby("engagement_id").size()).fillna(0).astype(int)
    e["uncertified_count"] = e["engagement_id"].map(datasets[datasets["cert"] != "Certified"].groupby("engagement_id").size()).fillna(0).astype(int)
    ev = t["audit_evidence"]
    e["evidence_total"] = e["engagement_id"].map(ev.groupby("engagement_id").size()).fillna(0).astype(int)
    e["evidence_received"] = e["engagement_id"].map(ev[ev["status"] == "Received"].groupby("engagement_id").size()).fillna(0).astype(int)
    e["evidence_overdue"] = e["engagement_id"].map(ev[ev["status"] == "Overdue"].groupby("engagement_id").size()).fillna(0).astype(int)
    e["status_rank"] = e["status"].map({"Fieldwork": 0, "Reporting": 1, "Planning": 2, "Completed": 3})
    return e.sort_values(["status_rank", "start_date"]).reset_index(drop=True)


def engagements() -> pd.DataFrame:
    return _engagements(db.data_version())


def engagement(engagement_id: str) -> dict | None:
    e = engagements()
    hit = e[e["engagement_id"] == engagement_id]
    return repo.record(hit.iloc[0]) if len(hit) else None


def engagement_assets(engagement_id: str) -> pd.DataFrame:
    ea = repo.table("engagement_assets")
    ea = ea[ea["engagement_id"] == engagement_id]
    f = cat.asset_frame()
    out = ea.merge(f, on="asset_id", how="left")
    out["role_rank"] = out["usage_role"].map({"Required dataset": 0, "Analytics process": 1, "Analytics output": 2})
    return out.sort_values(["role_rank", "name"])


def dependencies(engagement_id: str) -> dict:
    """Everything an engagement relies on, traced through lineage."""
    assets = engagement_assets(engagement_id)
    datasets = assets[assets["usage_role"] == "Required dataset"]
    outputs = assets[assets["usage_role"] != "Required dataset"]
    g = lin.graph()
    upstream: set[str] = set()
    for aid in datasets["asset_id"]:
        upstream |= nx.ancestors(g, aid)
    systems = sorted(n for n in upstream if g.nodes[n]["type"] == "Source Database")
    f = cat.asset_frame().set_index("asset_id")

    owners = (datasets[datasets["owner_name"].notna()].groupby(["owner_name", "owner_title", "owner_department"])
              .agg(datasets=("name", list)).reset_index().sort_values("owner_name"))
    concerns = dq.rules()
    concerns = concerns[concerns["asset_id"].isin(datasets["asset_id"]) & (concerns["status"] != "Pass")]
    sensitive = datasets[datasets["classification"].isin(SENSITIVE_LEVELS) | (datasets["pii_column_count"] > 0)]
    stale = sorted(n for n in (upstream | set(datasets["asset_id"])) if f.loc[n, "is_stale"] == 1 or f.loc[n, "refresh_status"] == "Failed")
    return {
        "datasets": datasets, "outputs": outputs, "systems": cat.assets_by_ids(systems), "owners": owners,
        "concerns": concerns, "sensitive": sensitive, "stale": cat.assets_by_ids(stale),
        "closure": set(datasets["asset_id"]) | set(outputs["asset_id"]) | upstream,
    }


def evidence(engagement_id: str | None = None) -> pd.DataFrame:
    ev = repo.table("audit_evidence")
    if engagement_id:
        ev = ev[ev["engagement_id"] == engagement_id]
    f = cat.asset_frame().set_index("asset_id")
    out = ev.copy()
    out["asset_name"] = out["asset_id"].map(f["name"])
    out["object_name"] = out["asset_id"].map(f["object_name"])
    out["provided_by_name"] = out["provided_by"].map(repo.owner_name)
    out["age_days"] = (repo.now().normalize() - out["evidence_date"]).dt.days
    out["status_rank"] = out["status"].map({"Overdue": 0, "Requested": 1, "Under Review": 2, "Received": 3})
    return out.sort_values(["status_rank", "evidence_date"])


def audit_asset_ids() -> set[str]:
    return set(repo.table("engagement_assets")["asset_id"])


@st.cache_resource(show_spinner=False)
def _risk_indicators(version: str) -> list[dict]:
    """The six audit risk indicators, each with the assets that trigger it."""
    f = cat.asset_frame()
    by_id = f.set_index("asset_id")
    g = lin.graph()
    in_audit = audit_asset_ids()
    ea = repo.table("engagement_assets").merge(repo.table("audit_engagements")[["engagement_id", "name"]], on="engagement_id")
    used_by = ea.groupby("asset_id")["name"].agg(lambda s: sorted(set(s))).to_dict()
    audit_ds = f[f["asset_id"].isin(in_audit) & (f["group"] == "Dataset")]

    def rows(frame: pd.DataFrame, detail) -> list[dict]:
        return [{"asset_id": r["asset_id"], "name": r["name"], "asset_type": r["asset_type"], "detail": detail(r),
                 "engagements": used_by.get(r["asset_id"], []), "criticality": r["criticality"]} for r in frame.to_dict("records")]

    uncertified = audit_ds[audit_ds["certification_status"] != "Certified"]
    failing = audit_ds[audit_ds["dq_rules_failed"] > 0]
    lineage_gap = f[f["asset_id"].isin(in_audit) & (f["lineage_status"] != "Complete")]

    stale_ids = set(f.loc[(f["is_stale"] == 1) | (f["refresh_status"] == "Failed"), "asset_id"])
    stale_hits = []
    for aid in audit_ds["asset_id"]:
        culprits = sorted(((nx.ancestors(g, aid) | {aid}) & stale_ids), key=lambda n: by_id.loc[n, "name"])
        if culprits:
            stale_hits.append((aid, culprits))
    stale_rows = [{"asset_id": aid, "name": by_id.loc[aid, "name"], "asset_type": by_id.loc[aid, "asset_type"],
                   "detail": "Stale or failing upstream: " + ", ".join(by_id.loc[c, "name"] for c in culprits[:3]),
                   "engagements": used_by.get(aid, []), "criticality": by_id.loc[aid, "criticality"]} for aid, culprits in stale_hits]

    sensitive = f[(f["group"] == "Dataset") & (f["classification"].isin(SENSITIVE_LEVELS) | (f["classification"] == "Confidential"))]
    unowned = sensitive[sensitive["owner_name"].isna() | sensitive["steward_name"].isna()]

    # "Unreliable" means a serious failing rule, stale data or a lapsed certification —
    # a medium-severity warning on an optional input does not make a report unreliable.
    rules = repo.table("dq_rules")
    serious_fail = set(rules.loc[(rules["status"] == "Fail") & rules["severity"].isin(["Critical", "High"]), "asset_id"])
    unreliable = set(f.loc[(f["group"] == "Dataset") & (f["asset_id"].isin(serious_fail) | (f["is_stale"] == 1) |
                                                        (f["certification_status"] == "Certification Expired")), "asset_id"])
    critical_reports = f[f["asset_type"].isin(CONSUMER_TYPES) & (f["criticality"] == "Critical")]
    report_rows = []
    for r in critical_reports.to_dict("records"):
        bad = sorted((nx.ancestors(g, r["asset_id"]) & unreliable), key=lambda n: by_id.loc[n, "name"])
        if bad:
            report_rows.append({"asset_id": r["asset_id"], "name": r["name"], "asset_type": r["asset_type"],
                                "detail": "Depends on " + ", ".join(by_id.loc[b, "name"] for b in bad[:3]) + (f" +{len(bad) - 3} more" if len(bad) > 3 else ""),
                                "engagements": used_by.get(r["asset_id"], []), "criticality": r["criticality"]})

    def missing_roles(r) -> str:
        gaps = [label for label, col in (("business owner", "owner_name"), ("data steward", "steward_name")) if pd.isna(r[col])]
        return f"{r['classification']} · no {' or '.join(gaps)} assigned"

    return [
        {"key": "uncertified", "title": "Uncertified datasets in audit analytics", "icon": "badge-off", "tone": "serious",
         "help": "Datasets used by an engagement that are not currently certified.",
         "items": rows(uncertified, lambda r: r["certification_status"])},
        {"key": "failing", "title": "Datasets with failed quality rules", "icon": "shield-alert", "tone": "critical",
         "help": "Datasets used by an engagement with at least one failing validation rule.",
         "items": rows(failing, lambda r: f"{r['dq_rules_failed']} failing rule{'s' if r['dq_rules_failed'] != 1 else ''} · score {r['dq_score']:.1f}%")},
        {"key": "lineage", "title": "Missing lineage documentation", "icon": "unlink", "tone": "warning",
         "help": "Audit assets whose lineage is incomplete or undocumented.",
         "items": rows(lineage_gap, lambda r: f"Lineage {r['lineage_status'].lower()}")},
        {"key": "stale", "title": "Stale source data", "icon": "clock-alert", "tone": "serious",
         "help": "Audit datasets that are stale, or fed by a stale or failing upstream asset.", "items": stale_rows},
        {"key": "unowned", "title": "Sensitive data without clear ownership", "icon": "user-x", "tone": "warning",
         "help": "Confidential or more sensitive datasets with no business owner or no steward.",
         "items": rows(unowned, missing_roles)},
        {"key": "reports", "title": "Critical reports on unreliable data", "icon": "file-warning", "tone": "critical",
         "help": "Business-critical reports that depend on a dataset with a serious failing rule, stale data or an expired certification.", "items": report_rows},
    ]


def risk_indicators() -> list[dict]:
    return _risk_indicators(db.data_version())


def summary() -> dict:
    e = engagements()
    active = e[e["status"] != "Completed"]
    f = cat.asset_frame()
    in_audit = f[f["asset_id"].isin(audit_asset_ids())]
    datasets = in_audit[in_audit["group"] == "Dataset"]
    concerns = dq.rules()
    concerns = concerns[concerns["asset_id"].isin(datasets["asset_id"]) & (concerns["status"] != "Pass")]
    return {
        "active": int(len(active)), "fieldwork": int((e["status"] == "Fieldwork").sum()),
        "datasets": int(len(datasets)), "assets": int(len(in_audit)),
        "dq_exceptions": int(len(concerns)), "dq_failing": int((concerns["status"] == "Fail").sum()),
        "evidence_overdue": int(e["evidence_overdue"].sum()),
        "indicator_hits": int(sum(len(i["items"]) for i in risk_indicators())),
    }
