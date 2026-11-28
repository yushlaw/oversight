"""A data quality rule, in a dialog: its check, result, linked issue, sample exceptions and SQL.

Opened by a `rule:<id>` target from anywhere — the workspace, the dataset
detail page, a notification — and shown over whatever page is on screen.
"""
from __future__ import annotations

import streamlit as st

from components import ui
from services import catalogue_service as cat
from services import quality_service as dq


def detail(rule_id: str) -> str:
    r = dq.rule(rule_id)
    if not r:
        return ui.empty("Rule not found", "It may have been removed from the rule register.", "shield-check")
    exc = dq.exceptions(rule_id)
    issue = dq.issue_for_rule(rule_id)
    tone = {"Pass": "good", "Warning": "warning", "Fail": "critical"}[r["status"]]
    head = (f'<div class="row gap-8 wrap">{ui.rule_badge(r["status"])}{ui.severity_badge(r["severity"])}{ui.chip(r["dimension"])}</div>'
            f'<h3 class="ink mt-8" style="font-size:17px;font-weight:640;letter-spacing:-.012em">{ui.e(r["name"])}</h3>'
            f'<div class="muted mono" style="font-size:12px">{ui.e(r["rule_id"])}</div>'
            f'<p class="mt-12" style="font-size:13px">{ui.e(r["description"])}</p>')
    compare = (f'<div class="flow mt-12"><div class="flow-box grow"><div class="fb-k">Expected condition</div><div class="ink" style="font-weight:540">{ui.e(r["expected_condition"])}</div></div>'
               f'<div class="flow-box grow" style="background:var(--{tone}-bg);border-color:transparent"><div class="fb-k" style="color:var(--{tone}-ink)">Actual result</div>'
               f'<div style="font-weight:600;color:var(--{tone}-ink)">{ui.e(r["actual_result"])}</div></div></div>')
    # four decimals, trimmed: 99.9994% must not round up to a reassuring 100%
    pass_rate = ("%.4f" % r["pass_rate"]).rstrip("0").rstrip(".")
    facts = ui.kv_list([
        ("Dataset", f'<a class="link"{ui.goto("asset:" + r["asset_id"])}>{ui.e(r["asset_name"])}</a>'),
        ("Column", f'<span class="mono">{ui.e(r["column_name"])}</span>' if r["column_name"] else '<span class="muted">Whole dataset</span>'),
        ("Pass rate", f'<div class="row gap-8"><span class="num" style="font-weight:620">{pass_rate}%</span>{ui.meter(r["pass_rate"], tone)}'
                      f'<span class="muted nowrap" style="font-size:12px">threshold {r["threshold"]:g}%</span></div>'),
        ("Records", f'{r["records_checked"]:,} checked · <b style="color:var(--{tone}-ink)">{r["records_failed"]:,} failed</b>'),
        ("Last execution", f'{ui.e(cat.fmt_datetime(r["last_executed"]))} <span class="muted">({ui.e(cat.rel_time(r["last_executed"]))})</span>'),
        ("Issue owner", ui.person(r["owner_name"], None, "sm")),
    ])
    linked = ""
    if issue:
        resolution = f'<div class="mt-8"><b>Resolution:</b> {ui.e(issue["resolution"])}</div>' if issue["resolution"] else ""
        issue_tone = "good" if issue["status"] == "Resolved" else ("critical" if issue["severity"] in ("Critical", "High") else "warning")
        linked = ('<div class="section-label mt-16">Linked issue</div><div class="mt-8">'
                  + ui.callout(ui.e(issue["description"]) + resolution, issue_tone, title=f'{issue["issue_id"]} · {issue["title"]} · {issue["status"]}') + "</div>")
    samples = ""
    if len(exc):
        rows = [ui.tr([f'<span class="mono" style="font-size:12px">{ui.e(x["record_key"])}</span>', ui.e(x["observed_value"]), f'<span class="muted">{ui.e(x["expected_value"])}</span>'])
                for x in exc.to_dict("records")]
        samples = (f'<div class="section-label mt-16">Sample exceptions <span class="ct-count" style="letter-spacing:0">{len(exc)} of {r["records_failed"]:,}</span></div>'
                   f'<div class="mt-8">{ui.table(["Record", "Observed", "Expected"], rows, "compact", inset=True)}</div>')
    elif r["status"] == "Pass":
        samples = f'<div class="mt-16">{ui.callout("This rule is passing — there are no exceptions to review.", "good")}</div>'
    sql = f'<div class="section-label mt-16">Validation query</div><div class="mt-8">{ui.code(r["check_sql"])}</div>'
    actions = (f'<div class="row gap-8 mt-16">{ui.btn("Load dataset", "asset:" + r["asset_id"], "primary sm", "lineage")}'
               f'{ui.btn("All rules for this dataset", "detail:" + r["asset_id"] + ":quality", "sm", "shield-check")}'
               f'{ui.btn("Impact", "impact:" + r["asset_id"], "sm", "target")}</div>')
    return head + compare + f'<div class="mt-12">{facts}</div>' + linked + samples + sql + actions


def _dismissed() -> None:
    st.session_state.rule_id = None


@st.dialog("Data quality rule", width="medium", on_dismiss=_dismissed)
def show(rule_id: str) -> None:
    ui.render(detail(rule_id))
