"""Ownership, classification, certification and the business glossary."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from config import CERTIFICATIONS, CLASSIFICATIONS
from database import db
from services import catalogue_service as cat
from services import repository as repo


def governed_assets() -> pd.DataFrame:
    """Datasets are the unit of governance: they carry owners, stewards and certification."""
    f = cat.asset_frame()
    return f[f["group"] == "Dataset"]


def ownership_summary() -> dict:
    d = governed_assets()
    return {
        "datasets": int(len(d)),
        "no_owner": int(d["owner_name"].isna().sum()),
        "no_steward": int(d["steward_name"].isna().sum()),
        "fully_assigned": int((d["owner_name"].notna() & d["steward_name"].notna() & d["technical_owner_name"].notna()).sum()),
        "departments": int(d["owner_department"].nunique()),
    }


def owners_directory() -> pd.DataFrame:
    """People with the number of datasets they are accountable for in each role."""
    d = governed_assets()
    o = repo.table("owners").copy()
    o["owned"] = o["owner_id"].map(d.groupby("owner_id").size()).fillna(0).astype(int)
    o["stewarded"] = o["owner_id"].map(d.groupby("steward_id").size()).fillna(0).astype(int)
    o["engineered"] = o["owner_id"].map(d.groupby("technical_owner_id").size()).fillna(0).astype(int)
    o["total"] = o["owned"] + o["stewarded"] + o["engineered"]
    return o[o["total"] > 0].sort_values(["total", "name"], ascending=[False, True])


def classification_summary() -> list[dict]:
    f = cat.asset_frame()
    d = f[f["group"] == "Dataset"]
    cols = repo.table("columns")
    out = []
    for level, meta in CLASSIFICATIONS.items():
        out.append({"level": level, "tone": meta["tone"], "summary": meta["summary"], "handling": meta["handling"],
                    "assets": int((f["classification"] == level).sum()), "datasets": int((d["classification"] == level).sum()),
                    "columns": int((cols["classification"] == level).sum())})
    return out


def pii_columns() -> pd.DataFrame:
    cols = repo.table("columns")
    f = cat.asset_frame().set_index("asset_id")
    out = cols[cols["is_pii"] == 1].copy()
    out["asset_name"] = out["asset_id"].map(f["name"])
    out["object_name"] = out["asset_id"].map(f["object_name"])
    out["owner_name"] = out["asset_id"].map(f["owner_name"])
    out["group"] = out["asset_id"].map(f["group"])
    return out


def certification_summary() -> list[dict]:
    d = governed_assets()
    return [{"status": s, "tone": m["tone"], "icon": m["icon"], "count": int((d["certification_status"] == s).sum())} for s, m in CERTIFICATIONS.items()]


def certification_register() -> pd.DataFrame:
    d = governed_assets().copy()
    now = repo.now()
    d["days_to_expiry"] = (d["certification_expires"] - now).dt.days
    d["cert_rank"] = d["certification_status"].map({"Certification Expired": 0, "Pending Certification": 1, "Not Certified": 2, "Certified": 3})
    return d.sort_values(["cert_rank", "days_to_expiry", "name"])


# ---------------------------------------------------------------- glossary
@st.cache_resource(show_spinner=False)
def _glossary(version: str) -> pd.DataFrame:
    t = repo.tables()
    g = t["glossary_terms"].copy()
    g["domain"] = g["domain_id"].map(t["domains"].set_index("domain_id")["name"])
    g["owner_name"] = g["owner_id"].map(repo.owner_name)
    links = t["glossary_links"]
    g["dataset_ids"] = g["term_id"].map(links[links["column_name"] == ""].groupby("term_id")["asset_id"].agg(list))
    col_links = links[links["column_name"] != ""].assign(ref=lambda x: x["asset_id"] + "." + x["column_name"])
    g["column_refs"] = g["term_id"].map(col_links.groupby("term_id")["ref"].agg(list))
    for col in ("dataset_ids", "column_refs"):
        g[col] = g[col].apply(lambda v: v if isinstance(v, list) else [])
    g["search_blob"] = (g["term"] + " " + g["definition"] + " " + g["synonyms"] + " " + g["domain"]).str.lower()
    return g.sort_values("term").reset_index(drop=True)


def glossary(query: str = "", domain: str | None = None, status: str | None = None) -> pd.DataFrame:
    g = _glossary(db.data_version())
    mask = pd.Series(True, index=g.index)
    if domain and domain != "All":
        mask &= g["domain"] == domain
    if status and status != "All":
        mask &= g["status"] == status
    for token in query.lower().split():
        mask &= g["search_blob"].str.contains(token, regex=False)
    return g[mask]


def term(term_id: str) -> dict | None:
    g = _glossary(db.data_version())
    hit = g[g["term_id"] == term_id]
    return repo.record(hit.iloc[0]) if len(hit) else None


def terms_for_asset(asset_id: str) -> list[dict]:
    g = _glossary(db.data_version())
    return [repo.record(r) for r in g[g["dataset_ids"].apply(lambda ids: asset_id in ids)].to_dict("records")]
