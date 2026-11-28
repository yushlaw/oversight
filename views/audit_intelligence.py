"""Audit Intelligence — the data each engagement relies on, and where that reliance is at risk."""
from __future__ import annotations

import streamlit as st

from components import lineage_graph, ui
from database.sample.governance import EVIDENCE_TYPES
from services import audit_service as audit
from services import catalogue_service as cat
from services import repository as repo

_STATUS_TONE = {"Fieldwork": "info", "Reporting": "violet", "Planning": "neutral", "Completed": "good"}
_EVIDENCE_TONE = {"Received": "good", "Under Review": "info", "Requested": "warning", "Overdue": "critical"}
_EVIDENCE_ICON = {"Received": "check-circle", "Under Review": "eye", "Requested": "clock", "Overdue": "alert"}
_ROLE_TONE = {"Required dataset": "info", "Analytics output": "violet", "Analytics process": "teal"}


def _indicators() -> None:
    indicators = audit.risk_indicators()
    default = next((i["key"] for i in indicators if i["items"]), indicators[0]["key"])
    selected = ui.state("audit_ind", default)
    cards = [f'<div class="stat plain {"is-active" if i["key"] == selected else ""}"{ui.goto("set:audit_ind:" + i["key"])} title="{ui.e(i["help"])}">'
             f'<div class="row between">{ui.tone_tile(i["icon"], i["tone"] if i["items"] else "good", "s32")}'
             f'<span class="stat-val" style="margin:0;color:{"var(--ink)" if i["items"] else "var(--good-ink)"}">{len(i["items"])}</span></div>'
             f'<div class="ink mt-8" style="font-size:12.5px;font-weight:580;line-height:1.35">{ui.e(i["title"])}</div></div>' for i in indicators]
    ui.render(f'<div class="section-label">Audit risk indicators</div><div class="mt-8">{ui.stat_grid(cards, 6)}</div>')
    ind = next(i for i in indicators if i["key"] == selected)
    with ui.card("audit_indicator"):
        if not ind["items"]:
            ui.render(ui.ctitle(ind["title"], ind["help"], ind["icon"]) + ui.empty("Nothing flagged", "No assets currently trigger this indicator.", "check-circle"))
            return
        rows = []
        for item in ind["items"]:
            a = cat.get_asset(item["asset_id"])
            engagements = "".join(ui.chip(e, "blue") for e in item["engagements"][:3]) + (ui.chip(f"+{len(item['engagements']) - 3}") if len(item["engagements"]) > 3 else "")
            rows.append(ui.tr([ui.asset_cell(a, a["technical_name"]), ui.e(item["detail"]), f'<div class="row wrap gap-6">{engagements or "<span class=subtle>Not in an engagement</span>"}</div>',
                               ui.crit_badge(item["criticality"]), ui.person(a["owner_name"], None, "sm")], target=f"asset:{item['asset_id']}"))
        ui.render(ui.ctitle(ind["title"], ind["help"], ind["icon"], count=len(ind["items"]))
                  + f'<div class="mt-12">{ui.table(["Asset", "Why it is flagged", "Engagements affected", "Criticality", "Owner"], rows)}</div>')


def _engagement_cards(selected_id: str) -> str:
    cards = []
    for e in (repo.record(x) for x in audit.engagements().to_dict("records")):
        flags = (ui.badge(f"{e['failing_count']} failing quality", "critical", "x-circle") if e["failing_count"] else "") \
            + (ui.badge(f"{e['uncertified_count']} uncertified", "warning", "badge-off") if e["uncertified_count"] else "") \
            + (ui.badge(f"{e['evidence_overdue']} evidence overdue", "serious", "clock") if e["evidence_overdue"] else "")
        cards.append(
            f'<div class="stat plain {"is-active" if e["engagement_id"] == selected_id else ""}"{ui.goto("engagement:" + e["engagement_id"])} style="padding:16px 18px">'
            f'<div class="row between"><span class="mono muted" style="font-size:11.5px">{ui.e(e["engagement_id"])}</span>'
            f'<div class="row gap-6">{ui.badge(e["risk_rating"] + " risk", "critical" if e["risk_rating"] == "High" else "warning")}{ui.badge(e["status"], _STATUS_TONE.get(e["status"], "neutral"))}</div></div>'
            f'<div class="ink mt-8" style="font-size:15px;font-weight:640;letter-spacing:-.012em">{ui.e(e["name"])}</div>'
            f'<div class="muted" style="font-size:12.5px">{e["dataset_count"]} datasets · {e["output_count"]} reports &amp; processes · led by {ui.e(e["lead_name"])}</div>'
            f'<div class="row gap-8 mt-12">{ui.meter(e["progress"])}<span class="muted num" style="font-size:12px">{e["progress"]}%</span></div>'
            f'<div class="row wrap gap-6 mt-12" style="min-height:22px">{flags or ui.badge("No data concerns", "good", "check-circle")}</div></div>')
    return f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px">{"".join(cards)}</div>'


def _dependencies(e: dict, dep: dict) -> None:
    datasets = dep["datasets"]
    with ui.card("audit_datasets"):
        rows = [ui.tr([ui.asset_cell(r, r["technical_name"]), ui.e(r["purpose"]), ui.person(r["owner_name"], r["owner_department"], "sm"), ui.cert_badge(r["certification_status"]),
                       ui.quality_cell(r["dq_score"], r["dq_status"]), ui.lineage_badge(r["lineage_status"]), ui.class_badge(r["classification"])], target=f"asset:{r['asset_id']}")
                for r in (repo.record(x) for x in datasets.to_dict("records"))]
        ui.render(ui.ctitle("Required datasets", "What the engagement tests, and whether it can be relied on", "database", count=len(datasets))
                  + f'<div class="mt-12">{ui.table(["Dataset", "Used for", "Business owner", "Certification", "Quality", "Lineage", "Sensitivity"], rows)}</div>')

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        with ui.card("audit_systems", height="stretch"):
            rows = [ui.asset_row(s, f'{s["platform"]} · {s["owner_name"]}', ui.crit_badge(s["criticality"])) for s in dep["systems"]]
            stale = [ui.asset_row(s, f'{s["asset_type"]} · {s["refresh_status"].lower()} · last refreshed {cat.rel_time(s["last_refresh_at"])}', ui.refresh_badge(s["refresh_status"]),
                                  target=f"lineage:{s['asset_id']}") for s in dep["stale"]]
            ui.render(ui.ctitle("Upstream source systems", "Systems of record the datasets trace back to", "server", count=len(dep["systems"]))
                      + f'<div class="mt-8">{ui.rowlist(rows)}</div>'
                      + (f'<div class="section-label mt-16">Stale or failing upstream <span class="ct-count" style="letter-spacing:0">{len(stale)}</span></div><div class="mt-4">{ui.rowlist(stale)}</div>' if stale else ""))
    with c2:
        with ui.card("audit_concerns", height="stretch"):
            concerns = dep["concerns"]
            rows = [ui.row(ui.e(r["name"]), f'{ui.e(r["asset_name"])} · {ui.e(r["actual_result"])}', ui.tone_tile("shield-alert", "critical" if r["status"] == "Fail" else "amber", "s32"),
                           ui.rule_badge(r["status"]), target=f"rule:{r['rule_id']}") for r in concerns.to_dict("records")]
            sensitive = dep["sensitive"]
            sens_rows = [ui.asset_row(repo.record(r), f'{int(r["pii_column_count"])} personal-data columns' if r["pii_column_count"] else "No PII columns", ui.class_badge(r["classification"]),
                                      target=f"asset:{r['asset_id']}:governance") for r in sensitive.to_dict("records")]
            ui.render(ui.ctitle("Data quality concerns", "Rules failing or in warning on required datasets", "shield-alert", count=len(concerns))
                      + (f'<div class="mt-8">{ui.rowlist(rows)}</div>' if rows else ui.empty("No quality concerns", "Every rule on the required datasets is passing.", "check-circle"))
                      + f'<div class="section-label mt-16">Sensitive information <span class="ct-count" style="letter-spacing:0">{len(sensitive)}</span></div>'
                      + (f'<div class="mt-4">{ui.rowlist(sens_rows)}</div>' if sens_rows else '<div class="subtle mt-8">No highly confidential or restricted datasets.</div>'))
    with c3:
        with ui.card("audit_outputs", height="stretch"):
            outputs = dep["outputs"]
            rows = [ui.asset_row(repo.record(r), r["purpose"], ui.badge(r["usage_role"], _ROLE_TONE.get(r["usage_role"], "neutral"))) for r in outputs.to_dict("records")]
            owners = dep["owners"]
            owner_rows = [ui.row(ui.e(o["owner_name"]), ui.e(f'{o["owner_title"]} · {len(o["datasets"])} dataset{"s" if len(o["datasets"]) != 1 else ""}'), ui.avatar(o["owner_name"]),
                                 f'<span class="muted truncate" style="max-width:150px" title="{ui.e(", ".join(o["datasets"]))}">{ui.e(o["datasets"][0])}{" …" if len(o["datasets"]) > 1 else ""}</span>')
                          for o in owners.to_dict("records")]
            ui.render(ui.ctitle("Downstream analytics outputs", "Reports and processes the engagement relies on", "bar-chart", count=len(outputs))
                      + f'<div class="mt-8">{ui.rowlist(rows)}</div>'
                      + f'<div class="section-label mt-16">Relevant business owners <span class="ct-count" style="letter-spacing:0">{len(owners)}</span></div><div class="mt-4">{ui.rowlist(owner_rows)}</div>')


def _evidence(e: dict) -> None:
    ev = audit.evidence(e["engagement_id"])
    assets = audit.engagement_assets(e["engagement_id"])
    datasets = assets[assets["usage_role"] == "Required dataset"]
    lookup = {(r["asset_id"], r["evidence_type"]): r for r in ev.to_dict("records")}
    with ui.card("audit_ev_matrix"):
        rows = []
        for d in (repo.record(x) for x in datasets.to_dict("records")):
            cells = [ui.asset_cell(d, d["technical_name"])]
            for etype in EVIDENCE_TYPES:
                hit = lookup.get((d["asset_id"], etype))
                cells.append(ui.badge(hit["status"], _EVIDENCE_TONE[hit["status"]], _EVIDENCE_ICON[hit["status"]], title=f'{hit["evidence_id"]} · {hit["provided_by_name"]}')
                             if hit else '<span class="subtle" title="Not requested for this engagement">Not requested</span>')
            rows.append(ui.tr(cells, target=f"asset:{d['asset_id']}:governance"))
        received = int((ev["status"] == "Received").sum())
        ui.render(ui.ctitle("Evidence coverage", f"{received} of {len(ev)} requested items received", "clipboard")
                  + f'<div class="mt-12">{ui.table(["Dataset"] + EVIDENCE_TYPES, rows)}</div>')
    with ui.card("audit_ev_list"):
        rows = [ui.tr([f'<div class="t-name">{ui.e(r["title"])}</div><div class="t-sub mono">{ui.e(r["evidence_id"])}</div>', ui.e(r["evidence_type"]), ui.person(r["provided_by_name"], None, "sm"),
                       (f'{ui.e(cat.fmt_date(r["evidence_date"]))} <span class="muted">· {int(r["age_days"])}d</span>', "nowrap"), ui.badge(r["status"], _EVIDENCE_TONE[r["status"]], _EVIDENCE_ICON[r["status"]])],
                      target=f"asset:{r['asset_id']}:governance") for r in ev.to_dict("records")]
        ui.render(ui.ctitle("Evidence log", "Supporting documentation requested from data owners", "file-text", count=len(ev))
                  + f'<div class="mt-12">{ui.table(["Evidence", "Type", "Provided by", "Requested", "Status"], rows)}</div>')


def _engagement_detail(e: dict) -> None:
    tab = ui.state("audit_tab", "dependencies")
    dep = audit.dependencies(e["engagement_id"])
    with ui.card("audit_eng_head"):
        ui.render(
            f'<div class="row between top"><div style="min-width:0"><div class="row gap-8 wrap"><span class="mono muted">{ui.e(e["engagement_id"])}</span>'
            f'{ui.badge(e["status"], _STATUS_TONE.get(e["status"], "neutral"))}{ui.badge(e["risk_rating"] + " risk", "critical" if e["risk_rating"] == "High" else "warning")}</div>'
            f'<h3 class="ink mt-8" style="font-size:19px;font-weight:650;letter-spacing:-.02em">{ui.e(e["name"])}</h3>'
            f'<p class="mt-4" style="max-width:900px">{ui.e(e["objective"])}</p></div>{ui.person(e["lead_name"], "Engagement lead", "lg")}</div>'
            f'<div class="mt-16">' + ui.stat_grid([
                ui.stat("Timeline", f'<span style="font-size:14px">{ui.e(cat.fmt_date(e["start_date"]))} – {ui.e(cat.fmt_date(e["end_date"]))}</span>', f'{e["progress"]}% complete'),
                ui.stat("Required datasets", str(e["dataset_count"]), f'{e["failing_count"]} failing quality', "critical" if e["failing_count"] else ""),
                ui.stat("Source systems", str(len(dep["systems"])), "traced through lineage"),
                ui.stat("Analytics outputs", str(e["output_count"]), "reports and processes"),
                ui.stat("Evidence received", f'{e["evidence_received"]}', f'{e["evidence_overdue"]} overdue', "warning" if e["evidence_overdue"] else "", small=f'/ {e["evidence_total"]}'),
            ], 5) + "</div>")
    ui.render(ui.tabs([("dependencies", "Data dependencies", "database"), ("evidence", "Audit evidence", "clipboard", e["evidence_total"]), ("map", "Lineage map", "lineage")],
                      tab, "set:audit_tab:"))
    if tab == "evidence":
        _evidence(e)
    elif tab == "map":
        lineage_graph.render(None, key=f"audit_map_{e['engagement_id']}", node_ids=dep["closure"], height=640, title=f"Data relied on by {e['name']}",
                             subtitle="Required datasets with everything upstream of them, and the outputs under review", controls={"dir": False, "depth": False})
    else:
        _dependencies(e, dep)


def render() -> None:
    ss = st.session_state
    s = audit.summary()
    engagements = audit.engagements()
    if not ss.get("engagement_id") or audit.engagement(ss.engagement_id) is None:
        ss.engagement_id = engagements.iloc[0]["engagement_id"]
    ui.render(ui.page_head("Audit Intelligence", "Which data each engagement relies on, where it comes from, who owns it — and where that reliance is at risk."))
    ui.render(ui.stat_grid([
        ui.stat("Active engagements", str(s["active"]), f"{s['fieldwork']} in fieldwork", plain=True, icon_name="clipboard"),
        ui.stat("Datasets used by audit", str(s["datasets"]), f"{s['assets']} assets including reports", plain=True, icon_name="database"),
        ui.stat("Quality exceptions", str(s["dq_exceptions"]), f"{s['dq_failing']} failing rules on audit datasets", "critical" if s["dq_failing"] else "", plain=True, icon_name="shield-alert"),
        ui.stat("Evidence overdue", str(s["evidence_overdue"]), "requests past due", "warning" if s["evidence_overdue"] else "", plain=True, icon_name="clock"),
    ], 4))
    _indicators()
    ui.render(f'<div class="section-label" style="margin-top:6px">Audit engagements</div><div class="mt-8">{_engagement_cards(ss.engagement_id)}</div>')
    _engagement_detail(audit.engagement(ss.engagement_id))
