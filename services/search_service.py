"""Global search across assets, columns, glossary terms, people and engagements."""
from __future__ import annotations

import re

import streamlit as st

from database import db
from services import audit_service as audit
from services import catalogue_service as cat
from services import governance_service as gov
from services import repository as repo

# Result categories, in display order.
CATEGORIES = ["Datasets", "Tables", "Columns", "Reports", "Dashboards", "Applications", "Pipelines", "Databases",
              "Business glossary", "Owners", "Audit engagements"]
_TYPE_CATEGORY = {
    "Warehouse Table": "Datasets", "Data Mart": "Datasets", "Target Table": "Datasets", "Source Table": "Tables",
    "BI Report": "Reports", "Dashboard": "Dashboards", "Analytics Application": "Applications",
    "ETL Process": "Pipelines", "Transformation Job": "Pipelines", "Source Database": "Databases",
}
CATEGORY_ICONS = {
    "Datasets": "database", "Tables": "table", "Columns": "columns", "Reports": "file-text", "Dashboards": "bar-chart",
    "Applications": "cpu", "Pipelines": "shuffle", "Databases": "server", "Business glossary": "book", "Owners": "user",
    "Audit engagements": "clipboard",
}


@st.cache_resource(show_spinner=False)
def _index(version: str) -> list[dict]:
    """Flat search index. `text` is what is matched beyond title and subtitle."""
    items: list[dict] = []
    f = cat.asset_frame()
    top = max(float(f["popularity_score"].max()), 1.0)
    for r in f.to_dict("records"):
        r = repo.record(r)
        items.append({
            "cat": _TYPE_CATEGORY[r["asset_type"]], "title": r["name"], "sub": r["technical_name"],
            "meta": f"{r['asset_type']} · {r['domain']}", "text": f"{r['description']} {' '.join(r['tags'])} {r['owner_name'] or ''} {r['platform'] or ''}",
            "desc": r["description"],
            "target": f"asset:{r['asset_id']}", "type": r["asset_type"], "pop": round(r["popularity_score"] / top, 3),
        })
    by_id = f.set_index("asset_id")
    for c in repo.table("columns").to_dict("records"):
        a = by_id.loc[c["asset_id"]]
        obj = a["object_name"] if isinstance(a["object_name"], str) else a["name"]
        items.append({
            "cat": "Columns", "title": c["name"], "sub": f"{obj} · {c['data_type']}", "meta": a["name"], "text": c["description"],
            "target": f"column:{c['column_id']}", "type": "Column", "pop": round(float(a["popularity_score"]) / top * 0.6, 3),
        })
    for t in gov.glossary().to_dict("records"):
        items.append({"cat": "Business glossary", "title": t["term"], "sub": f"{t['domain']} · {t['status']}", "meta": "Glossary term",
                      "text": f"{t['definition']} {t['synonyms']}", "desc": t["definition"], "target": f"term:{t['term_id']}", "type": "Term", "pop": 0.5})
    owned = gov.owners_directory().set_index("owner_id")["total"].to_dict()
    for o in repo.table("owners").to_dict("records"):
        n = int(owned.get(o["owner_id"], 0))
        items.append({"cat": "Owners", "title": o["name"], "sub": f"{o['title']} · {o['department']}",
                      "meta": f"{n} dataset{'s' if n != 1 else ''}" if n else o["role"], "text": f"{o['role']} {o['email']}",
                      "target": f"owner:{o['owner_id']}", "type": "Person", "pop": min(n / 12, 1) * 0.5})
    for e in audit.engagements().to_dict("records"):
        items.append({"cat": "Audit engagements", "title": e["name"], "sub": f"{e['engagement_id']} · {e['status']}", "meta": "Audit engagement",
                      "text": f"{e['objective']} {e['lead_name']}", "desc": e["objective"], "target": f"engagement:{e['engagement_id']}", "type": "Engagement", "pop": 0.6})
    for it in items:
        it.setdefault("desc", it["text"])       # what a result shows as its snippet
        it["_title"] = it["title"].lower()
        it["_sub"] = it["sub"].lower()
        it["_text"] = it["text"].lower()
    return items


def index() -> list[dict]:
    return _index(db.data_version())


def tool_index() -> dict:
    """What the header search tool works from, entirely in the browser.

    `assets` carries every attribute the tool can filter, sort, list or preview;
    `others` is the columns, glossary terms, people and engagements it also finds.
    """
    return _tool_index(db.data_version())


@st.cache_resource(show_spinner=False)
def _tool_index(version: str) -> dict:
    columns = repo.table("columns").sort_values(["asset_id", "ordinal"]).groupby("asset_id")["name"].agg(list).to_dict()
    assets = []
    for r in cat.asset_frame().to_dict("records"):
        r = repo.record(r)
        names = columns.get(r["asset_id"], [])
        # a source system is its own source, so that filtering by system also lists the system
        systems = r["source_systems"] or ([r["name"]] if r["asset_type"] == "Source Database" else [])
        assets.append({
            "id": r["asset_id"], "title": r["name"], "tech": r["technical_name"], "type": r["asset_type"], "platform": r["platform"] or "",
            "domain": r["domain"], "owner": r["owner_name"] or "Unassigned", "steward": r["steward_name"] or "",
            "cls": r["classification"], "cert": r["certification_status"], "crit": r["criticality"] or "",
            "dq": r["dq_score"], "dqStatus": r["dq_status"], "db": r["database_name"] or "", "schema": r["schema_name"] or "", "systems": systems,
            "viewsLabel": cat.compact(r["views_6m"]), "down": r["downstream_total"], "pop": r["popularity_score"],
            "updated": cat.rel_time(r["updated_at"]), "updatedTs": int(r["updated_at"].timestamp()) if r["updated_at"] is not None else 0,
            "desc": r["description"], "tags": " ".join(r["tags"]), "cols": " ".join(names), "colNames": names[:14], "colCount": len(names),
            "target": f"asset:{r['asset_id']}",
        })
    others = []
    for i in index():
        if i["type"] not in ("Column", "Term", "Person", "Engagement"):
            continue
        item = {"y": i["type"], "t": i["title"], "s": i["sub"], "m": i["meta"], "x": i["desc"][:220], "g": i["target"], "p": i["pop"]}
        if i["type"] == "Column":
            item["a"] = i["target"].split(":", 1)[1].split(".")[0]       # its asset, so asset filters apply to columns too
        others.append(item)
    return {"assets": assets, "others": others}


def _score(item: dict, tokens: list[str], phrase: str) -> float:
    title, sub, text = item["_title"], item["_sub"], item["_text"]
    total = 0.0
    for tok in tokens:
        if tok in title:
            if title == tok:
                s = 100
            elif title.startswith(tok):
                s = 80
            elif re.search(r"(?:^|[\s_.\-(])" + re.escape(tok), title):
                s = 62
            else:
                s = 48
        elif tok in sub:
            s = 34
        elif re.search(r"(?:^|[^a-z0-9])" + re.escape(tok), text):     # descriptions match on word starts only
            s = 14
        else:
            return 0.0
        total += s
    score = total / len(tokens)
    if phrase and phrase in title:
        score += 18
    return score + item["pop"] * 12


def search(query: str, per_category: int = 6) -> dict[str, list[dict]]:
    """Categorised results, best match first within each category."""
    phrase = " ".join(query.lower().split())
    tokens = phrase.split()
    if not tokens:
        return {}
    scored: dict[str, list[tuple[float, dict]]] = {}
    for item in index():
        s = _score(item, tokens, phrase)
        if s > 0:
            scored.setdefault(item["cat"], []).append((s, item))
    out = {}
    for category in CATEGORIES:
        hits = scored.get(category)
        if hits:
            hits.sort(key=lambda h: -h[0])
            out[category] = [{**item, "score": round(s, 1), "total": len(hits)} for s, item in hits[:per_category]]
    return out


def count(results: dict[str, list[dict]]) -> int:
    return sum(r[0]["total"] for r in results.values() if r)
