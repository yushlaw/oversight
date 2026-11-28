"""Lineage graph, column-level lineage and impact analysis."""
from __future__ import annotations

from collections import defaultdict, deque

import networkx as nx
import pandas as pd
import streamlit as st

from config import ASSET_TYPES, CONSUMER_TYPES, CRITICALITY_ORDER, DATASET_TYPES, PIPELINE_TYPES
from database import db
from services import repository as repo

_PIPELINES = set(PIPELINE_TYPES)


# ---------------------------------------------------------------- graph
@st.cache_resource(show_spinner=False)
def _graph(version: str) -> nx.DiGraph:
    t = repo.tables()
    g = nx.DiGraph()
    for a in t["assets"].itertuples():
        g.add_node(a.asset_id, type=a.asset_type, pipeline=a.asset_type in _PIPELINES)
    for e in t["lineage_edges"].itertuples():
        g.add_edge(e.source_asset_id, e.target_asset_id, status=e.status, note=repo.clean(e.note))
    return g


def graph() -> nx.DiGraph:
    return _graph(db.data_version())


def hops(asset_id: str, direction: str = "down") -> dict[str, int]:
    """Reachable assets with their distance in *data-asset* hops.

    Pipelines are the plumbing between assets, not a hop of their own:
    DATASET -> job -> DATASET is one hop. Uses 0-1 breadth-first search.
    """
    g = graph()
    if asset_id not in g:
        return {}
    step = g.successors if direction == "down" else g.predecessors
    dist: dict[str, int] = {asset_id: 0}
    queue: deque[str] = deque([asset_id])
    while queue:
        node = queue.popleft()
        for nxt in step(node):
            cost = 0 if g.nodes[nxt]["pipeline"] else 1
            nd = dist[node] + cost
            if nxt not in dist or nd < dist[nxt]:
                dist[nxt] = nd
                (queue.appendleft if cost == 0 else queue.append)(nxt)
    dist.pop(asset_id)
    return dist


def neighbours(asset_id: str, direction: str) -> list[str]:
    """Immediate data assets one hop away (looking through pipelines)."""
    g = graph()
    return [n for n, d in hops(asset_id, direction).items() if d == 1 and not g.nodes[n]["pipeline"]]


def pipelines_adjacent(asset_id: str, direction: str) -> list[str]:
    g = graph()
    step = g.predecessors if direction == "up" else g.successors
    return [n for n in step(asset_id) if g.nodes[n]["pipeline"]]


def closure(asset_id: str) -> set[str]:
    """The asset with everything upstream and downstream of it."""
    g = graph()
    if asset_id not in g:
        return set()
    return {asset_id} | nx.ancestors(g, asset_id) | nx.descendants(g, asset_id)


def source_systems(asset_id: str) -> list[str]:
    g = graph()
    if asset_id not in g:
        return []
    nodes = nx.ancestors(g, asset_id) | {asset_id}
    return sorted(n for n in nodes if g.nodes[n]["type"] == "Source Database")


@st.cache_resource(show_spinner=False)
def _health(version: str) -> dict[str, dict]:
    """Per-asset dependency health derived from edge status and stale ancestors."""
    g = graph()
    assets = repo.table("assets").set_index("asset_id")
    stale = set(assets.index[assets["is_stale"] == 1]) | set(assets.index[assets["refresh_status"].isin(["Failed", "Stale", "Disabled"])])
    out = {}
    for n in g.nodes:
        broken_in = [(s, d.get("note")) for s, _, d in g.in_edges(n, data=True) if d["status"] == "broken"]
        stale_in = [(s, d.get("note")) for s, _, d in g.in_edges(n, data=True) if d["status"] == "stale"]
        stale_up = sorted((nx.ancestors(g, n) & stale))
        out[n] = {"broken_in": broken_in, "stale_in": stale_in, "stale_upstream": stale_up}
    return out


def health(asset_id: str) -> dict:
    return _health(db.data_version()).get(asset_id, {"broken_in": [], "stale_in": [], "stale_upstream": []})


# ---------------------------------------------------------------- column lineage
@st.cache_resource(show_spinner=False)
def _column_index(version: str) -> dict:
    cl = repo.table("column_lineage")
    by_target: dict[str, list[dict]] = defaultdict(list)
    by_source: dict[str, list[dict]] = defaultdict(list)
    for r in cl.to_dict("records"):
        r = repo.record(r)
        by_target[r["target_column_id"]].append(r)
        by_source[r["source_column_id"]].append(r)
    refs: dict[str, list[dict]] = defaultdict(list)
    for r in repo.table("job_column_refs").to_dict("records"):
        refs[r["column_id"]].append(r)
    return {"by_target": by_target, "by_source": by_source, "refs": refs}


def column_sources(column_id: str) -> list[dict]:
    return _column_index(db.data_version())["by_target"].get(column_id, [])


def column_targets(column_id: str) -> list[dict]:
    return _column_index(db.data_version())["by_source"].get(column_id, [])


def column_refs(column_id: str) -> list[dict]:
    """Jobs that depend on the column through a join or filter."""
    return _column_index(db.data_version())["refs"].get(column_id, [])


def column_closure(column_id: str, direction: str = "down") -> dict[str, int]:
    """Columns derived from (down) or feeding (up) a column, with distance."""
    step = column_targets if direction == "down" else column_sources
    key = "target_column_id" if direction == "down" else "source_column_id"
    dist: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque([(column_id, 0)])
    while queue:
        col, d = queue.popleft()
        for m in step(col):
            nxt = m[key]
            if nxt not in dist and nxt != column_id:
                dist[nxt] = d + 1
                queue.append((nxt, d + 1))
    return dist


def column_origin(column_id: str) -> list[str]:
    """Ultimate source columns (those with nothing upstream)."""
    up = column_closure(column_id, "up")
    roots = [c for c in up if not column_sources(c)]
    return sorted(roots) if roots else ([] if up else [column_id])


def mappings_for_asset(asset_id: str) -> pd.DataFrame:
    """Column mappings that populate an asset, one row per target column."""
    cl = repo.table("column_lineage")
    rows = cl[cl["target_column_id"].str.startswith(asset_id + ".")]
    if rows.empty:
        return pd.DataFrame(columns=["target_column", "sources", "transformation_type", "sql_expression", "job_asset_id", "join_condition", "filter_condition"])
    grouped = rows.groupby("target_column_id", sort=False).agg(
        sources=("source_column_id", list), transformation_type=("transformation_type", "first"),
        sql_expression=("sql_expression", "first"), job_asset_id=("job_asset_id", "first"),
        join_condition=("join_condition", "first"), filter_condition=("filter_condition", "first"),
    ).reset_index()
    grouped["target_column"] = grouped["target_column_id"].str.split(".").str[1]
    return grouped


# ---------------------------------------------------------------- component payload
def payload(node_ids: set[str] | list[str]) -> dict:
    """Nodes, edges and column mappings for the lineage component."""
    from services import catalogue_service as cat  # local import: catalogue builds on this module

    ids = set(node_ids)
    frame = cat.asset_frame()
    frame = frame[frame["asset_id"].isin(ids)]
    cols = repo.table("columns")
    cols = cols[cols["asset_id"].isin(ids)].sort_values(["asset_id", "ordinal"])
    cols_by_asset: dict[str, list[dict]] = defaultdict(list)
    for c in cols.itertuples():
        cols_by_asset[c.asset_id].append({"n": c.name, "t": c.data_type, "pk": int(c.is_primary_key), "pii": int(c.is_pii)})

    failures = dict(line.split("\t", 1) for line in (db.get_meta("job_failures", "") or "").splitlines() if "\t" in line)
    now = repo.now()
    nodes = []
    for r in frame.to_dict("records"):
        r = repo.record(r)
        meta = ASSET_TYPES[r["asset_type"]]
        status, tone = _node_status(r, now)
        node = {
            "id": r["asset_id"], "name": r["name"], "tech": r["object_name"] or r["technical_name"], "full": r["technical_name"],
            "type": r["asset_type"], "group": meta["group"], "stage": meta["stage"], "platform": r["platform"],
            "db": r["database_name"], "schema": r["schema_name"], "owner": r["owner_name"], "steward": r["steward_name"],
            "techOwner": r["technical_owner_name"], "domain": r["domain"], "desc": r["description"],
            "status": status, "tone": tone, "updated": cat.fmt_datetime(r["updated_at"]),
            "quality": r["dq_score"], "qualityStatus": r["dq_status"], "classification": r["classification"],
            "certification": r["certification_status"], "criticality": r["criticality"], "lineageStatus": r["lineage_status"],
            "stale": bool(r["is_stale"]), "refresh": r["refresh_frequency"], "views": r["views_6m"],
        }
        if meta["group"] == "Pipeline":
            node["job"] = {"engine": r["engine"], "schedule": r["schedule"], "duration": r["run_duration_sec"],
                           "status": r["refresh_status"], "sql": r["sql_text"], "failure": failures.get(r["asset_id"])}
        if r["asset_id"] in cols_by_asset:
            node["columns"] = cols_by_asset[r["asset_id"]]
        nodes.append(node)

    edges = repo.table("lineage_edges")
    edges = edges[edges["source_asset_id"].isin(ids) & edges["target_asset_id"].isin(ids)]
    edge_list = [{"s": e.source_asset_id, "t": e.target_asset_id, "status": e.status, "note": repo.clean(e.note)} for e in edges.itertuples()]

    cl = repo.table("column_lineage")
    src_asset = cl["source_column_id"].str.split(".").str[0]
    tgt_asset = cl["target_column_id"].str.split(".").str[0]
    cl = cl[src_asset.isin(ids) & tgt_asset.isin(ids)]
    col_edges = [{"s": m.source_column_id, "t": m.target_column_id, "job": m.job_asset_id, "kind": m.transformation_type,
                  "sql": m.sql_expression, "join": repo.clean(m.join_condition), "filter": repo.clean(m.filter_condition)}
                 for m in cl.itertuples()]
    refs = repo.table("job_column_refs")
    refs = refs[refs["job_asset_id"].isin(ids) & refs["column_id"].str.split(".").str[0].isin(ids)]
    col_refs = [{"c": r.column_id, "job": r.job_asset_id, "usage": r.usage} for r in refs.itertuples()]
    return {"nodes": nodes, "edges": edge_list, "colEdges": col_edges, "colRefs": col_refs}


def _node_status(r: dict, now: pd.Timestamp) -> tuple[str, str]:
    from services import catalogue_service as cat

    when = cat.rel_time(r["last_refresh_at"] or r["updated_at"], now)
    group = ASSET_TYPES[r["asset_type"]]["group"]
    if r["refresh_status"] == "Failed":
        return f"Failed {when}", "bad"
    if r["refresh_status"] == "Disabled":
        return "Disabled", "muted"
    if r["is_stale"]:
        return f"Stale · refreshed {when}", "warn"
    if group == "Pipeline":
        return f"Succeeded {when}", "ok"
    return f"Updated {when}", "ok"


# ---------------------------------------------------------------- impact analysis
BREAKING_CHANGES = {"Rename column", "Drop column", "Retire asset", "Rename asset", "Delay refresh"}


def impact_nodes(asset_id: str, affected: set[str]) -> set[str]:
    """The nodes of an impact map: the affected assets plus whatever connects them to the origin."""
    g = graph()
    reach = nx.descendants(g, asset_id)
    bridges: set[str] = set()
    for a in affected:
        bridges |= nx.ancestors(g, a)
    return {asset_id} | (reach & (affected | bridges))


def impact(asset_id: str, column: str | None = None, change: str = "Rename column") -> dict:
    """What is affected if an asset — or one of its columns — changes.

    Breaking changes (rename, drop, retire) stop every transformation that
    references the column, so everything downstream of those jobs is affected.
    Value-level changes (data type, business logic) flow only along the
    column-level derivations.
    """
    from services import catalogue_service as cat

    g = graph()
    frame = cat.asset_frame().set_index("asset_id")
    affected: dict[str, dict] = {}
    derived_cols: dict[str, list[str]] = defaultdict(list)

    def touch(aid: str, reason: str, rank: int) -> None:
        if aid == asset_id:
            return
        cur = affected.get(aid)
        if cur is None or rank < cur["rank"]:
            affected[aid] = {"reason": reason, "rank": rank}

    if column is None:
        root_name = frame.loc[asset_id, "name"]
        for aid, d in hops(asset_id, "down").items():
            is_pipe = g.nodes[aid]["pipeline"]
            if is_pipe and asset_id in g.predecessors(aid):
                touch(aid, f"Reads {root_name} directly", 0)
            elif is_pipe:
                touch(aid, "Runs on data derived from this asset", 2)
            elif d <= 1:
                touch(aid, f"Built directly from {root_name}", 1)
            else:
                touch(aid, "Depends on it through intermediate datasets", 2)
    else:
        col_id = f"{asset_id}.{column}"
        breaking = change in BREAKING_CHANGES
        down_cols = column_closure(col_id, "down")
        for c in down_cols:
            derived_cols[c.split(".")[0]].append(c.split(".")[1])
        direct_jobs: dict[str, set[str]] = defaultdict(set)
        for m in column_targets(col_id):
            direct_jobs[m["job_asset_id"]].add("select")
        for r in column_refs(col_id):
            direct_jobs[r["job_asset_id"]].add(r["usage"])
        for job, usages in direct_jobs.items():
            how = " and ".join(sorted({"select": "projects it", "join": "joins on it", "filter": "filters on it"}[u] for u in usages))
            touch(job, f"References {column} — {how}" + ("; the job will fail" if breaking else ""), 0)
        # columns derived further downstream, and the jobs that derive them
        for c, d in down_cols.items():
            aid = c.split(".")[0]
            names = sorted(set(derived_cols[aid]))
            listed = ", ".join(names[:3]) + (f" +{len(names) - 3} more" if len(names) > 3 else "")
            touch(aid, f"{listed} {'are' if len(names) > 1 else 'is'} derived from {frame.loc[asset_id, 'object_name'] or frame.loc[asset_id, 'name']}.{column}", 1 if d == 1 else 2)
            for m in column_sources(c):
                if m["source_column_id"] == col_id or m["source_column_id"] in down_cols:
                    touch(m["job_asset_id"], "Derives columns that depend on it", 0 if m["source_column_id"] == col_id else 2)
        seeds = set(affected)
        if breaking:
            for job in direct_jobs:
                for out in g.successors(job):
                    touch(out, "Refresh blocked — its load job would fail", 1)
                    seeds.add(out)
        # consumers and anything else downstream of what is already affected
        for seed in list(seeds):
            if g.nodes[seed]["pipeline"] and not breaking:
                continue
            for aid, d in hops(seed, "down").items():
                node_type = g.nodes[aid]["type"]
                if node_type in CONSUMER_TYPES and (breaking or seed in g.predecessors(aid)):
                    touch(aid, f"Reads {frame.loc[seed, 'name']}" if seed in g.predecessors(aid) else "Reads data derived from the changed column", 2 if d > 1 else 1)
                elif breaking:
                    touch(aid, "Downstream of a blocked refresh", 2)

    base = hops(asset_id, "down")
    rows = []
    for aid, info in affected.items():
        if aid not in frame.index:
            continue
        a = frame.loc[aid]
        distance = base.get(aid, 0)
        level = "Direct" if info["rank"] <= 1 and distance <= 1 else "Indirect"
        rows.append({
            "asset_id": aid, "name": a["name"], "technical_name": a["technical_name"], "asset_type": a["asset_type"], "group": a["group"],
            "distance": distance, "level": level, "criticality": a["criticality"], "reason": info["reason"],
            "columns": sorted(set(derived_cols.get(aid, []))), "domain": a["domain"], "owner_name": repo.clean(a["owner_name"]),
            "dq_status": a["dq_status"], "classification": a["classification"],
        })
    result = pd.DataFrame(rows, columns=["asset_id", "name", "technical_name", "asset_type", "group", "distance", "level", "criticality",
                                         "reason", "columns", "domain", "owner_name", "dq_status", "classification"])
    if not result.empty:
        result["crit_rank"] = result["criticality"].map({c: i for i, c in enumerate(CRITICALITY_ORDER)})
        result = result.sort_values(["level", "crit_rank", "distance", "name"]).reset_index(drop=True)

    ea = repo.table("engagement_assets")
    eng = repo.table("audit_engagements")
    hit = ea[ea["asset_id"].isin(set(result["asset_id"]) | {asset_id})]
    engagements = (hit.groupby("engagement_id").agg(affected_assets=("asset_id", "nunique")).reset_index()
                   .merge(eng, on="engagement_id").sort_values("affected_assets", ascending=False))

    def count(mask) -> int:
        return int(mask.sum()) if len(result) else 0

    counts = {
        "total": len(result),
        "direct": count(result["level"] == "Direct"),
        "indirect": count(result["level"] == "Indirect"),
        "reports": count(result["asset_type"] == "BI Report"),
        "dashboards": count(result["asset_type"] == "Dashboard"),
        "applications": count(result["asset_type"] == "Analytics Application"),
        "datasets": count(result["asset_type"].isin(DATASET_TYPES)),
        "pipelines": count(result["group"] == "Pipeline"),
        "critical": count(result["criticality"] == "Critical"),
        "engagements": len(engagements),
    }
    return {"asset_id": asset_id, "column": column, "change": change, "assets": result, "counts": counts, "engagements": engagements}
