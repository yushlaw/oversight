"""Dataset detail — everything known about one data asset.

The whole page is rendered from a single row of
`catalogue_service.dataset_page_frame(asset_id)`; the tabs add detail tables
(columns, rules, history, comments) keyed by the same asset.
"""
from __future__ import annotations

import streamlit as st

from components import charts, lineage_graph, ui
from config import ASSET_TYPES, CERTIFICATIONS, CLASSIFICATIONS, COLORS, DQ_DIMENSIONS, DQ_DIMENSION_HELP
from services import audit_service as audit
from services import catalogue_service as cat
from services import governance_service as gov
from services import lineage_service as lin
from services import quality_service as dq
from services import repository as repo
from services import usage_service as usage
from services import user_service

_CHANGE_ICONS = {
    "Schema change": ("columns", "blue"), "Transformation logic": ("code", "violet"), "Ownership": ("users", "amber"),
    "Certification": ("badge-check", "green"), "Documentation": ("file-text", "slate"), "Data quality": ("shield-alert", "rose"),
    "Refresh": ("refresh", "serious"),
}
_TREND_RANGES = {"3M": 91, "6M": 182, "12M": 364}


# ---------------------------------------------------------------- header
def _hero(a: dict) -> str:
    meta = ASSET_TYPES[a["asset_type"]]
    fav = user_service.is_favorite(a["asset_id"])
    trend = ui.pct_delta(a["views_trend_pct"]) if a["views_trend_pct"] is not None else ""
    updated = cat.fmt_datetime(a["updated_at"])
    date_part, _, time_part = updated.partition(", ")
    year_time = time_part.split(", ")
    tags = ui.chips(a["tags"], 4, "", "blue") if a["tags"] else ""
    state = ""
    if a["refresh_status"] in ("Failed", "Stale", "Disabled"):
        state = ui.refresh_badge(a["refresh_status"])
    return f"""
    <div class="hero">
      <div class="hero-main">
        {ui.tile(meta["icon"], meta["fg"], meta["bg"], "s72", "solid")}
        <div style="min-width:0">
          <div class="row gap-8 wrap"><h1>{ui.e(a["name"])}</h1>{ui.cert_badge(a["certification_status"], lg=True)}{state}</div>
          <div class="hero-tech">{ui.e(a["technical_name"])} · {ui.e(a["asset_type"])}{" · " + ui.e(a["platform"]) if a["platform"] else ""}</div>
          <div class="hero-desc">{ui.e(a["description"])}</div>
          <div class="hero-tags">{tags}</div>
        </div>
      </div>
      <div class="hero-fact"><span class="hf-label">Owner</span>{ui.person(a["owner_name"], a["owner_department"], "lg")}</div>
      <div class="hero-fact"><span class="hf-label">Last updated</span>
        <div class="row gap-8">{ui.icon("calendar", 20, color="var(--muted)")}<div><div class="hf-big" style="font-size:15px">{ui.e(date_part + ", " + year_time[0])}</div>
        <div class="hf-sub">{ui.e(year_time[1] if len(year_time) > 1 else "")} · {ui.e(cat.rel_time(a["updated_at"]))}</div></div></div></div>
      <div class="hero-fact"><span class="hf-label">Popularity</span>
        <div class="row gap-8">{ui.icon("bar-chart", 20, color="var(--primary)")}<div><div class="hf-big">{ui.e(cat.compact(a["views_6m"]))}</div>
        <div class="hf-sub">views · 6 months {trend}</div></div></div></div>
      <div class="hero-actions">
        {ui.btn("Open in workspace", f"asset:{a['asset_id']}", "primary", "lineage")}
        {ui.btn("Impact analysis", f"impact:{a['asset_id']}", "", "target")}
        {ui.btn("Favorited" if fav else "Add to favorites", f"fav:{a['asset_id']}", "is-on" if fav else "", "star-filled" if fav else "star")}
      </div>
    </div>"""


def _tab_bar(a: dict, active: str) -> str:
    n_rules = a["dq_rules_total"]
    options = [
        ("overview", "Overview", "grid"), ("lineage", "Lineage", "lineage"), ("columns", "Columns", "columns", a["column_count"] or None),
        ("quality", "Data Quality", "shield-check", n_rules or None), ("usage", "Usage", "bar-chart"), ("related", "Related Assets", "link"),
        ("governance", "Governance", "landmark"), ("history", "History", "history"), ("comments", "Comments", "message", cat.comment_count(a["asset_id"])),
    ]
    return ui.tabs(options, active, "tab:")


# ---------------------------------------------------------------- shared blocks
def _quality_block(a: dict, link: bool = True) -> str:
    if a["dq_score"] is None:
        return ui.empty("Not monitored", "No data quality rules are registered for this asset type.", "shield-check")
    dims = "".join(
        f'<div class="dq-dim">{ui.icon("check-circle" if a[f"dq_{d.lower()}"] >= 98 else "alert", color="var(--good)" if a[f"dq_{d.lower()}"] >= 98 else ("var(--warning)" if a[f"dq_{d.lower()}"] >= 95 else "var(--critical)"))}'
        f'<span class="n" title="{ui.e(DQ_DIMENSION_HELP[d])}">{d}</span><span class="v">{a[f"dq_{d.lower()}"]:.1f}%</span></div>' for d in DQ_DIMENSIONS)
    fill = {"good": COLORS["good"], "warning": COLORS["warning"], "critical": COLORS["critical"]}[ui.score_tone(a["dq_score"])]
    more = f'<div class="mt-12">{ui.link("View quality details", "tab:quality")}</div>' if link else ""
    ring = ui.ring(a["dq_score"], "{:.1f}<small>%</small>".format(a["dq_score"]), "Overall score", fill)
    return f'<div class="row gap-20" style="align-items:center">{ring}<div class="dq-dims">{dims}</div></div>{more}'


def _consumers_block(a: dict, limit: int = 5) -> str:
    consumers = a["top_consumers"][:limit]
    if not consumers:
        return ui.empty("No consumers recorded", "Nothing downstream reads this asset yet.", "users")
    rows = []
    for i, c in enumerate(consumers, start=1):
        rows.append(f'<div class="bl-row" style="--label-w:190px"{ui.goto("asset:" + c["asset_id"] if c["asset_id"] else None)}>'
                    f'<div class="bl-label"><span class="rank {"n" if i > 3 else ""}">{i}</span><span class="truncate" title="{ui.e(c["name"])}">{ui.e(c["name"])}</span></div>'
                    f'{ui.meter(c["share"] / max(consumers[0]["share"], 1) * 100)}<div class="bl-val">{c["share"]:.1f}%</div></div>')
    return f'<div class="barlist">{"".join(rows)}</div>'


def _related_rows(assets: list[dict], limit: int = 4, sub=None) -> str:
    rows = [ui.asset_row(x, sub(x) if sub else f'{x["asset_type"]}{" · " + x["platform"] if x.get("platform") and x["group"] == "Consumer" else ""}') for x in assets[:limit]]
    return ui.rowlist(rows)


# ---------------------------------------------------------------- overview
def _side_panel(a: dict) -> str:
    side = ui.state("asset_side", "details")
    tabs = ui.tabs([("details", "Details"), ("classification", "Classification"), ("glossary", "Glossary")], side, "set:asset_side:", small=True)
    if side == "classification":
        meta = CLASSIFICATIONS.get(a["classification"], {})
        cols = cat.columns_for(a["asset_id"])
        pii = list(cols[cols["is_pii"] == 1]["name"]) if len(cols) else []
        pii_html = "".join(f'<span class="chip mono">{ui.e(c)}</span>' for c in pii[:8]) or '<span class="subtle">None flagged</span>'
        body = (f'<div class="row gap-8 mt-16">{ui.class_badge(a["classification"])}<span class="muted" style="font-size:12.5px">{ui.e(meta.get("summary", ""))}</span></div>'
                f'<div class="section-label mt-16">Handling rules</div><p class="mt-8" style="font-size:13px">{ui.e(meta.get("handling", ""))}</p>'
                f'<div class="section-label mt-16">Personal data columns <span class="ct-count" style="letter-spacing:0">{len(pii)}</span></div>'
                f'<div class="row wrap gap-6 mt-8">{pii_html}</div>'
                f'<div class="mt-16">{ui.link("Open classification register", "gov:classification")}</div>')
    elif side == "glossary":
        terms = gov.terms_for_asset(a["asset_id"])
        if terms:
            rows = [ui.row(ui.e(t["term"]), ui.e(t["definition"][:96] + "…"), ui.tone_tile("book", "violet", "s32"),
                           ui.badge(t["status"], {"Approved": "good", "Under Review": "warning"}.get(t["status"], "neutral")), target=f"term:{t['term_id']}") for t in terms]
            body = f'<div class="mt-12">{ui.rowlist(rows)}</div>'
        else:
            body = ui.empty("No glossary terms linked", "Link business terms to give this asset a shared definition.", "book", ui.link("Browse the glossary", "gov:glossary"))
    else:
        body = (f'<div class="row gap-14 mt-16 top">{ui.type_tile(a["asset_type"], "s44")}<div style="min-width:0"><div class="row gap-8 wrap"><b class="ink" style="font-size:15px">{ui.e(a["name"])}</b>'
                f'{ui.cert_badge(a["certification_status"])}</div><div class="clamp-3 mt-4" style="font-size:12.5px">{ui.e(a["description"])}</div></div></div>'
                f'<div class="section-label mt-16">Business owner</div><div class="mt-8">{ui.person(a["owner_name"], a["owner_department"])}</div>'
                f'<div class="section-label mt-12">Steward</div><div class="mt-8">{ui.person(a["steward_name"], a["steward_department"]) if a["group"] == "Dataset" else ui.person(a["technical_owner_name"], a["technical_owner_department"])}</div>'
                + f'<div class="mt-12">' + ui.kv_list([
                    ("Domain", ui.chip(a["domain"], "violet")),
                    ("Tags", f'<div class="row wrap gap-6">{ui.chips(a["tags"], 2, "blue")}</div>'),
                    ("Last updated", ui.e(cat.fmt_datetime(a["updated_at"]))),
                    ("Data sensitivity", ui.class_badge(a["classification"])),
                ]) + "</div>"
                + f'<div class="mt-12">{ui.btn("View more details", "tab:governance", "block", "arrow-right")}</div>')
    return tabs + body


def _overview(a: dict) -> None:
    left, right = st.columns([3, 1], gap="medium")
    with left:
        lineage_graph.render(a["asset_id"], key="asset_overview_lineage", height=548, depth=1, direction="both", level="asset")
    with right:
        with ui.card("asset_side", height="stretch"):
            ui.render(_side_panel(a))

    c1, c2, c3, c4 = st.columns([1, 1.15, 1.05, 1], gap="medium")
    with c1:
        with ui.card("asset_dq", height="stretch"):
            ui.render(ui.ctitle("Data Quality", icon_name="shield-check") + f'<div class="mt-12">{_quality_block(a)}</div>')
    with c2:
        with ui.card("asset_usage", height="stretch"):
            rng = ui.state("asset_trend", "6M")
            days = _TREND_RANGES.get(rng, 182)
            tot = usage.asset_totals(a["asset_id"], days)
            ui.render(ui.ctitle("Usage & Trends", icon_name="bar-chart", right=ui.seg("asset_trend", list(_TREND_RANGES), rng))
                      + f'<div class="row gap-8 mt-8" style="align-items:baseline"><span class="ink" style="font-size:26px;font-weight:650;letter-spacing:-.03em">{cat.compact(tot["views"])}</span>'
                      f'<span class="muted" style="font-size:12.5px">total views</span></div>'
                      f'<div class="row gap-6" style="font-size:12px">{ui.pct_delta(tot["delta_pct"])}<span class="muted">vs previous period</span></div>')
            series = usage.asset_series(a["asset_id"], days)
            charts.show(charts.trend(series, "bucket", "views", name="Views per week", height=148, x_format="%b", hover_format="Week of %b %-d", n_ticks=6,
                                     label_format="{:,.0f}"), "asset_usage_chart")
    with c3:
        with ui.card("asset_consumers", height="stretch"):
            ui.render(ui.ctitle("Top Consumers", icon_name="award", action=("View all", "tab:usage")) + f'<div class="mt-16">{_consumers_block(a, 5)}</div>')
    with c4:
        with ui.card("asset_related", height="stretch"):
            rel = cat.related_assets(a["asset_id"])
            pool = rel["consumers"] + rel["downstream"] if a["group"] != "Consumer" else rel["upstream"]
            body = _related_rows(pool, 4) if pool else ui.empty("Nothing related yet", "", "link")
            ui.render(ui.ctitle("Related Assets", icon_name="link", action=("View all", "tab:related")) + f'<div class="mt-8">{body}</div>')

    with ui.card("asset_attributes"):
        cert_meta = [("Certification", ui.cert_badge(a["certification_status"]) or '<span class="subtle">Not applicable</span>')]
        items = [
            ("Business name", ui.e(a["name"])), ("Technical name", f'<span class="mono">{ui.e(a["technical_name"])}</span>'),
            ("Database", f'<span class="mono">{ui.e(a["database_name"] or "—")}</span>'), ("Schema", f'<span class="mono">{ui.e(a["schema_name"] or "—")}</span>'),
            ("Table name", f'<span class="mono">{ui.e(a["object_name"] or "—")}</span>'), ("Asset type", ui.e(a["asset_type"])),
            ("Platform", ui.e(a["platform"] or "—")), ("Business domain", ui.chip(a["domain"], "violet")),
            ("Owner", ui.e(a["owner_name"] or "Unassigned")), ("Steward", ui.e(a["steward_name"] or ("Unassigned" if a["group"] == "Dataset" else "—"))),
            ("Technical owner", ui.e(a["technical_owner_name"] or "—")), ("Sensitivity classification", ui.class_badge(a["classification"])),
            *cert_meta, ("Criticality", ui.crit_badge(a["criticality"])),
            ("Source systems", ui.e(", ".join(a["source_systems"]) or "—")), ("Refresh frequency", ui.e(a["refresh_frequency"] or "—")),
            ("Created", ui.e(cat.fmt_date(a["created_at"]))), ("Last updated", ui.e(cat.fmt_datetime(a["updated_at"]))),
            ("Last successful refresh", ui.e(cat.fmt_datetime(a["last_refresh_at"])) + (" " + ui.refresh_badge(a["refresh_status"]) if a["refresh_status"] != "Succeeded" else "")),
            ("Rows", ui.e(cat.compact(a["row_count"]))), ("Size", ui.e(cat.fmt_size(a["size_mb"]))),
            ("Columns", str(a["column_count"]) if a["column_count"] else "—"), ("Lineage documentation", ui.lineage_badge(a["lineage_status"])),
            ("Tags", f'<div class="row wrap gap-6">{ui.chips(a["tags"], 6)}</div>'),
        ]
        ui.render(ui.ctitle("All attributes", "Complete metadata record for this asset", "list") + f'<div class="mt-16">{ui.kv_grid(items, 4)}</div>')
        query = cat.sample_query(a)
        if query:
            with st.expander("Sample query"):
                st.code(query, language="sql")


# ---------------------------------------------------------------- lineage tab
def _lineage(a: dict) -> None:
    lineage_graph.render(a["asset_id"], key="asset_lineage_full", height=680, depth=1, direction="both",
                         title=f"Lineage · {a['name']}", subtitle=a["technical_name"])
    health = lin.health(a["asset_id"])
    notes = [(s, n, "critical", "Broken dependency") for s, n in health["broken_in"]] + [(s, n, "warning", "Stale input") for s, n in health["stale_in"]]
    for src, note, tone, title in notes:
        ui.render(ui.callout(ui.e(note or ""), tone, title=f"{title}: {cat.name_of(src)}"))


# ---------------------------------------------------------------- columns tab
def _column_detail(a: dict, column_id: str) -> str:
    cols = cat.columns_for(a["asset_id"])
    hit = cols[cols["column_id"] == column_id]
    if hit.empty:
        return ui.empty("Select a column", "Choose a column on the left to see where it comes from and what it feeds.", "columns")
    c = repo.record(hit.iloc[0])
    sources = lin.column_sources(column_id)
    targets = lin.column_targets(column_id)
    refs = lin.column_refs(column_id)
    flags = (ui.badge("Primary key", "info", "key") if c["is_primary_key"] else "") + (ui.badge("Personal data", "serious", "lock") if c["is_pii"] else "") \
        + (ui.badge("Nullable", "neutral") if c["is_nullable"] else ui.badge("Not null", "neutral")) + ui.class_badge(c["classification"])
    head = (f'<div class="row between top"><div style="min-width:0"><div class="mono ink" style="font-size:16px;font-weight:650">{ui.e(c["name"])}</div>'
            f'<div class="muted mono" style="font-size:12px">{ui.e(c["data_type"])}</div></div>{ui.btn("", "clear:column", "ghost sm", "x", title="Close")}</div>'
            f'<div class="row wrap gap-6 mt-8">{flags}</div><p class="mt-12" style="font-size:13px">{ui.e(c["description"])}</p>')
    if c["glossary_term"]:
        term_chip = ui.chip(c["glossary_term"], "violet", "term:" + c["glossary_term_id"], "book")
        head += f'<div class="mt-8">{term_chip}</div>'
    if sources:
        first = sources[0]
        job = cat.get_asset(first["job_asset_id"])
        src_chips = "".join(f'<a class="chip blue mono"{ui.goto("dcol:" + s["source_column_id"])}>{ui.e(cat.qualified(s["source_column_id"]))}</a>' for s in sources)
        flow = (f'<div class="section-label mt-16">How it is derived</div>'
                f'<div class="stack mt-8" style="gap:12px">'
                f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">Source column{"s" if len(sources) > 1 else ""}</div><div class="row wrap gap-6">{src_chips}</div></div>'
                f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">Transformation logic</div><div class="row gap-8">{ui.badge(first["transformation_type"], "info")}'
                f'<span class="muted">in</span><a class="link"{ui.goto("asset:" + job["asset_id"])}>{ui.e(job["name"])}</a></div></div>'
                f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">SQL expression</div>{ui.code(first["sql_expression"])}</div>'
                + (f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">Join conditions</div>{ui.code(first["join_condition"])}</div>' if first["join_condition"] else "")
                + (f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">Filters</div>{ui.code(first["filter_condition"])}</div>' if first["filter_condition"] else "")
                + f'<div><div class="muted" style="font-size:12px;margin-bottom:5px">Destination column</div><span class="chip mono">{ui.e(cat.qualified(column_id))}</span></div></div>')
        origin = lin.column_origin(column_id)
        if origin and set(origin) != {s["source_column_id"] for s in sources}:
            flow += (f'<div class="section-label mt-16">Originates from</div><div class="row wrap gap-6 mt-8">'
                     + "".join(f'<a class="chip mono"{ui.goto("dcol:" + o)}>{ui.e(cat.qualified(o))}</a>' for o in origin) + "</div>")
    else:
        flow = f'<div class="mt-16">{ui.callout("Captured at source — this column has no upstream mapping.", "neutral", "info")}</div>'
    feeds = ""
    if targets:
        rows = [ui.row(f'<span class="mono">{ui.e(cat.qualified(t["target_column_id"]))}</span>', f'<code class="inl">{ui.e(t["sql_expression"].splitlines()[0][:60])}</code>',
                       meta=ui.badge(t["transformation_type"], "info"), target=f"dcol:{t['target_column_id']}") for t in targets[:8]]
        feeds = f'<div class="section-label mt-16">Feeds <span class="ct-count" style="letter-spacing:0">{len(targets)}</span></div><div class="mt-4">{ui.rowlist(rows)}</div>'
    used = ""
    if refs:
        by_job: dict[str, list[str]] = {}
        for r in refs:
            by_job.setdefault(r["job_asset_id"], []).append("joins on it" if r["usage"] == "join" else "filters on it")
        rows = [ui.asset_row(cat.get_asset(j), " and ".join(sorted(set(how)))) for j, how in by_job.items()]
        used = f'<div class="section-label mt-16">Used in joins and filters <span class="ct-count" style="letter-spacing:0">{len(by_job)}</span></div><div class="mt-4">{ui.rowlist(rows)}</div>'
    actions = f'<div class="row gap-8 mt-16">{ui.btn("What if it is renamed?", f"impactcol:{column_id}:Rename column", "soft sm", "target")}</div>'
    return head + flow + feeds + used + actions


def _columns(a: dict) -> None:
    cols = cat.columns_for(a["asset_id"])
    if cols.empty:
        with ui.card("asset_cols_empty"):
            ui.render(ui.empty("No columns to show", f"{a['asset_type']}s do not expose a column schema in the catalogue.", "columns"))
        return
    selected = st.session_state.get("ui_column")
    if selected and not str(selected).startswith(a["asset_id"] + "."):
        selected = None
    left, right = st.columns([1.55, 1], gap="medium")
    with left:
        with ui.card("asset_cols"):
            head, find = st.columns([1.4, 1], vertical_alignment="center")
            with head:
                ui.render(ui.ctitle("Columns", f"{len(cols)} columns · {int(cols['is_pii'].sum())} hold personal data", "columns"))
            with find:
                query = st.text_input("Filter columns", key="p_col_query", placeholder="Filter by name, type or description", label_visibility="collapsed").strip().lower()
            if query:
                blob = (cols["name"] + " " + cols["data_type"] + " " + cols["description"]).str.lower()
                cols = cols[blob.apply(lambda b: all(t in b for t in query.split()))]
            rows = []
            for c in cols.to_dict("records"):
                flags = (ui.badge("PK", "info", "key") if c["is_primary_key"] else "") + (ui.badge("PII", "serious", "lock") if c["is_pii"] else "")
                src = c["sources"]
                source = (f'<span class="mono muted" style="font-size:11.5px">{ui.e(cat.qualified(src[0]))}</span>' + (f' <span class="subtle">+{len(src) - 1}</span>' if len(src) > 1 else "")) if src \
                    else '<span class="subtle" style="font-size:12px">Captured at source</span>'
                term = ui.chip(c["glossary_term"], "violet") if isinstance(c["glossary_term"], str) else ""
                rows.append(ui.tr([
                    (f'<span class="subtle num">{c["ordinal"]}</span>', "num"),
                    f'<div class="mono t-name" style="font-size:12.5px">{ui.highlight(c["name"], query.split())}</div><div class="t-sub">{ui.highlight(c["description"], query.split())}</div>',
                    f'<span class="mono muted" style="font-size:12px">{ui.e(c["data_type"])}</span>', f'<div class="row gap-4">{flags}</div>', term, source,
                ], target=f"set:column:{c['column_id']}", active=c["column_id"] == selected))
            body = ui.table([("#", "num"), "Column", "Type", "Flags", "Business term", "Derived from"], rows) if rows else ui.empty("No columns match", "Try a different filter.", "search")
            ui.render(body)
    with right:
        with ui.card("asset_col_detail", height="stretch"):
            if selected:
                ui.render(_column_detail(a, selected))
            else:
                ui.render(ui.ctitle("Column lineage", "Select a column to trace it", "lineage")
                          + ui.empty("Select a column", "Choose a column on the left to see its source, the SQL that derives it and what it feeds.", "columns"))
    if selected:
        col_name = selected.split(".", 1)[1]
        lineage_graph.render(a["asset_id"], key="asset_col_lineage", height=440, depth=99, direction="both", level="column", select_column=selected,
                             title=f"Column lineage · {col_name}", subtitle=f"How {cat.qualified(selected)} flows through the estate",
                             controls={"depth": False, "level": False}, column_panel=False, column_target="set:column:", column_clear="clear:column")


# ---------------------------------------------------------------- quality tab
def _quality(a: dict) -> None:
    if a["dq_score"] is None and a["dq_rules_total"] == 0:
        with ui.card("asset_q_empty"):
            ui.render(ui.empty("Not monitored", f"Data quality rules are defined on datasets. {a['name']} is a {a['asset_type'].lower()}.", "shield-check"))
        return
    left, right = st.columns([1, 1.9], gap="medium")
    with left:
        with ui.card("asset_q_score", height="stretch"):
            ui.render(ui.ctitle("Quality score", f"{a['dq_rules_total']} rules · {a['dq_rules_failed']} failing · {a['dq_rules_warning']} warning", "shield-check", right=ui.dq_badge(a["dq_status"]))
                      + f'<div class="mt-16">{_quality_block(a, link=False)}</div>')
    with right:
        with ui.card("asset_q_trend", height="stretch"):
            h = dq.history(a["asset_id"], "Overall")
            ui.render(ui.ctitle("Score over time", "Overall quality score, last 12 months", "trending-up"))
            lo = max(60.0, float(h["score"].min()) - 1.0)
            charts.show(charts.trend(h, "period", "score", name="Quality score", height=210, y_format=".1f", y_suffix="%", y_range=(lo, 100.4),
                                     x_format="%b", hover_format="%B %Y", n_ticks=12), "asset_q_chart")
    rules = dq.rules(asset_id=a["asset_id"])
    with ui.card("asset_q_rules"):
        rows = [ui.tr([f'<div class="t-name">{ui.e(r["name"])}</div><div class="t-sub mono">{ui.e(r["rule_id"])}{" · " + ui.e(r["column_name"]) if r["column_name"] else ""}</div>',
                       ui.chip(r["dimension"]), ui.e(r["expected_condition"]), ui.e(r["actual_result"]), ui.rule_badge(r["status"]), (ui.e(cat.rel_time(r["last_executed"])), "nowrap")],
                      target=f"rule:{r['rule_id']}") for r in (repo.record(x) for x in rules.to_dict("records"))]
        body = ui.table(["Rule", "Dimension", "Expected", "Actual result", "Status", "Last run"], rows) if rows else ui.empty("No rules registered", "", "shield-check")
        ui.render(ui.ctitle("Validation rules", "Select a rule to inspect its check and sample exceptions", "list", count=len(rules)) + f'<div class="mt-12">{body}</div>')
    issues = dq.issues(asset_id=a["asset_id"])
    if len(issues):
        with ui.card("asset_q_issues"):
            rows = [ui.row(ui.e(i["title"]), f'{ui.e(i["issue_id"])} · assigned to {ui.e(i["assignee_name"] or "nobody")} · opened {ui.e(cat.rel_time(i["opened_at"]))}',
                           ui.tone_tile("alert", "critical" if i["status"] != "Resolved" else "good", "s32"),
                           ui.severity_badge(i["severity"]) + ui.badge(i["status"], "good" if i["status"] == "Resolved" else ("info" if i["status"] == "In Progress" else "warning")),
                           target=f"issue:{i['issue_id']}") for i in (repo.record(x) for x in issues.to_dict("records"))]
            ui.render(ui.ctitle("Issues", "Open and recently resolved", "alert", count=len(issues)) + f'<div class="mt-8">{ui.rowlist(rows)}</div>')


# ---------------------------------------------------------------- usage tab
def _usage(a: dict) -> None:
    rng = ui.state("asset_range", "6M")
    days = usage.RANGES.get(rng, 182)
    tot = usage.asset_totals(a["asset_id"], days)
    delta = ui.pct_delta(tot["delta_pct"])
    stats = [
        ui.stat("Views", cat.compact(tot["views"]), f"{delta} vs previous period", plain=True, icon_name="eye"),
        ui.stat("Queries", cat.compact(tot["queries"]), "executed against this asset", plain=True, icon_name="code"),
        ui.stat("Average daily users", str(tot["avg_daily_users"]), "distinct people per day", plain=True, icon_name="users"),
        ui.stat("Busiest day", cat.compact(tot["peak_views"]), ui.e(cat.fmt_date(tot["peak_day"])) if tot["peak_day"] is not None else "—", plain=True, icon_name="zap"),
        ui.stat("Popularity score", f"{a['popularity_score']:.0f}", "of 100 · usage, reach, connections", plain=True, icon_name="award"),
    ]
    ui.render(f'<div class="row between"><div class="section-label">Usage in the selected period</div>{ui.seg("asset_range", list(usage.RANGES), rng)}</div>')
    ui.render(ui.stat_grid(stats, 5))
    left, right = st.columns([1.9, 1], gap="medium")
    with left:
        with ui.card("asset_u_chart", height="stretch"):
            series = usage.asset_series(a["asset_id"], days)
            unit = "day" if days <= 31 else "week"
            ui.render(ui.ctitle("Views over time", f"Views per {unit}", "bar-chart"))
            charts.show(charts.trend(series, "bucket", "views", name=f"Views per {unit}", height=280, x_format="%b %-d" if days <= 91 else "%b",
                                     hover_format="%b %-d, %Y" if days <= 31 else "Week of %b %-d, %Y", n_ticks=8), "asset_u_chart_fig")
            with st.expander("View as table"):
                table = series.rename(columns={"bucket": "Period starting", "views": "Views", "queries": "Queries", "users": "Peak daily users"})
                st.dataframe(table, hide_index=True, width="stretch", height=240, column_config={"Period starting": st.column_config.DateColumn(format="MMM D, YYYY")})
    with right:
        with ui.card("asset_u_consumers", height="stretch"):
            ui.render(ui.ctitle("Top consumers", "Share of access by consumer", "award") + f'<div class="mt-16">{_consumers_block(a, 8)}</div>')


# ---------------------------------------------------------------- related tab
def _related(a: dict) -> None:
    rel = cat.related_assets(a["asset_id"])
    terms = gov.terms_for_asset(a["asset_id"])
    sections = [
        ("Upstream sources", "arrow-left", rel["upstream"], "Assets this one is built from"),
        ("Pipelines", "shuffle", rel["pipelines"], "Jobs that build or read this asset"),
        ("Downstream datasets", "arrow-right", rel["downstream"], "Datasets derived from it"),
        ("Reports, dashboards & applications", "bar-chart", rel["consumers"], "Everything that consumes it, directly or indirectly"),
        ("Same business domain", "layers", rel["same_domain"], f"Other datasets in {a['domain']}"),
    ]
    blocks = [(t, i, items, sub) for t, i, items, sub in sections if items]
    for i in range(0, len(blocks), 2):
        cols = st.columns(2, gap="medium")
        for col, (title, icon_name, items, sub) in zip(cols, blocks[i:i + 2]):
            with col:
                with ui.card(f"asset_rel_{i}_{title[:4].lower().strip()}", height="stretch"):
                    rows = [ui.asset_row(x, x["asset_type"] + " · " + x["domain"], ui.dq_badge(x["dq_status"]) if x["group"] == "Dataset" else "") for x in items[:10]]
                    ui.render(ui.ctitle(title, sub, icon_name, count=len(items)) + f'<div class="mt-8">{ui.rowlist(rows)}</div>')
    left, right = st.columns(2, gap="medium")
    with left:
        with ui.card("asset_rel_terms", height="stretch"):
            rows = [ui.row(ui.e(t["term"]), ui.e(t["definition"][:110] + "…"), ui.tone_tile("book", "violet", "s32"), target=f"term:{t['term_id']}", chevron=True) for t in terms]
            ui.render(ui.ctitle("Business glossary", "Terms that define this asset", "book", count=len(terms))
                      + (f'<div class="mt-8">{ui.rowlist(rows)}</div>' if rows else ui.empty("No terms linked", "", "book")))
    with right:
        with ui.card("asset_rel_audit", height="stretch"):
            engs = [audit.engagement(e) for e in a["engagement_ids"]]
            rows = [ui.row(ui.e(e["name"]), f'{ui.e(e["engagement_id"])} · {ui.e(e["status"])} · led by {ui.e(e["lead_name"])}', ui.tone_tile("clipboard", "amber", "s32"),
                           target=f"engagement:{e['engagement_id']}", chevron=True) for e in engs if e]
            ui.render(ui.ctitle("Audit engagements", "Engagements that rely on this asset", "clipboard", count=len(rows))
                      + (f'<div class="mt-8">{ui.rowlist(rows)}</div>' if rows else ui.empty("Not used in audit analytics", "", "clipboard")))


# ---------------------------------------------------------------- governance tab
def _governance(a: dict) -> None:
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        with ui.card("asset_g_owner", height="stretch"):
            people = [("Business owner", a["owner_name"], a["owner_title"]), ("Technical owner", a["technical_owner_name"], a["technical_owner_title"])]
            if a["group"] == "Dataset":
                people.insert(1, ("Data steward", a["steward_name"], a["steward_title"]))
            body = "".join(f'<div class="section-label mt-16">{label}</div><div class="mt-8">{ui.person(name, title, "lg")}</div>' for label, name, title in people)
            ui.render(ui.ctitle("Ownership", "Who is accountable for this asset", "users")
                      + body + f'<div class="mt-16">{ui.kv_list([("Responsible department", ui.e(a["owner_department"] or "Unassigned")), ("Business domain", ui.chip(a["domain"], "violet"))])}</div>')
    with c2:
        with ui.card("asset_g_class", height="stretch"):
            meta = CLASSIFICATIONS.get(a["classification"], {})
            cols = cat.columns_for(a["asset_id"])
            pii = list(cols[cols["is_pii"] == 1]["name"]) if len(cols) else []
            pii_html = "".join(f'<span class="chip mono">{ui.e(c)}</span>' for c in pii) or '<span class="subtle">No columns flagged as personal data</span>'
            ui.render(ui.ctitle("Classification", "Sensitivity and handling", "lock", right=ui.class_badge(a["classification"]))
                      + f'<p class="mt-16 ink" style="font-weight:560">{ui.e(meta.get("summary", ""))}</p><p class="mt-8">{ui.e(meta.get("handling", ""))}</p>'
                      f'<div class="section-label mt-16">Personal data columns <span class="ct-count" style="letter-spacing:0">{len(pii)}</span></div><div class="row wrap gap-6 mt-8">{pii_html}</div>')
    with c3:
        with ui.card("asset_g_cert", height="stretch"):
            status = a["certification_status"]
            if status == "N/A":
                body = ui.empty("Certification not applicable", "Datasets are certified; pipelines, sources and reports inherit trust from them.", "badge-check")
            else:
                icon_name = CERTIFICATIONS[status]["icon"]
                expires = a["certification_expires"]
                body = (f'<div class="row gap-14 mt-16">{ui.tone_tile(icon_name, CERTIFICATIONS[status]["tone"], "s44")}<div><div class="ink" style="font-size:16px;font-weight:640">{ui.e(status)}</div>'
                        f'<div class="muted" style="font-size:12.5px">{"Fit for reporting and audit reliance" if status == "Certified" else "Not yet approved for reliance"}</div></div></div>'
                        + f'<div class="mt-16">' + ui.kv_list([
                            ("Certified on", ui.e(cat.fmt_date(a["certified_on"]))), ("Approver", ui.e(a["certified_by_name"] or "—")),
                            ("Expires", ui.e(cat.fmt_date(expires)) + (f' <span class="muted">({ui.e(cat.rel_time(expires))})</span>' if expires is not None else "")),
                            ("Lineage", ui.lineage_badge(a["lineage_status"])), ("Quality", ui.dq_badge(a["dq_status"])),
                        ]) + "</div>")
            ui.render(ui.ctitle("Certification", "Approval for business and audit use", "badge-check") + body)

    ev = audit.evidence()
    ev = ev[ev["asset_id"] == a["asset_id"]]
    with ui.card("asset_g_evidence"):
        if len(ev):
            tones = {"Received": "good", "Under Review": "info", "Requested": "warning", "Overdue": "critical"}
            rows = [ui.tr([f'<div class="t-name">{ui.e(r["evidence_type"])}</div><div class="t-sub mono">{ui.e(r["evidence_id"])}</div>',
                           ui.e(audit.engagement(r["engagement_id"])["name"]), ui.e(r["provided_by_name"]), (ui.e(cat.fmt_date(r["evidence_date"])), "nowrap"),
                           ui.badge(r["status"], tones[r["status"]])], target=f"engagement:{r['engagement_id']}") for r in ev.to_dict("records")]
            body = ui.table(["Evidence", "Engagement", "Provided by", "Date", "Status"], rows)
        else:
            body = ui.empty("No audit evidence linked", "Evidence requested by an engagement for this asset will be listed here.", "clipboard")
        ui.render(ui.ctitle("Audit evidence", "Supporting documentation held against this asset", "clipboard", count=len(ev)) + f'<div class="mt-12">{body}</div>')


# ---------------------------------------------------------------- history & comments
def _history(a: dict) -> None:
    hist = cat.history_for(a["asset_id"])
    with ui.card("asset_history"):
        items = []
        for h in hist.to_dict("records"):
            icon_name, tone = _CHANGE_ICONS.get(h["change_type"], ("activity", "slate"))
            detail = h["detail"] if isinstance(h["detail"], str) else ""
            items.append(f'<div class="tl-item">{ui.tone_tile(icon_name, tone, "s32")}<div><div class="tl-title">{ui.e(h["summary"])}</div>'
                         f'<div class="tl-detail">{ui.e(detail)}</div><div class="tl-meta">{ui.chip(h["change_type"])}<span>{ui.e(h["changed_by_name"] or "System")}</span>'
                         f'<span>·</span><span title="{ui.e(cat.fmt_datetime(h["changed_at"]))}">{ui.e(cat.rel_time(h["changed_at"]))}</span></div></div></div>')
        ui.render(ui.ctitle("Change history", "Schema, logic, ownership, certification and refresh events", "history", count=len(hist))
                  + f'<div class="timeline mt-16">{"".join(items)}</div>')


def _post_comment(asset_id: str) -> None:
    text = st.session_state.get("comment_draft", "")
    if text.strip():
        cat.add_comment(asset_id, text)
        st.session_state.comment_draft = ""
        st.session_state.pending_toast = ("Comment posted", ":material/chat:")


def _comments(a: dict) -> None:
    comments = cat.comments_for(a["asset_id"])
    user = user_service.current_user()
    left, right = st.columns([1.7, 1], gap="medium")
    with left:
        with ui.card("asset_comments"):
            ui.render(ui.ctitle("Discussion", "Questions, caveats and context from people who use this asset", "message", count=len(comments)))
            if comments:
                rows = "".join(
                    f'<div class="row top gap-14" style="padding:14px 0;{"border-top:1px solid var(--border-soft)" if i else ""}">{ui.avatar(c["author"], "lg")}<div class="grow">'
                    f'<div class="row gap-8"><b class="ink">{ui.e(c["author"])}</b><span class="muted" style="font-size:12px">{ui.e(c["author_title"])}</span>'
                    f'<span class="subtle" style="font-size:12px;margin-left:auto" title="{ui.e(cat.fmt_datetime(c["created_at"]))}">{ui.e(cat.rel_time(c["created_at"]))}</span></div>'
                    f'<p class="mt-4" style="font-size:13.5px;line-height:1.55">{ui.e(c["body"])}</p></div></div>' for i, c in enumerate(comments))
                ui.render(rows)
            else:
                ui.render(ui.empty("No comments yet", "Be the first to add context for other users of this asset.", "message"))
    with right:
        with ui.card("asset_comment_form"):
            ui.render(ui.ctitle("Add a comment", f"Posting as {user['name']}", "message"))
            st.text_area("Comment", key="comment_draft", placeholder="Share a caveat, ask a question or note how you use this asset…", height=130, label_visibility="collapsed")
            st.button("Post comment", type="primary", on_click=_post_comment, args=(a["asset_id"],), key="comment_post", width="stretch")
            ui.render('<div class="subtle" style="font-size:12px">Comments are visible to everyone with access to this asset.</div>')


_TABS = {"overview": _overview, "lineage": _lineage, "columns": _columns, "quality": _quality, "usage": _usage, "related": _related,
         "governance": _governance, "history": _history, "comments": _comments}


def render() -> None:
    a = cat.get_asset(st.session_state.get("asset_id"))
    if not a:
        ui.render(ui.page_head("Asset not found", "It may have been retired from the catalogue.") + ui.empty("Nothing to show", "", "search", ui.btn("Search the catalogue", "view:catalogue", "primary", "search")))
        return
    tab = ui.state("asset_tab", "overview")
    if tab not in _TABS:
        tab = "overview"
    ui.render(ui.page_head("", crumbs=[("Home", "view:home"), (a["name"], "asset:" + a["asset_id"]), ("Full details", None)]).replace('<div class="page-head"><div><h1></h1></div><div class="ph-actions"></div></div>', "")
              + _hero(a))
    ui.render(_tab_bar(a, tab))
    _TABS[tab](a)
