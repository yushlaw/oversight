"""Builds the sample metadata repository.

    python -m database.seed            # create data/hub.db if it does not exist
    python -m database.seed --reset    # drop and rebuild it

The estate is deterministic (fixed random seed) and anchored to the day it is
generated; `database.db.rebase_time` keeps it current afterwards.
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__ in (None, ""):  # allow `python database/seed.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import DATA_DIR, DB_PATH, DQ_DIMENSIONS
from database import db, profiler
from database.sample import assets as A
from database.sample import governance as G
from database.sample import pipelines as P
from database.sample.columns import COLUMNS

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
CLASS_RANK = {"Public": 0, "Internal": 1, "Confidential": 2, "Highly Confidential": 3, "Restricted": 4}
CRIT_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
USAGE_DAYS = 365


class SeedError(RuntimeError):
    """Raised when the sample definitions are internally inconsistent."""


def _ts(now: datetime, hours_ago: float) -> str:
    return (now - timedelta(hours=hours_ago)).strftime(db.TS_FORMAT)


def _d(today: date, days_ago: float) -> str:
    return (today - timedelta(days=days_ago)).isoformat()


def _humanize(name: str) -> str:
    words = name.replace("_", " ").lower().split()
    fixes = {"id": "identifier", "cd": "code", "dt": "date", "ts": "timestamp", "amt": "amount", "nm": "name", "no": "number", "ccy": "currency"}
    text = " ".join(fixes.get(w, w) for w in words)
    return text[:1].upper() + text[1:]


def parse_columns(asset_id: str, block: str) -> list[dict]:
    out = []
    for ordinal, raw in enumerate([ln for ln in block.strip().splitlines() if ln.strip()], start=1):
        parts = [p.strip() for p in raw.split("|")]
        if len(parts) != 4:
            raise SeedError(f"Bad column line for {asset_id}: {raw!r}")
        name, dtype, flags, desc = parts
        flagset = set(flags.split())
        out.append({
            "column_id": f"{asset_id}.{name}", "asset_id": asset_id, "name": name, "ordinal": ordinal, "data_type": dtype,
            "description": desc or _humanize(name), "is_primary_key": int("pk" in flagset),
            "is_nullable": int("null" in flagset), "is_pii": int("pii" in flagset),
        })
    return out


def build_sql(job: dict, target: dict, tech_names: dict[str, str]) -> str:
    """Render the INSERT … SELECT a job runs for one target."""
    if target.get("sql"):
        return target["sql"]
    maps = target["maps"]
    width = min(max(len(expr) for _, expr, _, _ in maps), 64)
    cols = [col for col, _, _, _ in maps]
    col_lines, line = [], "    "
    for c in cols:
        piece = c + ", "
        if len(line) + len(piece) > 92:
            col_lines.append(line.rstrip())
            line = "    "
        line += piece
    col_lines.append(line.rstrip().rstrip(","))
    lines = [f"INSERT INTO {tech_names[target['asset']]} (", *col_lines, ")", "SELECT"]
    for i, (col, expr, _, _) in enumerate(maps):
        comma = "," if i < len(maps) - 1 else ""
        lines.append(f"    {expr:<{width}} AS {col}{comma}")
    lines.append(target["frm"])
    if target.get("where"):
        lines.append(f"WHERE {target['where']}")
    if target.get("tail"):
        lines.append(target["tail"])
    return "\n".join(lines) + ";"


def seed(reset: bool = False, quiet: bool = True) -> None:  # noqa: C901 - one linear build script
    if DB_PATH.exists():
        if not reset:
            if not quiet:
                print(f"{DB_PATH} already exists (use --reset to rebuild).")
            return
        DB_PATH.unlink()
    db.invalidate_meta()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    rng = random.Random(20261127)
    now = db.utcnow().replace(second=0)
    today = now.date()

    conn = db.connect()
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    def insert(table: str, rows: list[dict]) -> None:
        if not rows:
            return
        cols = list(rows[0].keys())
        conn.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [[r.get(c) for c in cols] for r in rows],
        )

    # ------------------------------------------------------------ people & domains
    insert("owners", [
        {"owner_id": oid, "name": name, "title": title, "department": dept,
         "email": f"{oid}@bank.example", "role": role}
        for oid, name, title, dept, role in A.OWNERS
    ])
    owner_ids = {o[0] for o in A.OWNERS}
    insert("domains", [{"domain_id": d, "name": n, "description": desc} for d, n, desc in A.DOMAINS])

    # ------------------------------------------------------------ assets
    asset_rows: dict[str, dict] = {}
    tags: dict[str, list[str]] = {}
    popularity: dict[str, tuple[float, float]] = {}   # asset -> (avg daily views, growth)

    def base(aid: str, **kw) -> dict:
        row = {
            "asset_id": aid, "name": None, "technical_name": None, "asset_type": None, "description": None, "platform": None,
            "database_name": None, "schema_name": None, "object_name": None, "source_system_id": None, "domain_id": None,
            "owner_id": None, "steward_id": None, "technical_owner_id": None, "classification": "Internal",
            "certification_status": "N/A", "certified_on": None, "certified_by": None, "certification_expires": None,
            "criticality": "Medium", "refresh_frequency": None, "created_at": None, "updated_at": None, "last_refresh_at": None,
            "refresh_status": "Succeeded", "is_stale": 0, "lineage_status": "Complete", "row_count": None, "size_mb": None,
            "engine": None, "schedule": None, "run_duration_sec": None, "sql_text": None,
        }
        row.update(kw)
        if aid in asset_rows:
            raise SeedError(f"Duplicate asset id {aid}")
        asset_rows[aid] = row
        return row

    systems = {s["id"]: s for s in A.SOURCE_SYSTEMS}
    for s in A.SOURCE_SYSTEMS:
        h = rng.randint(1, 10)
        base(s["id"], name=s["name"], technical_name=s["db"], asset_type="Source Database", description=s["desc"], platform=s["platform"],
             database_name=s["db"], domain_id=s["domain"], owner_id=s["owner"], technical_owner_id=s["tech"], classification=s["cls"],
             criticality=s["crit"], refresh_frequency="Real time", created_at=_ts(now, 24 * rng.randint(2200, 3400)),
             updated_at=_ts(now, h), last_refresh_at=_ts(now, h))
        tags[s["id"]] = ["System of Record", s["platform"].split()[0]]
        popularity[s["id"]] = (s["pop"], rng.uniform(-0.03, 0.06))

    for t in A.SOURCE_TABLES:
        s = systems[t["system"]]
        h = rng.randint(1, 10)
        base(t["id"], name=t["name"], technical_name=f"{s['db']}.{t['schema']}.{t['obj']}", asset_type="Source Table", description=t["desc"],
             platform=s["platform"], database_name=s["db"], schema_name=t["schema"], object_name=t["obj"], source_system_id=s["id"],
             domain_id=s["domain"], owner_id=s["owner"], technical_owner_id=s["tech"], classification=s["cls"], criticality=s["crit"],
             refresh_frequency="Real time", created_at=_ts(now, 24 * rng.randint(1800, 3000)), updated_at=_ts(now, h),
             last_refresh_at=_ts(now, h), row_count=t["rows"], size_mb=round(t["rows"] / 9000, 1))
        tags[t["id"]] = ["Source", s["name"]]
        popularity[t["id"]] = (t["pop"], rng.uniform(-0.04, 0.05))
    # The renamed source column is the root cause of the collateral incident.
    asset_rows["st_lms_collateral"]["updated_at"] = _ts(now, 150)

    dq_targets: dict[str, float] = {}
    for d in A.DATASETS:
        status, cert_days, approver, expires = d["cert"]
        stale = d.get("status") == "Stale"
        base(d["id"], name=d["name"], technical_name=f"{d['db']}.{d['schema']}.{d['obj']}", asset_type=d["type"], description=d["desc"],
             platform="Snowflake", database_name=d["db"], schema_name=d["schema"], object_name=d["obj"], domain_id=d["domain"],
             owner_id=d["owner"], steward_id=d["steward"], technical_owner_id=d["tech"], classification=d["cls"],
             certification_status=status, certified_on=_d(today, cert_days) if cert_days is not None else None,
             certified_by=approver if cert_days is not None else None,
             certification_expires=_d(today, -expires) if expires is not None else None,
             criticality=d["crit"], refresh_frequency=d["refresh"], created_at=_ts(now, 24 * d["created_d"]),
             updated_at=_ts(now, d["updated_h"]), last_refresh_at=_ts(now, d["refresh_h"]),
             refresh_status="Stale" if stale else "Succeeded", is_stale=int(stale), lineage_status=d.get("lineage", "Complete"),
             row_count=d["rows"], size_mb=d["size_mb"])
        tags[d["id"]] = d["tags"]
        popularity[d["id"]] = (d["pop"], d["growth"])
        if d["dq"] is not None:
            dq_targets[d["id"]] = d["dq"]

    for c in A.CONSUMERS:
        base(c["id"], name=c["name"], technical_name=c["tech"], asset_type=c["type"], description=c["desc"], platform=c["platform"],
             domain_id=c["domain"], owner_id=c["owner"], technical_owner_id="ana.ferreira", classification=c["cls"],
             criticality=c["crit"], refresh_frequency="Daily", created_at=_ts(now, 24 * rng.randint(240, 1300)),
             updated_at=_ts(now, c["updated_h"]), last_refresh_at=_ts(now, c["updated_h"]), lineage_status=c.get("lineage", "Complete"))
        tags[c["id"]] = [c["platform"].split(" · ")[0], c["type"]]
        popularity[c["id"]] = (c["pop"], c["growth"])

    # ------------------------------------------------------------ columns
    column_rows: list[dict] = []
    for aid, block in COLUMNS.items():
        if aid not in asset_rows:
            raise SeedError(f"Columns defined for unknown asset {aid}")
        cls = asset_rows[aid]["classification"]
        for col in parse_columns(aid, block):
            col["classification"] = max(cls, "Highly Confidential", key=CLASS_RANK.get) if col["is_pii"] else cls
            column_rows.append(col)
    column_ids = {c["column_id"] for c in column_rows}
    for aid, row in asset_rows.items():
        if row["asset_type"] in ("Source Table", "Warehouse Table", "Data Mart", "Target Table") and aid not in COLUMNS:
            raise SeedError(f"No columns defined for {aid}")

    # ------------------------------------------------------------ pipelines & lineage
    tech_names = {aid: r["technical_name"] for aid, r in asset_rows.items()}
    edges: dict[tuple[str, str], tuple[str, str | None]] = {}
    col_lineage: list[dict] = []
    job_refs: set[tuple[str, str, str]] = set()

    def add_edge(src: str, tgt: str) -> None:
        for end in (src, tgt):
            if end not in asset_rows:
                raise SeedError(f"Lineage edge references unknown asset {end}")
        edges.setdefault((src, tgt), P.EDGE_STATUS.get((src, tgt), ("active", None)))

    for t in A.SOURCE_TABLES:
        add_edge(t["system"], t["id"])

    for job in P.JOBS:
        outputs = [t["asset"] for t in job["targets"]]
        out_rows = [asset_rows[o] for o in outputs]
        status = job.get("status", "Succeeded")
        # A pipeline inherits sensitivity and criticality from what it produces.
        base(job["id"], name=job["name"], technical_name=job["tech"], asset_type=job["type"], description=job["desc"], platform=job["engine"],
             domain_id=job["domain"], owner_id=out_rows[0]["owner_id"], technical_owner_id=job["owner"],
             classification=max((r["classification"] for r in out_rows), key=CLASS_RANK.get),
             criticality=max((r["criticality"] for r in out_rows), key=CRIT_RANK.get),
             refresh_frequency=job["schedule"], created_at=min(r["created_at"] for r in out_rows),
             updated_at=_ts(now, job["run_h"]), last_refresh_at=_ts(now, job["run_h"]), refresh_status=status,
             is_stale=int(status == "Disabled"), lineage_status=job.get("lineage", "Complete"), engine=job["engine"],
             schedule=job["schedule"], run_duration_sec=job["duration"],
             sql_text="\n\n".join(build_sql(job, target, tech_names) for target in job["targets"]))
        tags[job["id"]] = [job["engine"].split(" + ")[0], "Scheduled" if status == "Succeeded" else status]
        popularity[job["id"]] = (rng.uniform(4, 22), rng.uniform(-0.05, 0.1))
        for target in job["targets"]:
            tgt = target["asset"]
            join_text = "\nAND ".join(target.get("joins") or []) or None
            target_cols = {c["name"] for c in column_rows if c["asset_id"] == tgt}
            mapped = set()
            for col, expr, sources, kind in target["maps"]:
                if f"{tgt}.{col}" not in column_ids:
                    raise SeedError(f"{job['id']}: target column {tgt}.{col} is not defined")
                mapped.add(col)
                for src in sources:
                    if src not in column_ids:
                        raise SeedError(f"{job['id']}: source column {src} is not defined")
                    col_lineage.append({
                        "source_column_id": src, "target_column_id": f"{tgt}.{col}", "job_asset_id": job["id"],
                        "transformation_type": kind, "sql_expression": expr, "join_condition": join_text,
                        "filter_condition": target.get("where"),
                    })
                    add_edge(src.split(".")[0], job["id"])
            if target_cols - mapped and not target.get("partial"):
                raise SeedError(f"{job['id']}: unmapped target columns on {tgt}: {sorted(target_cols - mapped)}")
            for ref, usage in target.get("refs") or []:
                if ref not in column_ids:
                    raise SeedError(f"{job['id']}: referenced column {ref} is not defined")
                job_refs.add((job["id"], ref, usage))
                add_edge(ref.split(".")[0], job["id"])
            add_edge(job["id"], tgt)

    for c in A.CONSUMERS:
        for src in c["inputs"]:
            add_edge(src, c["id"])

    for (src, tgt) in P.EDGE_STATUS:
        if (src, tgt) not in edges:
            raise SeedError(f"EDGE_STATUS references a non-existent edge {src} -> {tgt}")

    for r in asset_rows.values():
        for fk in ("owner_id", "steward_id", "technical_owner_id", "certified_by"):
            if r[fk] is not None and r[fk] not in owner_ids:
                raise SeedError(f"{r['asset_id']}: unknown {fk} {r[fk]}")

    insert("assets", list(asset_rows.values()))
    insert("asset_tags", [{"asset_id": a, "tag": t, "position": i} for a, ts in tags.items() for i, t in enumerate(dict.fromkeys(ts))])
    insert("columns", column_rows)
    insert("column_profiles", [profiler.profile(c, asset_rows[c["asset_id"]]["row_count"] or 0, today) for c in column_rows])
    insert("lineage_edges", [{"source_asset_id": s, "target_asset_id": t, "status": st, "note": note} for (s, t), (st, note) in edges.items()])
    insert("column_lineage", col_lineage)
    insert("job_column_refs", [{"job_asset_id": j, "column_id": c, "usage": u} for j, c, u in sorted(job_refs)])

    # Job failure notes are surfaced through history (see below) and node metadata.
    failure_notes = {j["id"]: j["failure"] for j in P.JOBS if j.get("failure")}

    # adjacency for traversals used further down
    down: dict[str, list[str]] = defaultdict(list)
    for (s, t) in edges:
        down[s].append(t)

    def descendants(start: str) -> dict[str, int]:
        """Reachable assets with their distance in data-asset hops (pipelines are free)."""
        dist, frontier = {}, [(start, 0)]
        while frontier:
            node, d = frontier.pop(0)
            for nxt in down[node]:
                step = 0 if asset_rows[nxt]["asset_type"] in ("ETL Process", "Transformation Job") else 1
                nd = d + step
                if nxt not in dist or nd < dist[nxt]:
                    dist[nxt] = nd
                    frontier.append((nxt, nd))
        return dist

    # ------------------------------------------------------------ data quality
    rule_rows, exc_rows = [], []
    for r in G.DQ_RULES:
        if r["asset"] not in asset_rows:
            raise SeedError(f"{r['id']}: unknown asset {r['asset']}")
        if r["column"] and f"{r['asset']}.{r['column']}" not in column_ids:
            raise SeedError(f"{r['id']}: unknown column {r['asset']}.{r['column']}")
        executed = asset_rows[r["asset"]]["last_refresh_at"] if r["status"] == "Pass" else _ts(now, rng.uniform(1.5, 7))
        rule_rows.append({
            "rule_id": r["id"], "name": r["name"], "asset_id": r["asset"], "column_name": r["column"], "dimension": r["dim"],
            "description": r["desc"], "expected_condition": r["expected"], "actual_result": r["actual"], "status": r["status"],
            "severity": r["sev"], "pass_rate": r["rate"], "threshold": r["threshold"], "records_checked": r["checked"],
            "records_failed": r["failed"], "last_executed": executed, "owner_id": r["owner"], "check_sql": r["sql"],
        })
        for i, (key, observed, expected) in enumerate(r.get("exceptions", [])):
            exc_rows.append({"rule_id": r["id"], "record_key": key, "observed_value": observed, "expected_value": expected,
                             "detected_at": _ts(now, 2 + i * 0.4)})
    insert("dq_rules", rule_rows)
    insert("dq_exceptions", exc_rows)
    insert("dq_issues", [{
        "issue_id": i["id"], "rule_id": i["rule"], "asset_id": i["asset"], "title": i["title"], "description": i["desc"],
        "severity": i["sev"], "status": i["status"], "opened_at": _ts(now, i["opened_h"]),
        "resolved_at": _ts(now, i["resolved_h"]) if i.get("resolved_h") else None, "assignee_id": i["assignee"],
        "resolution": i.get("resolution"),
    } for i in G.DQ_ISSUES])

    # dimension scores: pinned dimensions keep their value, the rest are spread
    # so the mean of the six lands exactly on the dataset's target score.
    score_rows, history_rows = [], []
    months = []
    cursor = today.replace(day=1)
    for _ in range(12):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    months.reverse()   # oldest .. current
    hist: dict[tuple[str, str], list[float]] = {}
    for aid, target in dq_targets.items():
        pinned = dict(G.DQ_SCORE_OVERRIDES.get(aid, {}))
        free = [d for d in DQ_DIMENSIONS if d not in pinned]
        scores = dict(pinned)
        if free:
            need = (target * len(DQ_DIMENSIONS) - sum(pinned.values())) / len(free)
            noise = [rng.uniform(-0.45, 0.45) for _ in free]
            mean_noise = sum(noise) / len(noise)
            vals = [need + n - mean_noise for n in noise]
            top = max(vals)
            if top > 99.98:                           # squeeze the spread so nothing exceeds 100; the mean is unchanged
                squeeze = (99.98 - need) / (top - need) if need < 99.98 else 0.0
                vals = [need + (v - need) * squeeze for v in vals]
            for d_, v in zip(free, vals):
                scores[d_] = round(min(v, 100.0), 2)
        for d_ in DQ_DIMENSIONS:
            score_rows.append({"asset_id": aid, "dimension": d_, "score": scores[d_]})
            current = scores[d_]
            healthy = rng.uniform(98.4, 99.5) if d_ in pinned and current < 97.5 else current
            drift = rng.uniform(0.25, 1.3)
            series = []
            for i in range(12):
                v = healthy - drift * ((11 - i) / 11) ** 1.4 + rng.uniform(-0.12, 0.12)
                series.append(round(min(v, 99.99), 2))
            series[-1] = current
            if aid == "kyc_customer" and d_ == "Completeness":
                series[-2] = round((healthy + current) / 2 - 1.2, 2)   # the migration issue is older than a month
            hist[(aid, d_)] = series
    for aid in dq_targets:
        overall = [round(sum(hist[(aid, d_)][i] for d_ in DQ_DIMENSIONS) / len(DQ_DIMENSIONS), 2) for i in range(12)]
        hist[(aid, "Overall")] = overall
    for dim in DQ_DIMENSIONS + ["Overall"]:
        hist[("*", dim)] = [round(sum(hist[(aid, dim)][i] for aid in dq_targets) / len(dq_targets), 2) for i in range(12)]
    for (aid, dim), series in hist.items():
        for i, v in enumerate(series):
            history_rows.append({"asset_id": aid, "period": months[i].isoformat(), "dimension": dim, "score": v})
    insert("dq_scores", score_rows)
    insert("dq_history", history_rows)

    # ------------------------------------------------------------ glossary
    term_rows, link_rows = [], []
    for g in G.GLOSSARY:
        term_rows.append({"term_id": g["id"], "term": g["term"], "definition": g["definition"], "domain_id": g["domain"],
                          "synonyms": "; ".join(g["synonyms"]), "owner_id": g["owner"], "status": g["status"],
                          "approved_on": _d(today, g["approved_d"]) if g["approved_d"] else None})
        seen_assets = set()
        for link in g["links"]:
            if link not in column_ids:
                raise SeedError(f"Glossary {g['id']}: unknown column {link}")
            aid, col = link.split(".")
            link_rows.append({"term_id": g["id"], "asset_id": aid, "column_name": col})
            if aid not in seen_assets:
                seen_assets.add(aid)
                link_rows.append({"term_id": g["id"], "asset_id": aid, "column_name": ""})
    insert("glossary_terms", term_rows)
    insert("glossary_links", link_rows)

    # ------------------------------------------------------------ audit
    eng_rows, ea_rows = [], []
    for e in G.ENGAGEMENTS:
        eng_rows.append({"engagement_id": e["id"], "name": e["name"], "objective": e["objective"], "status": e["status"],
                         "risk_rating": e["risk"], "lead_id": e["lead"], "domain_id": e["domain"],
                         "start_date": _d(today, -e["start_d"]), "end_date": _d(today, -e["end_d"]), "progress": e["progress"]})
        for aid, role, purpose in e["assets"]:
            if aid not in asset_rows:
                raise SeedError(f"{e['id']}: unknown asset {aid}")
            ea_rows.append({"engagement_id": e["id"], "asset_id": aid, "usage_role": role, "purpose": purpose})
    insert("audit_engagements", eng_rows)
    insert("engagement_assets", ea_rows)
    ev_rows = []
    for n, (eng, aid, etype, status, by, days) in enumerate(G.EVIDENCE, start=1):
        if etype not in G.EVIDENCE_TYPES or aid not in asset_rows:
            raise SeedError(f"Bad evidence row {eng}/{aid}/{etype}")
        ev_rows.append({"evidence_id": f"EV-{today.year}-{400 + n:04d}", "engagement_id": eng, "asset_id": aid, "evidence_type": etype,
                        "title": f"{etype} — {asset_rows[aid]['object_name'] or asset_rows[aid]['name']}", "status": status,
                        "provided_by": by, "evidence_date": _d(today, days)})
    insert("audit_evidence", ev_rows)

    # ------------------------------------------------------------ usage
    usage_rows = []
    half = USAGE_DAYS // 2   # 182
    for aid, (pop, growth) in popularity.items():
        row = asset_rows[aid]
        machine = row["asset_type"] in ("Analytics Application", "ETL Process", "Transformation Job", "Source Database")
        unused = aid == "customer_segment_legacy"
        shape = []
        for i in range(USAGE_DAYS):                        # i = 0 is the oldest day
            day = today - timedelta(days=USAGE_DAYS - 1 - i)
            wd = day.weekday()
            weekday = 1.0 if machine else (0.32 if wd >= 5 else (1.08 if wd in (1, 2) else 1.0))
            month_end = 1.22 if (row["domain_id"] == "finance" and not machine and day.day >= 26) else 1.0
            pos = i / (USAGE_DAYS - 1)
            trend = 1.0 + growth * (pos - 0.75) * 1.6      # centred on the middle of the recent half
            shape.append(max(trend, 0.02) * weekday * month_end * rng.uniform(0.86, 1.14))
        recent_target = pop * half
        prior_target = recent_target / (1 + growth) if growth > -0.99 else recent_target
        k_prior = prior_target / sum(shape[: USAGE_DAYS - half])
        k_recent = recent_target / sum(shape[USAGE_DAYS - half:])
        for i in range(USAGE_DAYS):
            day = today - timedelta(days=USAGE_DAYS - 1 - i)
            views = shape[i] * (k_recent if i >= USAGE_DAYS - half else k_prior)
            if unused:
                views = 0 if i >= USAGE_DAYS - 128 else views * 6 * (1 - i / (USAGE_DAYS - 128))
            views = int(round(views))
            q_factor = 9.5 if machine else (3.1 if row["asset_type"] in ("Warehouse Table", "Data Mart", "Target Table", "Source Table") else 1.3)
            users = 0 if views == 0 else max(1, int(round((views ** 0.72) * (0.5 if machine else 1.25) * rng.uniform(0.9, 1.1))))
            usage_rows.append((aid, day.isoformat(), views, int(round(views * q_factor * rng.uniform(0.9, 1.1))), users))
    conn.executemany("INSERT INTO usage_daily (asset_id, usage_date, views, queries, unique_users) VALUES (?,?,?,?,?)", usage_rows)

    consumer_rows = []
    consumer_types = ("BI Report", "Dashboard", "Analytics Application")
    for aid, row in asset_rows.items():
        if row["asset_type"] not in ("Warehouse Table", "Data Mart", "Target Table"):
            continue
        if aid in A.CONSUMER_SHARE_OVERRIDES:
            for cid, share in A.CONSUMER_SHARE_OVERRIDES[aid]:
                consumer_rows.append({"asset_id": aid, "consumer_name": asset_rows[cid]["name"], "consumer_type": asset_rows[cid]["asset_type"],
                                      "consumer_asset_id": cid, "share_pct": share})
            continue
        weights = []
        for cid, dist in descendants(aid).items():
            if asset_rows[cid]["asset_type"] in consumer_types:
                weights.append((asset_rows[cid]["name"], asset_rows[cid]["asset_type"], cid, popularity[cid][0] / (max(dist, 1) ** 1.6)))
        weights.sort(key=lambda w: -w[3])
        weights = weights[:5]
        pop = popularity[aid][0]
        dept = next((o[3] for o in A.OWNERS if o[0] == row["owner_id"]), "Data Platform")
        weights.append((f"Ad-hoc SQL · {dept}", "Ad-hoc SQL", None, max(pop * 0.22, 4)))
        if any(aid == a for e in G.ENGAGEMENTS for a, _, _ in e["assets"]):
            weights.append(("Ad-hoc SQL · Internal Audit Analytics", "Ad-hoc SQL", None, max(pop * 0.09, 3)))
        total = sum(w[3] for w in weights)
        shares = [round(w[3] / total * 100, 1) for w in weights]
        shares[0] = round(shares[0] + (100 - sum(shares)), 1)
        for (name, ctype, cid, _), share in zip(weights, shares):
            consumer_rows.append({"asset_id": aid, "consumer_name": name, "consumer_type": ctype, "consumer_asset_id": cid, "share_pct": share})
    insert("usage_consumers", consumer_rows)
    insert("usage_applications", [{"application": a, "category": c, "queries_30d": q, "users_30d": u, "trend_pct": t}
                                  for a, c, q, u, t in A.USAGE_APPLICATIONS])

    # ------------------------------------------------------------ activity
    hist_rows = []
    for aid, ctype, hours, by, summary, detail in G.HISTORY:
        if aid not in asset_rows:
            raise SeedError(f"History references unknown asset {aid}")
        hist_rows.append({"asset_id": aid, "change_type": ctype, "summary": summary, "detail": detail, "changed_by": by, "changed_at": _ts(now, hours)})
    documented = {h[0] for h in G.HISTORY}
    for aid, row in asset_rows.items():   # every asset has at least its registration event
        hist_rows.append({"asset_id": aid, "change_type": "Documentation", "summary": "Asset registered in the catalogue",
                          "detail": "Initial metadata harvested from the platform and reviewed by the technical owner.",
                          "changed_by": row["technical_owner_id"] or "david.kim", "changed_at": row["created_at"]})
        if aid in failure_notes and aid not in documented:
            hist_rows.append({"asset_id": aid, "change_type": "Refresh", "summary": "Run did not complete", "detail": failure_notes[aid],
                              "changed_by": row["technical_owner_id"], "changed_at": row["last_refresh_at"]})
    insert("asset_history", hist_rows)
    insert("comments", [{"asset_id": a, "author_id": by, "body": body, "created_at": _ts(now, h), "is_sample": 1} for a, by, h, body in G.COMMENTS])
    insert("notifications", [{"title": t, "body": b, "severity": sev, "target": target, "created_at": _ts(now, h), "is_read": read}
                             for h, sev, t, b, target, read in G.NOTIFICATIONS])
    insert("user_favorites", [{"asset_id": a, "added_at": _ts(now, 24 * (i + 2))} for i, a in enumerate(G.FAVORITES)])
    insert("user_recent", [{"asset_id": a, "accessed_at": _ts(now, h)} for a, h in G.RECENT])

    insert("meta", [
        {"key": "schema_version", "value": db.SCHEMA_VERSION},
        {"key": "seeded_at", "value": now.strftime(db.TS_FORMAT)},
        {"key": "anchor_date", "value": today.isoformat()},
        {"key": "job_failures", "value": "\n".join(f"{k}\t{v}" for k, v in failure_notes.items())},
    ])
    conn.commit()
    conn.close()
    db.invalidate_meta()

    if not quiet:
        counts = {t: db.read_value(f"SELECT COUNT(*) FROM {t}") for t in
                  ("assets", "columns", "lineage_edges", "column_lineage", "dq_rules", "dq_issues", "glossary_terms",
                   "audit_engagements", "audit_evidence", "usage_daily", "asset_history", "comments")}
        print(f"Seeded {DB_PATH}")
        for t, n in counts.items():
            print(f"  {t:<20}{n:>8,}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the Data Intelligence Hub sample repository.")
    parser.add_argument("--reset", action="store_true", help="drop and rebuild the database")
    args = parser.parse_args()
    seed(reset=args.reset, quiet=False)


if __name__ == "__main__":
    main()
