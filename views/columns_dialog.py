"""The workspace's Columns card, expanded: every column with what profiling found in it.

Opened from the card's size buttons (`set:ws_cols:large` / `set:ws_cols:full`) and shown
in a dialog over the workspace; assets/styles.css sizes the dialog from the container key.
"""
from __future__ import annotations

import re
from datetime import date

import streamlit as st

from components import ui
from config import ASSET_TYPES
from services import catalogue_service as cat

SIZES = ("large", "full")


def _scale(data_type: str) -> int:
    m = re.search(r",\s*(\d+)\)", data_type)
    return int(m.group(1)) if m else 0


def _n(value: float, scale: int) -> str:
    return f"{value:,.{min(max(scale, 1), 4)}f}"


def _range(p: dict) -> str:
    if p["is_masked"]:
        return ui.badge("Masked", "serious", "lock", title="Personal data: values are not shown")
    if p["min_value"] and p["kind"] in ("number", "date", "identifier"):
        return f'<div class="cp-range"><span class="mono">{ui.e(p["min_value"])}</span><i>to</i><span class="mono">{ui.e(p["max_value"])}</span></div>'
    if p["kind"] == "boolean":
        return '<span class="muted">true / false</span>'
    if p["min_length"] is None:
        return '<span class="subtle">—</span>'
    chars = f'{p["min_length"]}' if p["min_length"] == p["max_length"] else f'{p["min_length"]}–{p["max_length"]}'
    return f'<span class="num">{chars}</span> <span class="muted">characters</span>'


def _stats(p: dict, scale: int) -> str:
    if p["kind"] == "number":
        items = [("Mean", _n(p["mean"], scale)), ("Median", _n(p["median"], scale)), ("Std dev", _n(p["std_dev"], scale))]
    elif p["kind"] in ("category", "boolean"):
        rows = "".join(f'<div class="cp-top"><span class="mono truncate" title="{ui.e(v)}">{ui.e(v)}</span>{ui.meter(share * 100, thin=True)}'
                       f'<b class="num">{share * 100:.1f}%</b></div>' for v, share in p["top"][:3])
        more = f'<div class="subtle" style="font-size:11.5px">+ {p["distinct_count"] - 3} more values</div>' if p["distinct_count"] > 3 else ""
        return f'<div class="cp-tops">{rows}{more}</div>'
    elif p["kind"] == "date" and p["min_value"]:
        span = (date.fromisoformat(p["max_value"][:10]) - date.fromisoformat(p["min_value"][:10])).days
        items = [("Span", f"{span / 365.25:.1f} years" if span >= 730 else f"{span:,} days")]
    else:
        items = [("Avg length", f'{p["avg_length"]:g} characters')] if p["avg_length"] is not None else []
    return '<div class="cp-kv">' + "".join(f"<div><span>{k}</span><b class=\"num\">{ui.e(v)}</b></div>" for k, v in items) + "</div>"


def detail(asset_id: str, size: str) -> str:
    a = cat.get_asset(asset_id)
    cols = cat.columns_for(asset_id)
    profiles = cat.column_profiles(asset_id)
    meta = ASSET_TYPES[a["asset_type"]]
    rows_n = a["row_count"] or 0
    filled = [1 - p["null_count"] / p["row_count"] for p in profiles.values() if p["row_count"]]
    other = "large" if size == "full" else "full"
    toggle = ui.btn("", f"set:ws_cols:{other}", "sm", "maximize" if other == "full" else "minimize",
                    title="Full screen" if other == "full" else "Exit full screen")
    facts = "".join(f"<div><b>{v}</b><span>{k}</span></div>" for k, v in (
        ("rows", ui.e(cat.compact(rows_n))), ("columns", len(cols)), ("hold personal data", int(cols["is_pii"].sum())),
        ("complete on average", f"{sum(filled) / len(filled) * 100:.1f}%" if filled else "—")))
    head = (f'<div class="cp-head">{ui.tile(meta["icon"], meta["fg"], meta["bg"], "s44", "solid")}'
            f'<div class="cp-id"><h3>{ui.e(a["name"])}</h3><div class="mono muted">{ui.e(a["technical_name"])}</div></div>'
            f'<div class="cp-facts">{facts}</div>{toggle}</div>')

    body = []
    for c in cols.to_dict("records"):
        p = profiles.get(c["column_id"])
        flags = (ui.badge("PK", "info", "key") if c["is_primary_key"] else "") + (ui.badge("PII", "serious", "lock") if c["is_pii"] else "")
        name = (f'<div class="row gap-6"><span class="mono t-name">{ui.e(c["name"])}</span>{flags}</div>'
                f'<div class="t-sub">{ui.e(c["description"])}</div>')
        dtype = (f'<span class="mono">{ui.e(c["data_type"])}</span>'
                 f'<div class="t-sub">{"nullable" if c["is_nullable"] else "not null"}</div>')
        if not p or not p["row_count"]:
            body.append(ui.tr([(f'<span class="subtle num">{c["ordinal"]}</span>', "num"), name, dtype, ('<span class="subtle">Not profiled</span>', "cp-none")]))
            continue
        pct = (1 - p["null_count"] / p["row_count"]) * 100
        tone = "good" if pct >= 99 else ("warning" if pct >= 90 else "critical")
        complete = (f'<div class="row gap-8"><b class="num">{pct:.1f}%</b>{ui.meter(pct, tone, thin=True)}</div>'
                    f'<div class="t-sub">{p["null_count"]:,} null{"" if p["null_count"] == 1 else "s"}</div>')
        unique = p["distinct_count"] / max(p["row_count"] - p["null_count"], 1) * 100
        distinct = (f'<b class="num">{ui.e(cat.compact(p["distinct_count"]) if p["distinct_count"] >= 10000 else format(p["distinct_count"], ","))}</b>'
                    f'<div class="t-sub">{"unique" if unique >= 99.95 else (f"{unique:.1f}% unique" if unique >= 0.1 else "repeating")}</div>')
        samples = "".join(f'<code class="inl">{ui.e(s)}</code>' for s in p["samples"][:4])
        body.append(ui.tr([(f'<span class="subtle num">{c["ordinal"]}</span>', "num"), name, dtype, complete, distinct, _range(p),
                           _stats(p, _scale(c["data_type"])), f'<div class="cp-samples">{samples}</div>']))
    table = ui.table([("#", "num"), "Column", "Type", "Completeness", "Distinct values", "Range", "Statistics", "Sample values"], body, "cp-table", inset=True)
    note = ('<div class="cp-note">Profile of the full table as of its last refresh. Personal data is masked: '
            "its values, range and samples are not shown.</div>")
    return head + table + note


def _dismissed() -> None:
    st.session_state.pop("ui_ws_cols", None)


@st.dialog("Columns", width="large", on_dismiss=_dismissed)
def show(asset_id: str, size: str) -> None:
    with st.container(key=f"cols_{size if size in SIZES else SIZES[0]}"):
        ui.render(detail(asset_id, size))
