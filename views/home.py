"""Home — the workspace.

One screen for one data asset, sized to the window so nothing scrolls off:

    +-------------------------- dataset strip --------------------------+
    | Details    |                                       | Data Quality |
    |            |            Data lineage               |              |
    |------------|                                       |--------------|
    | Columns    |---------------------------------------| Impact       |
    |            | Usage | Top consumers | Activity      | Analysis     |
    +------------+---------------------------------------+--------------+

The lineage graph is the centre. Selecting a column traces it in the graph
and turns the impact card into a column-level analysis; "Show on lineage"
paints what a change would reach onto the graph. Assets are loaded here from
the search tool in the header, or from any asset link in the app.

Session state: `ws_asset`, `ws_column` ("asset.COLUMN" or None), and the
`ui_ws_*` values set from the HTML controls (overlay, change, tab).
"""
from __future__ import annotations

import streamlit as st

from components import lineage_graph, ui
from config import ASSET_TYPES, COLORS, DEFAULT_ASSET, DQ_DIMENSION_HELP, DQ_DIMENSIONS
from database import db
from services import catalogue_service as cat
from services import governance_service as gov
from services import lineage_service as lin
from services import quality_service as dq
from services import repository as repo
from services import usage_service as usage
from services import user_service
from views import columns_dialog

# (change sent to the impact engine, label on the control)
ASSET_CHANGES = [("Retire asset", "Retire"), ("Change schema", "Schema change"), ("Delay refresh", "Late refresh")]
COLUMN_CHANGES = [("Rename column", "Rename"), ("Drop column", "Drop"), ("Change data type", "Data type"), ("Change business logic", "Logic")]
_VERB = {
    "Rename column": "is renamed", "Drop column": "is dropped", "Change data type": "changes data type", "Change business logic": "changes its business logic",
    "Retire asset": "is retired", "Change schema": "changes schema", "Delay refresh": "is refreshed late",
}
_CHANGE_ICONS = {
    "Schema change": ("columns", "blue"), "Transformation logic": ("code", "violet"), "Ownership": ("users", "amber"),
    "Certification": ("badge-check", "green"), "Documentation": ("file-text", "slate"), "Data quality": ("shield-alert", "rose"),
    "Refresh": ("refresh", "serious"),
}
_RULE_ORDER = {"Fail": 0, "Warning": 1, "Pass": 2}
# Heights are shares of --ws-h, the room left under the header and the dataset strip (assets/styles.css).
_LINEAGE_HEIGHT = "calc(var(--ws-h) * .7 - 7px)"


@st.cache_data(show_spinner=False, max_entries=128)
def _impact(version: str, asset_id: str, column: str | None, change: str) -> dict:
    return lin.impact(asset_id, column, change)


def _card(key: str, title: str, icon: str, body: str, right: str = "", count: int | None = None) -> None:
    """A fixed-height card: the title stays put, the body scrolls."""
    n = f'<span class="ct-count">{count}</span>' if count is not None else ""
    head = "wsc-head has-seg" if 'class="seg' in right else "wsc-head"      # on a narrow card the switch stands in for the title
    with st.container(key=f"wsc_{key}"):
        ui.render(f'<div class="wsc"><div class="{head}"><div class="wsc-title">{ui.icon(icon)}<h3>{ui.e(title)}</h3>{n}</div>{right}</div>'
                  f'<div class="wsc-body">{body}</div></div>')


def _kv(items: list[tuple[str, str]]) -> str:
    return '<div class="ws-kv">' + "".join(f"<div><span>{ui.e(k)}</span><span>{v}</span></div>" for k, v in items if v) + "</div>"


def _note(text: str, icon: str = "info") -> str:
    return f'<div class="ws-note">{ui.icon(icon)}<span>{text}</span></div>'


# ---------------------------------------------------------------- dataset strip
def _strip(a: dict) -> str:
    meta = ASSET_TYPES[a["asset_type"]]
    fav = user_service.is_favorite(a["asset_id"])
    state = ui.refresh_badge(a["refresh_status"]) if a["refresh_status"] in ("Failed", "Stale", "Disabled") else ""
    where = " · ".join(x for x in (a["technical_name"], a["asset_type"], a["platform"], a["domain"]) if x)
    trend = ui.pct_delta(a["views_trend_pct"]) if a["views_trend_pct"] is not None else ""
    facts = [
        ("Owner", ui.person(a["owner_name"], None, "sm")),
        ("Updated", f'<b title="{ui.e(cat.fmt_datetime(a["updated_at"]))}">{ui.e(cat.rel_time(a["updated_at"]))}</b>'),
        ("Views · 6 months", f'<b>{ui.e(cat.compact(a["views_6m"]))}</b>{trend}'),
        ("Downstream", f'<b>{a["downstream_total"]}</b><span class="muted">asset{"" if a["downstream_total"] == 1 else "s"}</span>'),
    ]
    facts_html = "".join(f'<div class="ws-fact"><span>{ui.e(k)}</span><div>{v}</div></div>' for k, v in facts)
    return f"""
    <div class="ws-strip">
      {ui.tile(meta["icon"], meta["fg"], meta["bg"], "s44", "solid")}
      <div class="ws-id">
        <div class="ws-name"><h1 title="{ui.e(a["name"])}">{ui.e(a["name"])}</h1>{ui.cert_badge(a["certification_status"])}{ui.class_badge(a["classification"])}{state}</div>
        <div class="ws-tech" title="{ui.e(where)}">{ui.e(where)}</div>
      </div>
      <div class="ws-facts">{facts_html}</div>
      <div class="ws-actions">
        {ui.btn("", f"fav:{a['asset_id']}", "is-on" if fav else "", "star-filled" if fav else "star", title="Remove from favorites" if fav else "Add to favorites")}
        {ui.btn("Switch dataset", "view:catalogue", "", "search", title="Search and browse the catalogue (Ctrl+K)")}
        {ui.btn("Full details", f"detail:{a['asset_id']}", "primary", "arrow-right", title="Every attribute, history and comments")}
      </div>
    </div>"""


# ---------------------------------------------------------------- left: details, columns
def _details(a: dict) -> None:
    def who(name: str | None) -> str:
        return ui.e(name) if name else '<span style="color:var(--critical-ink)">Unassigned</span>'

    location = ".".join(x for x in (a["database_name"], a["schema_name"]) if x)
    refresh = ui.e(a["refresh_frequency"] or "")
    if a["last_refresh_at"] is not None:
        refresh += f' <span class="muted">· {ui.e(cat.rel_time(a["last_refresh_at"]))}</span>'
    volume = ""
    if a["row_count"]:
        volume = f'{ui.e(cat.compact(a["row_count"]))} rows <span class="muted">· {ui.e(cat.fmt_size(a["size_mb"]))}</span>'
    systems = ui.e(", ".join(a["source_systems"][:3]))
    if len(a["source_systems"]) > 3:
        rest = ", ".join(a["source_systems"][3:])
        systems += f' <span class="muted" title="{ui.e(rest)}">+{len(a["source_systems"]) - 3} more</span>'
    items = [
        ("Domain", ui.chip(a["domain"], "violet")),
        ("Location", f'<span class="mono">{ui.e(location).replace(".", ".<wbr>")}</span>' if location else ""),      # wrap at the dot, not mid-name
        ("Owner", who(a["owner_name"])),
        ("Steward", who(a["steward_name"]) if a["group"] == "Dataset" else ""),
        ("Technical owner", ui.e(a["technical_owner_name"] or "")),
        ("Classification", ui.class_badge(a["classification"])),
        ("Certification", ui.cert_badge(a["certification_status"])),
        ("Criticality", ui.crit_badge(a["criticality"])),
        ("Refresh", refresh),
        ("Volume", volume),
        ("Source systems", systems),
        ("Lineage record", ui.lineage_badge(a["lineage_status"])),
    ]
    extra = ""
    terms = gov.terms_for_asset(a["asset_id"])
    if terms:
        chips = "".join(ui.chip(t["term"], "violet", f"term:{t['term_id']}", "book") for t in terms)
        extra += f'<div class="section-label mt-12">Business glossary</div><div class="ws-chips">{chips}</div>'
    if a["tags"]:
        extra += f'<div class="section-label mt-12">Tags</div><div class="ws-chips">{ui.chips(a["tags"], 8)}</div>'
    if a["engagement_ids"]:
        links = "".join(f'<a class="chip amber"{ui.goto("engagement:" + i)} title="{ui.e(name)}">{ui.icon("clipboard")}<span class="truncate">{ui.e(name)}</span></a>'
                        for i, name in zip(a["engagement_ids"], a["engagements"]))
        extra += f'<div class="section-label mt-12">Used by audit engagements</div><div class="ws-chips">{links}</div>'
    body = f'<p class="ws-desc" title="{ui.e(a["description"])}">{ui.e(a["description"])}</p>' + _kv(items) + extra
    _card("details", "Details", "info", body, ui.link("All attributes", f"detail:{a['asset_id']}"))


def _columns(a: dict, column: str | None) -> None:
    """The asset's columns; for assets without a schema, its SQL or its neighbours."""
    cols = cat.columns_for(a["asset_id"])
    if len(cols):
        tracing = ""
        if column:
            stop = ui.btn("", f"col:{column}", "ghost sm", "x", title="Stop tracing")
            tracing = f'<div class="ws-trace">{ui.icon("lineage")}<span class="mono truncate" title="{ui.e(cat.qualified(column))}">{ui.e(cat.qualified(column))}</span>{stop}</div>'
        rows = []
        for c in cols.to_dict("records"):
            key = f'<i class="pk" title="Primary key">{ui.icon("key")}</i>' if c["is_primary_key"] else "<i></i>"
            pii = '<b title="Personal data">PII</b>' if c["is_pii"] else ""
            rows.append(f'<a class="ws-col {"is-on" if c["column_id"] == column else ""}"{ui.goto("col:" + c["column_id"])} title="{ui.e(c["description"])}">'
                        f'{key}<span class="mono">{ui.e(c["name"])}</span>{pii}<em>{ui.e(str(c["data_type"]).split("(")[0].lower())}</em></a>')
        sizes = ('<div class="wsc-sizes">' + ui.btn("", "set:ws_cols:large", "ghost sm", "expand", title="Larger view, with each column's profile")
                 + ui.btn("", "set:ws_cols:full", "ghost sm", "maximize", title="Full screen") + "</div>")
        _card("columns", "Columns", "columns", tracing + f'<div class="ws-cols">{"".join(rows)}</div>', sizes, len(cols))
    elif a["group"] == "Pipeline":
        facts = _kv([("Engine", ui.e(a["engine"] or "")), ("Schedule", ui.e(a["schedule"] or "")), ("Last run", ui.refresh_badge(a["refresh_status"]))])
        _card("columns", "Transformation logic", "code", facts + f'<div class="mt-8">{ui.code(a["sql_text"] or "No SQL recorded for this job.")}</div>')
    else:
        rel = cat.related_assets(a["asset_id"])
        blocks = ""
        for label, items in (("Reads from", rel["upstream"]), ("Feeds", rel["downstream"] + rel["consumers"])):
            if items:
                rows = [ui.asset_row(x, x["asset_type"], chevron=False) for x in items[:8]]
                blocks += f'<div class="section-label mt-8">{label} <span class="ct-count" style="letter-spacing:0">{len(items)}</span></div><div class="ws-rows">{ui.rowlist(rows)}</div>'
        body = blocks or ui.empty("Nothing connected", "No upstream or downstream assets are documented.", "unlink")
        _card("columns", "Connected assets", "link", body)


# ---------------------------------------------------------------- right: quality, impact
def _quality(a: dict) -> None:
    if a["dq_score"] is None and a["dq_rules_total"] == 0:
        # A report is judged by what it reads; a job or a source by the datasets built from it.
        reads = a["group"] == "Consumer"
        near = [x for x in cat.assets_by_ids(a["upstream_ids"] if reads else a["downstream_ids"]) if x["dq_score"] is not None]
        article = "an" if a["asset_type"][0] in "AEIO" else "a"
        body = _note(f"Quality rules are defined on datasets. {ui.e(a['name'])} is {article} {ui.e(a['asset_type'])}, so look at the data it "
                     + ("reads." if reads else "feeds."))
        if near:
            rows = [ui.asset_row(x, f"{x['dq_score']:.1f}% · {x['dq_rules_total']} rules", ui.dq_badge(x["dq_status"]), chevron=False) for x in near]
            label = "Quality of its inputs" if reads else "Quality of the datasets it feeds"
            body += f'<div class="section-label mt-12">{label}</div><div class="ws-rows">{ui.rowlist(rows)}</div>'
        _card("quality", "Data Quality", "shield-check", body, ui.badge("Not monitored", "neutral"))
        return
    fill = {"good": COLORS["good"], "warning": COLORS["warning"], "critical": COLORS["critical"]}[ui.score_tone(a["dq_score"])]
    ring = ui.ring(a["dq_score"], "{:.1f}<small>%</small>".format(a["dq_score"]), "", fill, "sm")
    failing = f'<b style="color:var(--critical-ink)">{a["dq_rules_failed"]} failing</b>' if a["dq_rules_failed"] else "none failing"
    warning = f' · <b style="color:var(--warning-ink)">{a["dq_rules_warning"]} warning</b>' if a["dq_rules_warning"] else ""
    issues = f'{a["open_issues"]} open issue{"" if a["open_issues"] == 1 else "s"}' if a["open_issues"] else "No open issues"
    summary = (f'<div class="ws-score">{ring}<div><div class="ink" style="font-weight:600">Overall quality score</div>'
               f'<div>{a["dq_rules_total"]} rules · {failing}{warning}</div><div class="muted">{issues}</div></div></div>')
    cells = []
    for d in DQ_DIMENSIONS:
        score = a[f"dq_{d.lower()}"]
        if score is None:
            continue
        cells.append(f'<div title="{ui.e(DQ_DIMENSION_HELP[d])}"><div class="row between"><span>{d}</span><b class="num">{score:.1f}%</b></div>'
                     f'{ui.meter((score - 90) * 10, ui.score_tone(score), thin=True)}</div>')
    rules = dq.rules(asset_id=a["asset_id"])
    rows = []
    for r in sorted((repo.record(x) for x in rules.to_dict("records")), key=lambda x: (_RULE_ORDER.get(x["status"], 3), x["name"])):
        scope = r["column_name"] or "whole dataset"
        rows.append(f'<div class="rl-row"{ui.goto("rule:" + r["rule_id"])} title="{ui.e(r["description"])}"><div class="rl-body"><div class="rl-title">{ui.e(r["name"])}</div>'
                    f'<div class="rl-sub">{ui.e(r["dimension"])} · <span class="mono">{ui.e(scope)}</span></div></div><div class="rl-meta">{ui.rule_badge(r["status"])}</div></div>')
    rules_html = ""
    if rows:
        rules_html = (f'<div class="section-label mt-12">Validation rules <span class="ct-count" style="letter-spacing:0">{len(rows)}</span></div>'
                      f'<div class="ws-rows">{ui.rowlist(rows)}</div>')
    _card("quality", "Data Quality", "shield-check", summary + f'<div class="ws-dims">{"".join(cells)}</div>' + rules_html, ui.dq_badge(a["dq_status"]))


def _impact_state(a: dict, column: str | None) -> dict:
    """What the impact card analyses: the traced column if there is one, otherwise the asset."""
    subject = cat.get_asset(column.partition(".")[0]) if column else a
    col_name = column.partition(".")[2] if column else None
    changes = COLUMN_CHANGES if col_name else ASSET_CHANGES
    change = ui.state("ws_change", changes[0][0])
    if change not in [c for c, _ in changes]:
        change = changes[0][0]
    name = subject["object_name"] or subject["name"]
    return {"asset": subject, "column": col_name, "changes": changes, "change": change, "label": f"{name}.{col_name}" if col_name else name,
            "result": _impact(db.data_version(), subject["asset_id"], col_name, change)}


def _impact_card(state: dict, overlay: bool) -> None:
    res, c = state["result"], state["result"]["counts"]
    question = f'<div class="ws-q">What if <b class="mono">{ui.e(state["label"])}</b> {_VERB[state["change"]]}?</div>'
    control = f'<div class="ws-seg">{ui.seg("ws_change", state["changes"], state["change"])}</div>'
    if c["total"] == 0:
        body = question + control + f'<div class="mt-12">{ui.callout("Nothing downstream depends on it. The change is safe to make.", "good")}</div>'
        _card("impact", "Impact Analysis", "target", body)
        return
    consumers = c["reports"] + c["dashboards"] + c["applications"]
    stats = "".join(f'<div class="{tone}" title="{tip}"><b>{value}</b><span>{label}</span></div>' for value, label, tone, tip in (
        (c["direct"], "Direct", "", "Assets one step away"), (c["indirect"], "Indirect", "", "Assets further downstream"),
        (consumers, "Reports", "", "Reports, dashboards and applications"),
        (c["engagements"], "Audits", "t-warning" if c["engagements"] else "", "Audit engagements relying on affected data"),
        (c["critical"], "Critical", "t-critical" if c["critical"] else "", "Business-critical assets affected")))
    rows = []
    assets = res["assets"]
    for r in (repo.record(x) for x in assets.head(40).to_dict("records")):
        direct = r["level"] == "Direct"
        rows.append(ui.asset_row(r, r["reason"], ui.badge(r["level"], "serious" if direct else "neutral"), chevron=False))
    more = f'<div class="muted" style="font-size:12px;padding:6px 0 0">+ {len(assets) - 40} more</div>' if len(assets) > 40 else ""
    engs = res["engagements"]
    eng_html = ""
    if len(engs):
        eng_rows = [ui.row(ui.e(e["name"]), f'{ui.e(e["engagement_id"])} · {e["affected_assets"]} affected asset{"" if e["affected_assets"] == 1 else "s"}',
                           ui.tone_tile("clipboard", "critical" if e["risk_rating"] == "High" else "amber", "s28"), target=f"engagement:{e['engagement_id']}")
                    for e in engs.to_dict("records")]
        eng_html = (f'<div class="section-label mt-12">Audit engagements relying on it <span class="ct-count" style="letter-spacing:0">{len(engs)}</span></div>'
                    f'<div class="ws-rows">{ui.rowlist(eng_rows)}</div>')
    body = (question + control + f'<div class="ws-stats">{stats}</div>'
            + f'<div class="section-label mt-12">Affected assets <span class="ct-count" style="letter-spacing:0">{c["total"]}</span></div>'
            + f'<div class="ws-rows">{ui.rowlist(rows)}</div>{more}{eng_html}')
    toggle = (ui.btn("On lineage", "set:ws_overlay:0", "primary sm", "check", title="Showing what the change reaches on the lineage graph — click to return to lineage")
              if overlay else ui.btn("Show on lineage", "set:ws_overlay:1", "soft sm", "target", title="Mark everything the change would reach on the lineage graph"))
    _card("impact", "Impact Analysis", "target", body, toggle)


# ---------------------------------------------------------------- centre: lineage, then usage / consumers / activity
def _lineage(a: dict, column: str | None, state: dict, overlay: bool) -> None:
    assets = state["result"]["assets"]
    if overlay and len(assets):
        origin = state["asset"]["asset_id"]
        badges = {}
        for r in assets.to_dict("records"):
            direct = r["level"] == "Direct"
            badges[r["asset_id"]] = {"label": r["level"], "tone": "critical" if direct and r["criticality"] == "Critical" else ("serious" if direct else "neutral")}
        lineage_graph.render(origin, key="ws_lineage", node_ids=lin.impact_nodes(origin, set(assets["asset_id"])), height=_LINEAGE_HEIGHT, direction="down", depth=99,
                             level="table", mode="impact", badges=badges, controls={"dir": False, "depth": False, "level": False}, flag="Change origin",
                             title=f"Impact · {state['label']} {_VERB[state['change']]}", compact=True)
        return
    settings = user_service.settings()
    depth = int(settings["lineage_default_depth"]) if str(settings["lineage_default_depth"]).isdigit() else 1
    lineage_graph.render(a["asset_id"], key="ws_lineage", height=_LINEAGE_HEIGHT, direction=settings["lineage_default_direction"], depth=depth, level="asset",
                         select_column=column, column_target="col:", title="Data Lineage", compact=True)


def _usage(a: dict) -> None:
    tot = usage.asset_totals(a["asset_id"], 182)
    weekly = usage.sparkline(a["asset_id"], 26)
    if not tot["views"]:
        _card("usage", "Usage & Trends", "bar-chart", ui.empty("No recorded use", "Nothing has read this asset in the last six months.", "bar-chart"))
        return
    delta = f'{ui.pct_delta(tot["delta_pct"])}<span class="muted">vs previous 6 months</span>' if tot["delta_pct"] is not None else ""
    spark = ui.sparkline(weekly, COLORS["primary"], 300, 58, "ws-spark", zero=True)
    caption = f"Views per week, last {len(weekly)} weeks · low {cat.compact(min(weekly))} · high {cat.compact(max(weekly))}" if weekly else ""
    body = (f'<div class="ws-big"><b>{ui.e(cat.compact(tot["views"]))}</b><span>views · 6 months</span></div><div class="ws-delta">{delta}</div>'
            f'{spark}<div class="ws-cap">{ui.e(caption)}</div>'
            + _kv([("Queries", ui.e(cat.compact(tot["queries"]))), ("Average daily users", str(tot["avg_daily_users"])),
                   ("Popularity score", f'{a["popularity_score"]:.0f} <span class="muted">of 100</span>')]))
    _card("usage", "Usage & Trends", "bar-chart", body, ui.link("Details", f"detail:{a['asset_id']}:usage"))


def _consumers(a: dict) -> None:
    consumers = a["top_consumers"][:6]
    if not consumers:
        _card("consumers", "Top Consumers", "award", ui.empty("No consumers recorded", "Nothing downstream reads this asset yet.", "users"))
        return
    top = max(consumers[0]["share"], 1)
    rows = []
    for i, c in enumerate(consumers, start=1):
        rows.append(f'<div class="bl-row" style="--label-w:46%"{ui.goto("asset:" + c["asset_id"] if c["asset_id"] else None)}>'
                    f'<div class="bl-label"><span class="rank {"n" if i > 3 else ""}">{i}</span><span class="truncate" title="{ui.e(c["name"])}">{ui.e(c["name"])}</span></div>'
                    f'{ui.meter(c["share"] / top * 100)}<div class="bl-val">{c["share"]:.1f}%</div></div>')
    _card("consumers", "Top Consumers", "award", f'<div class="barlist ws-bars">{"".join(rows)}</div>', '<span class="wsc-hint">Share of access</span>')


def _activity(a: dict) -> None:
    tab = ui.state("ws_tab", "activity")
    control = ui.seg("ws_tab", [("activity", "Activity"), ("related", "Related")], tab)
    if tab == "related":
        rel = cat.related_assets(a["asset_id"])
        pool = rel["upstream"] if a["group"] == "Consumer" else rel["consumers"] + rel["downstream"]
        rows = [ui.asset_row(x, x["asset_type"] + (" · " + x["platform"] if x.get("platform") and x["group"] == "Consumer" else ""), chevron=False) for x in pool[:12]]
        body = f'<div class="ws-rows">{ui.rowlist(rows)}</div>' if rows else ui.empty("Nothing related yet", "", "link")
    else:
        rows = []
        for h in cat.history_for(a["asset_id"]).head(12).to_dict("records"):
            icon_name, tone = _CHANGE_ICONS.get(h["change_type"], ("activity", "slate"))
            who = h["changed_by_name"] if isinstance(h["changed_by_name"], str) else "System"
            rows.append(ui.row(f'<span title="{ui.e(h["summary"])}">{ui.e(h["summary"])}</span>', f'{ui.e(h["change_type"])} · {ui.e(who)} · {ui.e(cat.rel_time(h["changed_at"]))}',
                               ui.tone_tile(icon_name, tone, "s28"), target=f"detail:{a['asset_id']}:history"))
        body = f'<div class="ws-rows">{ui.rowlist(rows)}</div>' if rows else ui.empty("No recorded changes", "", "history")
    _card("activity", "Recent Activity" if tab == "activity" else "Related Assets", "history" if tab == "activity" else "link", body, control)


# ---------------------------------------------------------------- page
def render() -> None:
    ss = st.session_state
    a = cat.get_asset(ss.get("ws_asset")) or cat.get_asset(DEFAULT_ASSET)
    ss.ws_asset = a["asset_id"]
    column = ss.get("ws_column")
    if column and not cat.get_asset(column.partition(".")[0]):
        column = ss.ws_column = None
    overlay = ui.state("ws_overlay", "0") == "1"
    state = _impact_state(a, column)

    with st.container(key="ws"):
        ui.render(_strip(a))
        left, centre, right = st.columns([1, 3.2, 1.12], gap="small")
        with left:
            _details(a)
            _columns(a, column)
        with centre:
            _lineage(a, column, state, overlay)
            usage_col, consumers_col, activity_col = st.columns(3, gap="small")
            with usage_col:
                _usage(a)
            with consumers_col:
                _consumers(a)
            with activity_col:
                _activity(a)
        with right:
            _quality(a)
            _impact_card(state, overlay)
    if ui.state("ws_cols") in columns_dialog.SIZES:      # the Columns card, expanded
        columns_dialog.show(a["asset_id"], ui.state("ws_cols"))
