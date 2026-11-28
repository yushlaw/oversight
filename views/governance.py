"""Governance — ownership, classification, the business glossary and certification."""
from __future__ import annotations

import streamlit as st

from components import ui
from config import CLASSIFICATIONS
from services import catalogue_service as cat
from services import governance_service as gov
from services import repository as repo

_TERM_TONE = {"Approved": "good", "Under Review": "warning", "Draft": "neutral"}
_CERT_ICON_TONE = {"Certified": "good", "Pending Certification": "info", "Not Certified": "neutral", "Certification Expired": "critical"}


# ---------------------------------------------------------------- ownership
def _ownership() -> None:
    s = gov.ownership_summary()
    ui.render(ui.stat_grid([
        ui.stat("Governed datasets", str(s["datasets"]), f"across {s['departments']} departments", plain=True, icon_name="database"),
        ui.stat("Fully assigned", str(s["fully_assigned"]), "owner, steward and technical owner", "good", plain=True, icon_name="check-circle"),
        ui.stat("No business owner", str(s["no_owner"]), "accountability gap", "critical" if s["no_owner"] else "", plain=True, icon_name="user-x"),
        ui.stat("No data steward", str(s["no_steward"]), "stewardship gap", "warning" if s["no_steward"] else "", plain=True, icon_name="user-x"),
    ], 4))
    d = gov.governed_assets()
    left, right = st.columns([2.1, 1], gap="medium")
    with left:
        with ui.card("gov_owner_table"):
            head, dept_col, gap_col = st.columns([1.6, 1, 0.9], gap="small", vertical_alignment="center")
            with head:
                ui.render(ui.ctitle("Ownership register", "Who is accountable for each dataset", "users"))
            with dept_col:
                dept = st.selectbox("Department", ["All departments"] + sorted(d["owner_department"].dropna().unique()), key="p_gov_dept", label_visibility="collapsed")
            with gap_col:
                gaps_only = st.toggle("Gaps only", key="p_gov_gaps", help="Show only datasets missing an owner or a steward.")
            if dept != "All departments":
                d = d[d["owner_department"] == dept]
            if gaps_only:
                d = d[d["owner_name"].isna() | d["steward_name"].isna()]
            rows = [ui.tr([ui.asset_cell(r, r["technical_name"]), ui.person(r["owner_name"], r["owner_title"], "sm"), ui.person(r["technical_owner_name"], r["technical_owner_title"], "sm"),
                           ui.person(r["steward_name"], r["steward_title"], "sm"), ui.e(r["owner_department"] or "—")], target=f"asset:{r['asset_id']}:governance")
                    for r in (repo.record(x) for x in d.sort_values("name").to_dict("records"))]
            body = ui.table(["Dataset", "Business owner", "Technical owner", "Data steward", "Responsible department"], rows) if rows else ui.empty("No datasets match", "", "users")
            ui.render(body)
    with right:
        with ui.card("gov_people", height="stretch"):
            people = gov.owners_directory()
            rows = []
            for p in people.to_dict("records"):
                parts = [f"{n} {label}" for n, label in ((p["owned"], "owned"), (p["stewarded"], "stewarded"), (p["engineered"], "engineered")) if n]
                rows.append(ui.row(ui.e(p["name"]), f'{ui.e(p["title"])}', ui.avatar(p["name"]), f'<span class="muted">{ui.e(" · ".join(parts))}</span>', target=f"owner:{p['owner_id']}"))
            ui.render(ui.ctitle("People", "Datasets by accountable person", "user", count=len(people)) + f'<div class="mt-8">{ui.rowlist(rows)}</div>')


# ---------------------------------------------------------------- classification
def _classification() -> None:
    levels = gov.classification_summary()
    selected = ui.state("gov_class", "Restricted")
    cards = []
    for lv in levels:
        cards.append(f'<div class="stat plain {"is-active" if lv["level"] == selected else ""}"{ui.goto("set:gov_class:" + lv["level"])}>'
                     f'<div class="row between">{ui.class_badge(lv["level"])}<span class="muted" style="font-size:12px">{lv["columns"]} columns</span></div>'
                     f'<div class="stat-val">{lv["assets"]}<small>assets</small></div><div class="stat-sub">{ui.e(lv["summary"])}</div></div>')
    ui.render(ui.stat_grid(cards, 5))
    f = cat.asset_frame()
    d = f[f["classification"] == selected].sort_values(["group", "name"])
    meta = CLASSIFICATIONS[selected]
    left, right = st.columns([2.1, 1], gap="medium")
    with left:
        with ui.card("gov_class_table"):
            rows = [ui.tr([ui.asset_cell(r), ui.e(r["asset_type"]), ui.chip(r["domain"], "violet"), ui.person(r["owner_name"], None, "sm"),
                           (str(r["pii_column_count"]) if r["pii_column_count"] else '<span class="subtle">—</span>', "num")], target=f"asset:{r['asset_id']}:governance")
                    for r in (repo.record(x) for x in d.to_dict("records"))]
            ui.render(ui.ctitle(f"{selected} assets", meta["summary"], "lock", count=len(d))
                      + f'<div class="mt-12">{ui.table(["Asset", "Type", "Domain", "Owner", ("PII columns", "num")], rows)}</div>')
    with right:
        with ui.card("gov_class_side", height="stretch"):
            pii = gov.pii_columns()
            by_asset = pii[pii["group"] == "Dataset"].groupby(["asset_id", "asset_name"]).agg(columns=("name", list)).reset_index().sort_values("asset_name")
            rows = [ui.row(ui.e(r["asset_name"]), f'<span class="mono">{ui.e(", ".join(r["columns"][:3]))}{" …" if len(r["columns"]) > 3 else ""}</span>',
                           ui.tone_tile("lock", "serious", "s32"), ui.badge(str(len(r["columns"])), "serious"), target=f"asset:{r['asset_id']}:columns") for r in by_asset.to_dict("records")]
            ui.render(ui.ctitle("Handling rules", selected, "info") + f'<p class="mt-12">{ui.e(meta["handling"])}</p>'
                      + f'<div class="section-label mt-16">Datasets holding personal data <span class="ct-count" style="letter-spacing:0">{len(by_asset)}</span></div>'
                      + f'<div class="mt-4">{ui.rowlist(rows)}</div>')


# ---------------------------------------------------------------- glossary
def _term_detail(term_id: str) -> str:
    t = gov.term(term_id)
    if not t:
        return ui.empty("Select a term", "Choose a business term to see its definition and where it is used.", "book")
    datasets = cat.assets_by_ids(t["dataset_ids"])
    synonyms = "".join(ui.chip(s.strip()) for s in t["synonyms"].split(";") if s.strip())
    cols = "".join(f'<a class="chip blue mono"{ui.goto("column:" + ref)}>{ui.e(cat.qualified(ref))}</a>' for ref in t["column_refs"])
    approved = cat.fmt_date(t["approved_on"]) if t["approved_on"] is not None else "Not yet approved"
    return (f'<div class="row between top"><div><div class="row gap-8">{ui.badge(t["status"], _TERM_TONE.get(t["status"], "neutral"))}{ui.chip(t["domain"], "violet")}</div>'
            f'<h3 class="ink mt-8" style="font-size:19px;font-weight:650;letter-spacing:-.02em">{ui.e(t["term"])}</h3></div>{ui.btn("", "clear:term", "ghost sm", "x", title="Close")}</div>'
            f'<div class="section-label mt-16">Business definition</div><p class="mt-8" style="font-size:14px;line-height:1.6;color:var(--ink)">{ui.e(t["definition"])}</p>'
            f'<div class="mt-16">' + ui.kv_list([("Synonyms", f'<div class="row wrap gap-6">{synonyms}</div>'), ("Business owner", ui.person(t["owner_name"], None, "sm")),
                                                 ("Approval status", ui.badge(t["status"], _TERM_TONE.get(t["status"], "neutral")) + f' <span class="muted">{ui.e(approved)}</span>')]) + "</div>"
            f'<div class="section-label mt-16">Related datasets <span class="ct-count" style="letter-spacing:0">{len(datasets)}</span></div>'
            f'<div class="mt-4">{ui.rowlist(ui.asset_row(x, x["technical_name"], ui.cert_badge(x["certification_status"])) for x in datasets)}</div>'
            f'<div class="section-label mt-16">Related columns <span class="ct-count" style="letter-spacing:0">{len(t["column_refs"])}</span></div><div class="row wrap gap-6 mt-8">{cols}</div>')


def _glossary() -> None:
    ss = st.session_state
    all_terms = gov.glossary()
    left, right = st.columns([1.15, 1.25], gap="medium")
    with left:
        with ui.card("gov_terms", height="stretch"):
            ui.render(ui.ctitle("Business glossary", "Agreed definitions of the terms used across the bank", "book", count=len(all_terms)))
            find, dom = st.columns([1.5, 1], gap="small")
            with find:
                query = st.text_input("Search terms", key="p_gloss_query", placeholder="Search terms, definitions and synonyms", label_visibility="collapsed")
            with dom:
                domain = st.selectbox("Domain", ["All domains"] + sorted(all_terms["domain"].unique()), key="p_gloss_domain", label_visibility="collapsed")
            status = ui.state("gloss_status", "All")
            ui.render(ui.pills("gloss_status", [("All", "All"), ("Approved", "Approved"), ("Under Review", "Under review"), ("Draft", "Draft")], status))
            terms = gov.glossary(query or "", None if domain == "All domains" else domain, status)
            tokens = (query or "").lower().split()
            rows = [ui.row(ui.highlight(t["term"], tokens), ui.highlight(t["definition"], tokens), ui.tone_tile("book", "violet", "s32"),
                           ui.badge(t["status"], _TERM_TONE.get(t["status"], "neutral")), target=f"term:{t['term_id']}", chevron=True).replace(
                               'class="rl-row"', f'class="rl-row" style="{"background:var(--primary-soft)" if t["term_id"] == ss.get("term_id") else ""}"')
                    for t in terms.to_dict("records")]
            ui.render(ui.rowlist(rows) if rows else ui.empty("No terms match", "Try a different search or domain.", "search"))
    with right:
        with ui.card("gov_term_detail", height="stretch"):
            term_id = ss.get("term_id") or (all_terms.iloc[0]["term_id"] if len(all_terms) else None)
            ui.render(_term_detail(term_id))


# ---------------------------------------------------------------- certification
def _certification() -> None:
    summary = gov.certification_summary()
    selected = ui.state("gov_cert", "All")
    cards = [ui.stat(s["status"], str(s["count"]), "datasets", plain=True, icon_name=s["icon"], target=f"set:gov_cert:{s['status']}", active=selected == s["status"],
                     tone=s["tone"] if s["tone"] in ("good", "critical") else "") for s in summary]
    cards.insert(0, ui.stat("All datasets", str(sum(s["count"] for s in summary)), "in the certification register", plain=True, icon_name="database", target="set:gov_cert:All", active=selected == "All"))
    ui.render(ui.stat_grid(cards, 5))
    reg = gov.certification_register()
    if selected != "All":
        reg = reg[reg["certification_status"] == selected]
    with ui.card("gov_cert_table"):
        rows = []
        for r in (repo.record(x) for x in reg.to_dict("records")):
            if r["certification_expires"] is None:
                expires = '<span class="subtle">—</span>'
            else:
                days = r["days_to_expiry"]
                note = f"expired {cat.rel_time(r['certification_expires'])}" if days is not None and days < 0 else f"in {int(days)} days"
                tone = "critical" if days is not None and days < 0 else ("warning" if days is not None and days < 90 else "neutral")
                expires = f'{ui.e(cat.fmt_date(r["certification_expires"]))} {ui.badge(note, tone)}'
            rows.append(ui.tr([ui.asset_cell(r), ui.cert_badge(r["certification_status"]), ui.e(cat.fmt_date(r["certified_on"])), ui.person(r["certified_by_name"], None, "sm") if r["certified_by_name"] else '<span class="subtle">—</span>',
                               expires, ui.quality_cell(r["dq_score"], r["dq_status"]), ui.lineage_badge(r["lineage_status"])], target=f"asset:{r['asset_id']}:governance"))
        ui.render(ui.ctitle("Certification register", "Approval of datasets for business reporting and audit reliance", "badge-check", count=len(reg))
                  + f'<div class="mt-12">{ui.table(["Dataset", "Status", "Certified on", "Approver", "Expires", "Quality", "Lineage"], rows)}</div>')


_TABS = {"ownership": _ownership, "classification": _classification, "glossary": _glossary, "certification": _certification}


def render() -> None:
    tab = ui.state("gov_tab", "ownership")
    if tab not in _TABS:
        tab = "ownership"
    ui.render(ui.page_head("Governance", "Accountability, sensitivity, shared definitions and certification for the bank's data assets."))
    ui.render(ui.tabs([("ownership", "Ownership", "users"), ("classification", "Data Classification", "lock"), ("glossary", "Business Glossary", "book"),
                       ("certification", "Certification", "badge-check")], tab, "gov:"))
    _TABS[tab]()
