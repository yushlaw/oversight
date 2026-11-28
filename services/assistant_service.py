"""AI Data Assistant — engine interface and the built-in rule-based engine.

The UI only depends on `AssistantEngine.answer()`. The default engine is a
deterministic intent matcher over the local metadata repository: no language
model is called anywhere in this module. To connect a real model, implement
`AssistantEngine` (for example with tool calls that wrap the service functions
used below) and return it from `get_engine()`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from config import CONSUMER_TYPES
from services import audit_service as audit
from services import catalogue_service as cat
from services import governance_service as gov
from services import lineage_service as lin
from services import quality_service as dq
from services import repository as repo
from services import search_service
from services import usage_service as usage


@dataclass
class Item:
    title: str
    subtitle: str = ""
    target: str = ""
    badge: str = ""
    tone: str = "neutral"
    icon: str = "database"


@dataclass
class Answer:
    intent: str
    text: str
    items: list[Item] = field(default_factory=list)
    actions: list[tuple[str, str]] = field(default_factory=list)     # (label, router target)
    followups: list[str] = field(default_factory=list)
    code: str | None = None
    note: str | None = None


class AssistantEngine(Protocol):
    name: str
    is_llm: bool

    def answer(self, question: str, context: dict) -> Answer: ...


SUGGESTED_QUESTIONS = [
    "Find all datasets containing customer identification information",
    "Which reports depend on the customer master table?",
    "Which datasets have failed data quality checks?",
    "Show me all data assets used by the credit risk audit",
    "Where does FACT_SALES.CUSTOMER_ID originate?",
    "What downstream assets will be affected if CUSTOMER_MASTER changes?",
    "What happens if CUSTOMER_ID is renamed?",
    "Which datasets are not certified?",
]

_STOP = {"the", "a", "an", "table", "dataset", "data", "mart", "report", "dashboard", "of", "for", "in", "on", "to", "is", "are", "all", "me", "show",
         "which", "what", "this", "that", "if", "will", "be", "by", "used", "does", "do", "from", "and", "or", "with", "column", "audit"}


def _type_icon(asset_type: str) -> str:
    from config import ASSET_TYPES

    return ASSET_TYPES.get(asset_type, {}).get("icon", "database")


def _asset_item(a: dict, subtitle: str | None = None, badge: str = "", tone: str = "neutral") -> Item:
    return Item(a["name"], subtitle if subtitle is not None else f"{a['asset_type']} · {a['technical_name']}", f"asset:{a['asset_id']}", badge, tone, _type_icon(a["asset_type"]))


class RuleBasedEngine:
    """Intent matching over local metadata. Predictable, explainable, offline."""

    name = "Rule-based metadata engine"
    is_llm = False

    # ------------------------------------------------------------ entity resolution
    def _find_asset(self, q: str, context: dict) -> dict | None:
        ql = q.lower()
        best, best_len = None, 0
        for r in cat.asset_frame().to_dict("records"):
            for cand in (r["object_name"], r["name"], r["technical_name"]):
                if not isinstance(cand, str) or len(cand) < 4:
                    continue
                c = cand.lower()
                variants = {c, c.replace("_", " ")}
                if c.endswith(" table") or c.endswith(" mart"):
                    variants.add(c.rsplit(" ", 1)[0])
                for v in variants:
                    if len(v) > best_len and re.search(r"(?<![a-z0-9_])" + re.escape(v) + r"(?![a-z0-9_])", ql):
                        best, best_len = r, len(v)
        if best is not None:
            return cat.get_asset(best["asset_id"])
        if re.search(r"\bthis (table|dataset|asset|report|dashboard)\b", ql) and context.get("asset_id"):
            return cat.get_asset(context["asset_id"])
        return None

    def _find_column(self, q: str, asset: dict | None, context: dict) -> str | None:
        cols = repo.table("columns")
        m = re.search(r"\b([A-Za-z][A-Za-z0-9_]{2,})\.([A-Za-z][A-Za-z0-9_]{1,})\b", q)
        if m:
            obj, col = m.group(1).upper(), m.group(2).upper()
            f = cat.asset_frame()
            hit = f[f["object_name"].fillna("").str.upper() == obj]
            if len(hit) and f"{hit.iloc[0]['asset_id']}.{col}" in set(cols["column_id"]):
                return f"{hit.iloc[0]['asset_id']}.{col}"
        names = set(cols["name"])
        mentioned = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", q) if w.upper() in names and ("_" in w or w.isupper())]
        if mentioned:
            name = max(mentioned, key=len).upper()
            if asset is not None and f"{asset['asset_id']}.{name}" in set(cols["column_id"]):
                return f"{asset['asset_id']}.{name}"
            # prefer the most authoritative holder: a primary key, then the most popular dataset
            cands = cols[cols["name"] == name].copy()
            pop = cat.asset_frame().set_index("asset_id")["popularity_score"]
            group = cat.asset_frame().set_index("asset_id")["group"]
            cands["pop"] = cands["asset_id"].map(pop)
            cands["is_dataset"] = (cands["asset_id"].map(group) == "Dataset").astype(int)
            cands = cands.sort_values(["is_dataset", "is_primary_key", "pop"], ascending=False)
            return cands.iloc[0]["column_id"]
        if re.search(r"\bthis (particular )?column\b", q.lower()) and context.get("column_id"):
            return context["column_id"]
        return None

    def _find_engagement(self, q: str) -> dict | None:
        ql = q.lower()
        best, score = None, 0
        for e in audit.engagements().to_dict("records"):
            words = [w for w in re.findall(r"[a-z]+", e["name"].lower()) if w not in {"management", "operations", "and"}]
            hits = sum(1 for w in words if w in ql)
            if e["engagement_id"].lower() in ql:
                hits += 5
            if "aml" in ql and "laundering" in e["name"].lower():
                hits += 2
            if hits > score:
                best, score = e, hits
        return repo.record(best) if best is not None and score > 0 else None

    # ------------------------------------------------------------ intents
    def answer(self, question: str, context: dict) -> Answer:
        q = question.strip()
        ql = q.lower()
        if not q:
            return Answer("empty", "Ask a question about datasets, lineage, quality, ownership or audit usage.", followups=SUGGESTED_QUESTIONS[:4])
        asset = self._find_asset(q, context)
        column_id = self._find_column(q, asset, context)

        if re.search(r"\b(pii|personal|identif|sensitive|national id|privacy)", ql) and not re.search(r"\b(renam|drop|origin)", ql):
            return self._pii()
        if re.search(r"\b(rename|renamed|dropped|drop|removed|delete|changes|changed|change|affected|impact|break|retire)", ql):
            return self._impact(q, asset, column_id)
        if re.search(r"\b(originat|origin|come from|comes from|derived|source of|sourced|trace)", ql) and column_id:
            return self._origin(column_id)
        if re.search(r"\b(audit|engagement)\b", ql) and (eng := self._find_engagement(q)):
            return self._engagement(eng)
        if re.search(r"\b(fail|failing|failed|quality (issue|problem|check)|dq)", ql):
            return self._failing(asset)
        if re.search(r"\b(depend|consum|use[sd]?|read|built on|reports? (on|from)|downstream)\b", ql) and asset:
            return self._consumers(asset)
        if re.search(r"\b(upstream|lineage|feeds|come from|comes from|source)", ql) and asset:
            return self._upstream(asset)
        if re.search(r"\b(own|owner|steward|responsible|contact)", ql) and asset:
            return self._owner(asset)
        if re.search(r"\b(uncertified|not certified|certif|expired)", ql):
            return self._certification(ql)
        if re.search(r"\b(stale|broken|outdated|not refreshed)", ql):
            return self._stale()
        if re.search(r"\b(unused|redundant|decommission|nobody uses)", ql):
            return self._unused()
        if re.search(r"\b(popular|most used|most accessed|top (dataset|report|asset))", ql):
            return self._popular()
        if re.search(r"\b(define|definition|what is|what does|meaning)", ql):
            term = self._find_term(ql)
            if term:
                return self._term(term)
        if asset:
            return self._describe(asset)
        return self._fallback(q)

    def _pii(self) -> Answer:
        """Datasets holding personal data, plus those that carry only the customer identifier."""
        f = cat.asset_frame().set_index("asset_id")
        cols = repo.table("columns")
        cols = cols[cols["asset_id"].map(f["group"]) == "Dataset"]
        personal = cols[cols["is_pii"] == 1]
        identifier = cols[(cols["name"] == "CUSTOMER_ID") & ~cols["asset_id"].isin(set(personal["asset_id"]))]
        by_pop = lambda kv: -f.loc[kv[0], "popularity_score"]  # noqa: E731
        items = []
        for aid, grp in sorted(personal.groupby("asset_id"), key=by_pop):
            a = cat.get_asset(aid)
            items.append(_asset_item(a, "Personal data: " + ", ".join(grp["name"]), a["classification"], "critical" if a["classification"] == "Restricted" else "serious"))
        for aid, _ in sorted(identifier.groupby("asset_id"), key=by_pop):
            a = cat.get_asset(aid)
            items.append(_asset_item(a, "Customer identifier only: CUSTOMER_ID", "Identifier", "info"))
        return Answer("pii", f"{len(items)} datasets contain customer identification information. {personal['asset_id'].nunique()} hold personal data such as names, "
                             f"national IDs or account numbers ({len(personal)} columns flagged as PII); {identifier['asset_id'].nunique()} more carry only the customer identifier.",
                      items, [("Open classification register", "gov:classification")],
                      ["Which of these are used by the AML audit?", "Who owns the customer master table?", "Where does CUSTOMER_MASTER.NATIONAL_ID originate?"])

    def _consumers(self, a: dict) -> Answer:
        g = lin.graph()
        down = lin.hops(a["asset_id"], "down")
        cons = sorted((n for n in down if g.nodes[n]["type"] in CONSUMER_TYPES), key=lambda n: (down[n], cat.name_of(n)))
        items = []
        for n in cons:
            c = cat.get_asset(n)
            direct = a["asset_id"] in g.predecessors(n)
            items.append(_asset_item(c, f"{c['asset_type']} · {c['platform']} · owner {c['owner_name']}", "Direct" if direct else f"{down[n]} hops", "info" if direct else "neutral"))
        if not items:
            return Answer("consumers", f"No reports, dashboards or applications depend on {a['name']}.", actions=[("Open lineage", f"lineage:{a['asset_id']}")])
        direct = sum(1 for i in items if i.badge == "Direct")
        how = (f"{direct} read it directly, the rest through intermediate datasets" if 0 < direct < len(items)
               else ("all of them read it directly" if direct else "all of them through intermediate datasets"))
        return Answer("consumers", f"{len(items)} reports, dashboards and applications depend on {a['name']} — {how}.",
                      items, [("Open lineage", f"lineage:{a['asset_id']}"), ("Run impact analysis", f"impact:{a['asset_id']}")],
                      [f"What downstream assets will be affected if {a['object_name'] or a['name']} changes?", f"Who owns {a['name']}?"])

    def _failing(self, a: dict | None) -> Answer:
        r = dq.rules(asset_id=a["asset_id"] if a else None)
        failing = r[r["status"] == "Fail"]
        if a and failing.empty:
            warn = r[r["status"] == "Warning"]
            text = f"{a['name']} has no failing rules" + (f", but {len(warn)} rule{'s are' if len(warn) != 1 else ' is'} in warning." if len(warn) else f" — all {len(r)} rules pass.")
            return Answer("failing", text, [Item(x["name"], x["actual_result"], f"rule:{x['rule_id']}", "Warning", "warning", "shield-alert") for x in warn.to_dict("records")],
                          [("Open quality tab", f"asset:{a['asset_id']}:quality")])
        items = [Item(f"{x['asset_name']} — {x['name']}", x["actual_result"], f"rule:{x['rule_id']}", x["severity"], "critical" if x["severity"] in ("Critical", "High") else "warning", "shield-alert")
                 for x in failing.to_dict("records")]
        n_ds = failing["asset_id"].nunique()
        return Answer("failing", f"{n_ds} dataset{'s have' if n_ds != 1 else ' has'} failing data quality checks ({len(failing)} rules). Select a rule to see its sample exceptions.",
                      items, [("Browse failing datasets", "find:dqStatus=Failing")],
                      ["Which critical reports depend on unreliable data?", "Show me all data assets used by the credit risk audit"])

    def _engagement(self, e: dict) -> Answer:
        assets = audit.engagement_assets(e["engagement_id"])
        items = []
        for r in assets.to_dict("records"):
            r = repo.record(r)
            flag, tone = "", "neutral"
            if r["usage_role"] == "Required dataset":
                if r["dq_status"] == "Failing":
                    flag, tone = "Failing quality", "critical"
                elif r["certification_status"] != "Certified":
                    flag, tone = r["certification_status"], "warning"
                else:
                    flag, tone = "Certified", "good"
            items.append(Item(r["name"], f"{r['usage_role']} · {r['purpose']}", f"asset:{r['asset_id']}", flag, tone, _type_icon(r["asset_type"])))
        return Answer("engagement", f"{e['name']} ({e['engagement_id']}, {e['status'].lower()}, led by {e['lead_name']}) uses {e['dataset_count']} datasets and "
                                    f"{e['output_count']} reports or analytics processes. {e['failing_count']} of its datasets have failing quality rules.",
                      items, [("Open engagement", f"engagement:{e['engagement_id']}")],
                      ["Which datasets have failed data quality checks?", "Which datasets are not certified?"])

    def _origin(self, column_id: str) -> Answer:
        asset_id, col = column_id.split(".")
        a = cat.get_asset(asset_id)
        sources = lin.column_sources(column_id)
        if not sources:
            return Answer("origin", f"{cat.qualified(column_id)} has no documented upstream column — it is either captured at source or generated by its load job.",
                          actions=[("Open column lineage", f"column:{column_id}")])
        roots = lin.column_origin(column_id)
        items = []
        for root in roots:
            ra = cat.get_asset(root.split(".")[0])
            items.append(Item(cat.qualified(root), f"{ra['asset_type']} · {ra['technical_name']}", f"column:{root}", "Origin", "info", "columns"))
        first = sources[0]
        job = cat.get_asset(first["job_asset_id"])
        chain = " → ".join([cat.qualified(first["source_column_id"]), first["sql_expression"].split("\n")[0], cat.qualified(column_id)])
        text = (f"{cat.qualified(column_id)} originates from {len(roots)} source column{'s' if len(roots) != 1 else ''}. "
                f"Its last hop is {job['name']} ({first['transformation_type'].lower()}): {chain}")
        return Answer("origin", text, items, [("Open column lineage", f"column:{column_id}"), (f"Open {a['name']}", f"asset:{asset_id}")],
                      [f"What happens if {col} is renamed?"], code=first["sql_expression"])

    def _impact(self, q: str, a: dict | None, column_id: str | None) -> Answer:
        ql = q.lower()
        if column_id and (a is None or column_id.split(".")[0] == a["asset_id"] or re.search(r"\b(rename|renamed|drop|dropped|removed|column)", ql)):
            asset_id, col = column_id.split(".")
            change = "Drop column" if re.search(r"\b(drop|dropped|removed|delete)", ql) else "Rename column"
            res = lin.impact(asset_id, col, change)
            subject = cat.qualified(column_id)
            target = f"impactcol:{column_id}:{change}"
        elif a:
            res = lin.impact(a["asset_id"])
            subject, target = a["name"], f"impact:{a['asset_id']}"
        else:
            return Answer("impact", "Tell me which table or column you are thinking of changing — for example “What happens if CUSTOMER_ID is renamed?”",
                          followups=["What happens if CUSTOMER_ID is renamed?", "What downstream assets will be affected if GENERAL_LEDGER changes?"])
        c = res["counts"]
        items = [Item(r["name"], r["reason"], f"lineage:{r['asset_id']}", r["level"], "critical" if r["criticality"] == "Critical" else ("serious" if r["level"] == "Direct" else "neutral"), _type_icon(r["asset_type"]))
                 for r in res["assets"].head(14).to_dict("records")]
        verb = "would break" if column_id and res["column"] else "would affect"
        text = (f"Changing {subject} {verb} {c['total']} downstream assets: {c['pipelines']} transformations, {c['datasets']} datasets, {c['reports']} reports, "
                f"{c['dashboards']} dashboards and {c['applications']} analytics applications. {c['critical']} are business critical and "
                f"{c['engagements']} audit engagement{'s rely' if c['engagements'] != 1 else ' relies'} on them.")
        note = f"Showing the first {len(items)} of {c['total']}." if c["total"] > len(items) else None
        return Answer("impact", text, items, [("Open impact analysis", target)], ["Which reports depend on the customer master table?"], note=note)

    def _upstream(self, a: dict) -> Answer:
        ups = cat.assets_by_ids(a["upstream_ids"])
        pipes = cat.assets_by_ids(a["upstream_pipeline_ids"])
        if not ups and not pipes:
            return Answer("upstream", f"{a['name']} has no documented upstream — it is a system of record.", actions=[("Open lineage", f"lineage:{a['asset_id']}")])
        items = [_asset_item(p, f"{p['asset_type']} · {p['engine']} · {p['schedule']}", p["refresh_status"], "good" if p["refresh_status"] == "Succeeded" else "critical") for p in pipes]
        items += [_asset_item(u) for u in ups]
        systems = ", ".join(a["source_systems"]) or "none documented"
        return Answer("upstream", f"{a['name']} is built by {', '.join(p['name'] for p in pipes) or 'no registered pipeline'} from {len(ups)} upstream asset{'s' if len(ups) != 1 else ''}. "
                                  f"Tracing back to systems of record: {systems}.", items, [("Open lineage", f"lineage:{a['asset_id']}")],
                      [f"Which reports depend on {a['name']}?"])

    def _owner(self, a: dict) -> Answer:
        parts = [f"Business owner: {a['owner_name'] or 'unassigned'}" + (f" ({a['owner_department']})" if a["owner_name"] else ""),
                 f"data steward: {a['steward_name'] or 'unassigned'}", f"technical owner: {a['technical_owner_name'] or 'unassigned'}"]
        return Answer("owner", f"{a['name']} — " + "; ".join(parts) + ".", [_asset_item(a, f"{a['classification']} · {a['certification_status']}")],
                      [("Open governance tab", f"asset:{a['asset_id']}:governance")])

    def _certification(self, ql: str) -> Answer:
        reg = gov.certification_register()
        d = reg[reg["certification_status"] != "Certified"]
        if "expired" in ql:
            d = d[d["certification_status"] == "Certification Expired"]
        in_audit = audit.audit_asset_ids()
        items = [_asset_item(repo.record(r), f"{r['technical_name']}" + (" · used in audit analytics" if r["asset_id"] in in_audit else ""), r["certification_status"],
                             "critical" if r["certification_status"] == "Certification Expired" else "warning") for r in d.to_dict("records")]
        used = sum(1 for r in d["asset_id"] if r in in_audit)
        return Answer("certification", f"{len(d)} of {len(reg)} datasets are not currently certified; {used} of them are used by audit engagements.",
                      items, [("Open certification register", "gov:certification")], ["Which datasets have failed data quality checks?"])

    def _stale(self) -> Answer:
        f = cat.asset_frame()
        d = f[(f["is_stale"] == 1) | (f["refresh_status"].isin(["Failed", "Disabled"])) | f["has_broken_dependency"]]
        items = [_asset_item(repo.record(r), f"{r['asset_type']} · last refreshed {cat.rel_time(r['last_refresh_at'])}",
                             "Broken dependency" if r["has_broken_dependency"] else r["refresh_status"], "critical" if r["refresh_status"] == "Failed" or r["has_broken_dependency"] else "warning")
                 for r in d.to_dict("records")]
        return Answer("stale", f"{len(d)} assets are stale, failing or have a broken dependency.", items)

    def _unused(self) -> Answer:
        d = usage.unused(90)
        items = [_asset_item(repo.record(r), f"{int(r['recent_views'])} views in 90 days · {r['downstream_consumers']} downstream consumers", "Review", "warning") for r in d.to_dict("records")]
        return Answer("unused", f"{len(d)} assets look unused or potentially redundant based on the last 90 days of access.", items, [("Open Insights", "view:insights")])

    def _popular(self) -> Answer:
        d = usage.most_popular_datasets(90, 8)
        items = [Item(r["name"], f"{cat.compact(r['views'])} views in 90 days · {r['domain']}", f"asset:{r['asset_id']}", f"#{i}", "info", _type_icon(r["asset_type"])) for i, r in enumerate(d.to_dict("records"), 1)]
        return Answer("popular", "The most accessed datasets over the last 90 days:", items, [("Open Insights", "view:insights")])

    def _find_term(self, ql: str) -> dict | None:
        best, n = None, 0
        for t in gov.glossary().to_dict("records"):
            names = [t["term"].lower()] + [s.strip().lower() for s in t["synonyms"].split(";")]
            names += [re.sub(r"\s*\(.*?\)", "", t["term"].lower())]
            for name in names:
                if name and len(name) > n and re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", ql):
                    best, n = t, len(name)
        return repo.record(best) if best is not None else None

    def _term(self, t: dict) -> Answer:
        items = [_asset_item(a) for a in cat.assets_by_ids(t["dataset_ids"])]
        return Answer("glossary", f"{t['term']} ({t['status'].lower()}, owned by {t['owner_name']}): {t['definition']}", items, [("Open glossary term", f"term:{t['term_id']}")])

    def _describe(self, a: dict) -> Answer:
        bits = [a["description"], f"Owner: {a['owner_name'] or 'unassigned'}.", f"Classification: {a['classification']}."]
        if a["group"] == "Dataset":
            bits.append(f"Certification: {a['certification_status']}." + (f" Quality score {a['dq_score']:.1f}%." if a["dq_score"] is not None else ""))
        bits.append(f"{a['upstream_count']} upstream and {a['downstream_total']} downstream assets.")
        return Answer("describe", " ".join(bits), [_asset_item(a)], [("Open asset", f"asset:{a['asset_id']}"), ("Open lineage", f"lineage:{a['asset_id']}")],
                      [f"Which reports depend on {a['name']}?", f"Who owns {a['name']}?"])

    def _fallback(self, q: str) -> Answer:
        tokens = [w for w in re.findall(r"[A-Za-z0-9_]+", q.lower()) if w not in _STOP and len(w) > 2]
        results = search_service.search(" ".join(tokens[:3]), per_category=4) if tokens else {}
        items = [Item(r["title"], f"{category} · {r['sub']}", r["target"], "", "neutral", search_service.CATEGORY_ICONS[category])
                 for category, rows in results.items() for r in rows][:10]
        if items:
            return Answer("search", "I couldn't match that to a question I know how to answer, so here are the closest catalogue matches.",
                          items, [("See all search results", f"search:{' '.join(tokens[:3])}")], SUGGESTED_QUESTIONS[:3])
        return Answer("unknown", "I couldn't match that to anything in the catalogue. This assistant answers a fixed set of metadata questions — try one of these.",
                      followups=SUGGESTED_QUESTIONS[:5])


_ENGINE: AssistantEngine = RuleBasedEngine()


def get_engine() -> AssistantEngine:
    """Single integration point: return an LLM-backed engine here to replace the rules."""
    return _ENGINE


def ask(question: str, context: dict | None = None) -> Answer:
    return get_engine().answer(question, context or {})
