"""Catalogue queries and the wide per-asset frame that backs the UI.

`asset_frame()` is the backbone of the application: one row per data asset
with every attribute a page needs — identity, ownership, classification,
certification, quality scores by dimension, usage and popularity, lineage
neighbours, top consumers, glossary terms and audit usage. The dataset detail
page is rendered from a single row of this frame (`dataset_page_frame`).
"""
from __future__ import annotations

import json
from collections import defaultdict

import pandas as pd
import streamlit as st

from config import ASSET_TYPES, CONSUMER_TYPES, CURRENT_USER_ID, DATASET_TYPES, DQ_DIMENSIONS, SENSITIVE_LEVELS
from database import db
from services import lineage_service as lin
from services import repository as repo

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- formatting
def rel_time(ts, now: pd.Timestamp | None = None) -> str:
    if ts is None or pd.isna(ts):
        return "—"
    ts = pd.Timestamp(ts)
    now = now or repo.now()
    seconds = (now - ts).total_seconds()
    if seconds < 0:
        days = int(-seconds // 86400)
        return "today" if days == 0 else (f"in {days}d" if days < 60 else f"in {days // 30} months")
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    days = int(seconds // 86400)
    if days < 14:
        return f"{days}d ago"
    if days < 60:
        return f"{days // 7}w ago"
    return fmt_date(ts)


def fmt_date(ts) -> str:
    if ts is None or pd.isna(ts):
        return "—"
    ts = pd.Timestamp(ts)
    return f"{MONTHS[ts.month - 1]} {ts.day}, {ts.year}"


def fmt_datetime(ts) -> str:
    if ts is None or pd.isna(ts):
        return "—"
    ts = pd.Timestamp(ts)
    hour = ts.hour % 12 or 12
    return f"{MONTHS[ts.month - 1]} {ts.day}, {ts.year}, {hour}:{ts.minute:02d} {'AM' if ts.hour < 12 else 'PM'} (UTC)"


def compact(n) -> str:
    """98,700 -> '98.7k'; 4,060,573,760 -> '4.06B'."""
    if n is None or pd.isna(n):
        return "—"
    n = float(n)
    for limit, suffix, digits in ((1e9, "B", 2), (1e6, "M", 2 if abs(n) < 1e7 else 1), (1e3, "k", 1)):
        if abs(n) >= limit:
            text = f"{n / limit:.{digits}f}".rstrip("0").rstrip(".")
            return f"{text}{suffix}"
    return f"{int(round(n)):,}"


def fmt_size(mb) -> str:
    if mb is None or pd.isna(mb):
        return "—"
    mb = float(mb)
    if mb >= 1_000_000:
        return f"{mb / 1_000_000:.2f} TB"
    if mb >= 1000:
        return f"{mb / 1000:.1f} GB"
    return f"{mb:.0f} MB"


# ---------------------------------------------------------------- the asset frame
@st.cache_resource(show_spinner=False)
def _asset_frame(version: str) -> pd.DataFrame:
    t = repo.tables()
    a = t["assets"].copy()
    owners = t["owners"].set_index("owner_id")
    domains = t["domains"].set_index("domain_id")["name"]

    for role, col in (("owner", "owner_id"), ("steward", "steward_id"), ("technical_owner", "technical_owner_id"), ("certified_by", "certified_by")):
        a[f"{role}_name"] = a[col].map(owners["name"])
        if role != "certified_by":
            a[f"{role}_department"] = a[col].map(owners["department"])
            a[f"{role}_title"] = a[col].map(owners["title"])
    a["domain"] = a["domain_id"].map(domains)
    a["group"] = a["asset_type"].map(lambda v: ASSET_TYPES[v]["group"])
    a["is_sensitive"] = a["classification"].isin(SENSITIVE_LEVELS)

    def to_lists(series: pd.Series) -> pd.Series:
        return a["asset_id"].map(series).apply(lambda v: v if isinstance(v, list) else [])

    tags = t["asset_tags"].sort_values(["asset_id", "position"]).groupby("asset_id")["tag"].agg(list)
    a["tags"] = to_lists(tags)

    cols = t["columns"]
    a["column_count"] = a["asset_id"].map(cols.groupby("asset_id").size()).fillna(0).astype(int)
    a["pii_column_count"] = a["asset_id"].map(cols[cols["is_pii"] == 1].groupby("asset_id").size()).fillna(0).astype(int)

    # ---- data quality
    scores = t["dq_scores"].pivot(index="asset_id", columns="dimension", values="score")
    for dim in DQ_DIMENSIONS:
        a[f"dq_{dim.lower()}"] = a["asset_id"].map(scores[dim]) if dim in scores else float("nan")
    a["dq_score"] = a[[f"dq_{d.lower()}" for d in DQ_DIMENSIONS]].mean(axis=1).round(1)
    rules = t["dq_rules"]
    by_status = rules.groupby(["asset_id", "status"]).size().unstack(fill_value=0)
    for status, col in (("Pass", "dq_rules_passed"), ("Warning", "dq_rules_warning"), ("Fail", "dq_rules_failed")):
        a[col] = a["asset_id"].map(by_status[status] if status in by_status else pd.Series(dtype=int)).fillna(0).astype(int)
    a["dq_rules_total"] = a["dq_rules_passed"] + a["dq_rules_warning"] + a["dq_rules_failed"]

    def dq_status(r) -> str:
        if r["dq_rules_failed"] > 0:
            return "Failing"
        if r["dq_rules_warning"] > 0:
            return "Warning"
        if r["dq_rules_total"] > 0 or pd.notna(r["dq_score"]):
            return "Passing"
        return "Not monitored"

    a["dq_status"] = a.apply(dq_status, axis=1)
    issues = t["dq_issues"]
    open_issues = issues[issues["status"] != "Resolved"].groupby("asset_id").size()
    a["open_issues"] = a["asset_id"].map(open_issues).fillna(0).astype(int)

    # ---- usage & popularity
    u = t["usage_daily"]
    end = u["usage_date"].max()
    age = (end - u["usage_date"]).dt.days
    def window(lo: int, hi: int, col: str = "views") -> pd.Series:
        return u[(age >= lo) & (age < hi)].groupby("asset_id")[col].sum()

    a["views_30d"] = a["asset_id"].map(window(0, 30)).fillna(0).astype(int)
    a["views_prev_30d"] = a["asset_id"].map(window(30, 60)).fillna(0).astype(int)
    a["views_90d"] = a["asset_id"].map(window(0, 90)).fillna(0).astype(int)
    a["views_6m"] = a["asset_id"].map(window(0, 182)).fillna(0).astype(int)
    a["views_prev_6m"] = a["asset_id"].map(window(182, 364)).fillna(0).astype(int)
    a["views_12m"] = a["asset_id"].map(window(0, 365)).fillna(0).astype(int)
    a["queries_30d"] = a["asset_id"].map(window(0, 30, "queries")).fillna(0).astype(int)
    a["avg_daily_users_30d"] = a["asset_id"].map(u[age < 30].groupby("asset_id")["unique_users"].mean()).fillna(0).round(0).astype(int)
    prev = a["views_prev_6m"].where(a["views_prev_6m"] > 0)
    a["views_trend_pct"] = ((a["views_6m"] - a["views_prev_6m"]) / prev * 100).round(1)
    last_used = u[u["views"] > 0].groupby("asset_id")["usage_date"].max()
    a["last_accessed_on"] = a["asset_id"].map(last_used)

    monthly = u.assign(month=u["usage_date"].dt.to_period("M")).groupby(["asset_id", "month"])["views"].sum().reset_index()
    monthly_map: dict[str, list[dict]] = defaultdict(list)
    for r in monthly.sort_values("month").itertuples():
        monthly_map[r.asset_id].append({"month": str(r.month), "label": MONTHS[r.month.month - 1], "views": int(r.views)})
    a["monthly_views"] = a["asset_id"].map(lambda k: monthly_map.get(k, [])[-12:])

    # ---- lineage neighbourhood
    g = lin.graph()
    up_ids, down_ids, up_pipes, down_pipes, down_total, up_total, systems, consumers_total = [], [], [], [], [], [], [], []
    name_of = a.set_index("asset_id")["name"]
    for aid in a["asset_id"]:
        up, down = lin.hops(aid, "up"), lin.hops(aid, "down")
        up_ids.append(sorted((n for n, d in up.items() if d == 1 and not g.nodes[n]["pipeline"]), key=lambda n: name_of[n]))
        down_ids.append(sorted((n for n, d in down.items() if d == 1 and not g.nodes[n]["pipeline"]), key=lambda n: name_of[n]))
        up_pipes.append(lin.pipelines_adjacent(aid, "up"))
        down_pipes.append(lin.pipelines_adjacent(aid, "down"))
        down_total.append(sum(1 for n in down if not g.nodes[n]["pipeline"]))
        up_total.append(sum(1 for n in up if not g.nodes[n]["pipeline"]))
        consumers_total.append(sum(1 for n in down if g.nodes[n]["type"] in CONSUMER_TYPES))
        systems.append([name_of[s] for s in lin.source_systems(aid)])
    a["upstream_ids"], a["downstream_ids"] = up_ids, down_ids
    a["upstream_pipeline_ids"], a["downstream_pipeline_ids"] = up_pipes, down_pipes
    a["upstream_count"] = [len(v) for v in up_ids]
    a["downstream_count"] = [len(v) for v in down_ids]
    a["upstream_total"], a["downstream_total"], a["downstream_consumers"] = up_total, down_total, consumers_total
    a["source_systems"] = systems
    a["has_broken_dependency"] = [bool(lin.health(aid)["broken_in"]) for aid in a["asset_id"]]
    a["stale_upstream_ids"] = [lin.health(aid)["stale_upstream"] for aid in a["asset_id"]]

    # ---- consumers, glossary, audit usage
    cons = t["usage_consumers"].sort_values(["asset_id", "share_pct"], ascending=[True, False])
    cons_map: dict[str, list[dict]] = defaultdict(list)
    for r in cons.to_dict("records"):
        cons_map[r["asset_id"]].append({"name": r["consumer_name"], "type": r["consumer_type"],
                                        "asset_id": repo.clean(r["consumer_asset_id"]), "share": float(r["share_pct"])})
    a["top_consumers"] = a["asset_id"].map(lambda k: cons_map.get(k, []))

    gl = t["glossary_links"].merge(t["glossary_terms"][["term_id", "term"]], on="term_id")
    gl_assets = gl[gl["column_name"] == ""].sort_values("term").groupby("asset_id")["term"].agg(list)
    a["glossary_terms"] = to_lists(gl_assets)
    ea = t["engagement_assets"].merge(t["audit_engagements"][["engagement_id", "name"]], on="engagement_id")
    a["engagement_ids"] = to_lists(ea.groupby("asset_id")["engagement_id"].agg(list))
    a["engagements"] = to_lists(ea.groupby("asset_id")["name"].agg(list))

    # ---- popularity: usage, reach (people) and downstream connections
    def norm(s: pd.Series) -> pd.Series:
        top = s.max()
        return s / top if top else s * 0.0

    a["popularity_score"] = (100 * (0.60 * norm(a["views_90d"]) + 0.15 * norm(a["avg_daily_users_30d"]) + 0.25 * norm(a["downstream_total"]))).round(1)
    return a.sort_values("popularity_score", ascending=False).reset_index(drop=True)


def asset_frame() -> pd.DataFrame:
    """One row per asset. Shared and cached — do not mutate."""
    return _asset_frame(db.data_version())


def dataset_page_frame(asset_id: str | None = None) -> pd.DataFrame:
    """The dataframe behind the dataset detail page.

    With an `asset_id` it returns the single row that page renders from;
    without one, every dataset (warehouse tables, marts and target tables).
    """
    frame = asset_frame()
    if asset_id is not None:
        return frame[frame["asset_id"] == asset_id].reset_index(drop=True)
    return frame[frame["group"] == "Dataset"].reset_index(drop=True)


@st.cache_resource(show_spinner=False)
def _asset_index(version: str) -> dict[str, dict]:
    return {r["asset_id"]: repo.record(r) for r in asset_frame().to_dict("records")}


def get_asset(asset_id: str | None) -> dict | None:
    if not asset_id:
        return None
    return _asset_index(db.data_version()).get(asset_id)


def assets_by_ids(ids) -> list[dict]:
    index = _asset_index(db.data_version())
    return [index[i] for i in ids if i in index]


def name_of(asset_id: str) -> str:
    a = get_asset(asset_id)
    return a["name"] if a else asset_id


# ---------------------------------------------------------------- asset detail
def columns_for(asset_id: str) -> pd.DataFrame:
    cols = repo.table("columns")
    out = cols[cols["asset_id"] == asset_id].sort_values("ordinal").copy()
    if out.empty:
        return out
    gl = repo.table("glossary_links").merge(repo.table("glossary_terms")[["term_id", "term"]], on="term_id")
    gl = gl[(gl["asset_id"] == asset_id) & (gl["column_name"] != "")].set_index("column_name")
    out["glossary_term"] = out["name"].map(gl["term"].to_dict())
    out["glossary_term_id"] = out["name"].map(gl["term_id"].to_dict())
    out["sources"] = out["column_id"].map(lambda c: [m["source_column_id"] for m in lin.column_sources(c)])
    out["targets"] = out["column_id"].map(lambda c: [m["target_column_id"] for m in lin.column_targets(c)])
    return out


def column_profiles(asset_id: str) -> dict[str, dict]:
    """What profiling found in each of the asset's columns, by column id; `top` and `samples` are decoded lists."""
    p = repo.table("column_profiles")
    out = {}
    for r in p[p["column_id"].str.startswith(asset_id + ".")].to_dict("records"):
        r = repo.record(r)
        r["top"] = json.loads(r["top_values"]) if r["top_values"] else []
        r["samples"] = json.loads(r["sample_values"])
        for key in ("min_length", "max_length"):            # whole numbers that a column with gaps holds as floats
            r[key] = None if r[key] is None else int(r[key])
        out[r["column_id"]] = r
    return out


def qualified(column_id: str) -> str:
    """'customer_master.CUSTOMER_ID' -> 'CUSTOMER_MASTER.CUSTOMER_ID' using the physical object name."""
    asset_id, _, col = column_id.partition(".")
    a = get_asset(asset_id)
    return f"{(a['object_name'] or a['name']) if a else asset_id}.{col}"


def history_for(asset_id: str) -> pd.DataFrame:
    h = repo.table("asset_history")
    out = h[h["asset_id"] == asset_id].sort_values("changed_at", ascending=False).copy()
    out["changed_by_name"] = out["changed_by"].map(repo.owner_name)
    return out


def recent_changes(limit: int = 8) -> pd.DataFrame:
    h = repo.table("asset_history")
    out = h[h["summary"] != "Asset registered in the catalogue"].sort_values("changed_at", ascending=False).head(limit).copy()
    out["changed_by_name"] = out["changed_by"].map(repo.owner_name)
    out["asset_name"] = out["asset_id"].map(name_of)
    return out


def related_assets(asset_id: str) -> dict[str, list[dict]]:
    a = get_asset(asset_id)
    if not a:
        return {}
    g = lin.graph()
    down = lin.hops(asset_id, "down")
    consumers = sorted((n for n in down if g.nodes[n]["type"] in CONSUMER_TYPES), key=lambda n: (down[n], name_of(n)))
    downstream_datasets = sorted((n for n in down if g.nodes[n]["type"] in DATASET_TYPES), key=lambda n: (down[n], name_of(n)))
    frame = asset_frame()
    same = frame[(frame["domain_id"] == a["domain_id"]) & (frame["asset_id"] != asset_id) & (frame["group"] == "Dataset")]
    seen = set(a["upstream_ids"]) | set(downstream_datasets)
    same_ids = [i for i in same["asset_id"] if i not in seen][:5]
    return {
        "upstream": assets_by_ids(a["upstream_ids"]),
        "pipelines": assets_by_ids(a["upstream_pipeline_ids"] + a["downstream_pipeline_ids"]),
        "downstream": assets_by_ids(downstream_datasets),
        "consumers": assets_by_ids(consumers),
        "same_domain": assets_by_ids(same_ids),
    }


def sample_query(a: dict) -> str | None:
    if a["group"] not in ("Dataset", "Source") or not a.get("object_name"):
        return None
    cols = repo.table("columns")
    names = list(cols[cols["asset_id"] == a["asset_id"]].sort_values("ordinal")["name"].head(6))
    select = ",\n    ".join(names) if names else "*"
    return f"SELECT\n    {select}\nFROM {a['technical_name']}\nLIMIT 100;"


# ---------------------------------------------------------------- comments (live, user-writable)
def comments_for(asset_id: str) -> list[dict]:
    rows = db.read_rows(
        "SELECT c.comment_id, c.body, c.created_at, c.author_id, o.name AS author, o.title AS author_title, o.department "
        "FROM comments c JOIN owners o ON o.owner_id = c.author_id WHERE c.asset_id = ? ORDER BY c.created_at DESC, c.comment_id DESC",
        (asset_id,))
    for r in rows:
        r["created_at"] = pd.Timestamp(r["created_at"])
    return rows


def comment_count(asset_id: str) -> int:
    return int(db.read_value("SELECT COUNT(*) FROM comments WHERE asset_id = ?", (asset_id,), 0))


def add_comment(asset_id: str, body: str) -> None:
    body = body.strip()
    if not body:
        return
    db.execute("INSERT INTO comments (asset_id, author_id, body, created_at, is_sample) VALUES (?, ?, ?, ?, 0)",
               (asset_id, CURRENT_USER_ID, body[:2000], db.as_of().strftime(db.TS_FORMAT)))
