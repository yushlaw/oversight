"""HTML building blocks for the design system in assets/styles.css.

Views compose these into strings and hand them to `render()`. Anything that
navigates carries a `data-goto` attribute; the navigation bridge
(components/bridge.py) turns a click on it into a router call without a page
reload. All dynamic text must go through `e()`.
"""
from __future__ import annotations

import hashlib
import html
import re
from typing import Iterable, Sequence

import streamlit as st

from components import icons
from config import (ASSET_TYPES, ASSETS_DIR, CERTIFICATIONS, CLASSIFICATIONS, CRITICALITY_TONE, DQ_STATUS_TONE,
                    RULE_STATUS_TONE, SEVERITY_TONE)

_AVATAR_COLORS = [("#1D4ED8", "#E4EDFE"), ("#6D28D9", "#EFE9FE"), ("#0A7A70", "#DDF5F1"), ("#A8540A", "#FCEBD5"),
                  ("#B0195A", "#FBE6EF"), ("#075E91", "#E0F0FA"), ("#3F6B0D", "#EAF5D8"), ("#9A3412", "#FDE8DD")]


# ---------------------------------------------------------------- core
def e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def render(markup: str) -> None:
    st.html(f'<div class="dih">{markup}</div>')


@st.cache_resource(show_spinner=False)
def _stylesheet(modified: float) -> str:
    return (ASSETS_DIR / "styles.css").read_text(encoding="utf-8") + "\n" + icons.mask_css()


def inject_css() -> None:
    # keyed on the file's modification time so stylesheet edits show up without a restart
    st.html(f"<style>{_stylesheet((ASSETS_DIR / 'styles.css').stat().st_mtime)}</style>")


def state(key: str, default=None):
    """UI state set from HTML controls through `set:<key>:<value>` targets."""
    return st.session_state.get(f"ui_{key}", default)


def card(key: str, height: str | int = "content"):
    """A card that can hold widgets and charts as well as HTML. `height='stretch'` equalises a row."""
    return st.container(key=f"card_{key}", height=height)


def goto(target: str | None) -> str:
    if not target:
        return ""
    return f' data-goto="{e(target)}" role="button" tabindex="0"'


def icon(name: str, size: int | None = None, cls: str = "", color: str | None = None) -> str:
    style = "".join([f"font-size:{size}px;" if size else "", f"color:{color};" if color else ""])
    return f'<i class="ic ic-{name} {cls}"' + (f' style="{style}"' if style else "") + "></i>"


# ---------------------------------------------------------------- small pieces
def badge(text, tone: str = "neutral", icon_name: str | None = None, cls: str = "", title: str | None = None) -> str:
    ic = icon(icon_name) if icon_name else ""
    tip = f' title="{e(title)}"' if title else ""
    return f'<span class="badge t-{tone} {cls}"{tip}>{ic}{e(text)}</span>'


def dot(tone: str = "neutral") -> str:
    return f'<span class="dot t-{tone}"></span>'


def chip(text, color: str = "", target: str | None = None, icon_name: str | None = None, cls: str = "") -> str:
    ic = icon(icon_name) if icon_name else ""
    return f'<span class="chip {color} {cls}"{goto(target)}>{ic}{e(text)}</span>'


def chips(values: Iterable[str], limit: int = 4, color: str = "", first_color: str | None = None) -> str:
    values = list(values)
    out = [chip(v, first_color if (i == 0 and first_color) else color) for i, v in enumerate(values[:limit])]
    if len(values) > limit:
        out.append(f'<span class="chip" title="{e(", ".join(values[limit:]))}">+{len(values) - limit}</span>')
    return "".join(out)


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s\-]+", name.strip()) if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper() if parts else "?"


def avatar(name: str | None, size: str = "") -> str:
    if not name:
        return f'<span class="avatar none {size}">{icon("user")}</span>'
    fg, bg = _AVATAR_COLORS[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(_AVATAR_COLORS)]
    return f'<span class="avatar {size}" style="--av-fg:{fg};--av-bg:{bg}" title="{e(name)}">{e(initials(name))}</span>'


def person(name: str | None, sub: str | None = None, size: str = "", unassigned: str = "Unassigned") -> str:
    if not name:
        return (f'<div class="person">{avatar(None, size)}<div><div class="p-name" style="color:var(--critical-ink)">{e(unassigned)}</div>'
                + (f'<div class="p-sub">{e(sub)}</div>' if sub else "") + "</div></div>")
    return (f'<div class="person">{avatar(name, size)}<div style="min-width:0"><div class="p-name truncate">{e(name)}</div>'
            + (f'<div class="p-sub truncate">{e(sub)}</div>' if sub else "") + "</div></div>")


def tile(icon_name: str, fg: str | None = None, bg: str | None = None, size: str = "", cls: str = "") -> str:
    style = "".join([f"--fg:{fg};" if fg else "", f"--bg:{bg};" if bg else ""])
    return f'<span class="tile {size} {cls}" style="{style}">{icon(icon_name)}</span>'


def type_tile(asset_type: str, size: str = "", cls: str = "") -> str:
    meta = ASSET_TYPES.get(asset_type, ASSET_TYPES["Warehouse Table"])
    return tile(meta["icon"], meta["fg"], meta["bg"], size, cls)


TONE_TILE = {
    "blue": ("#2563EB", "#EAF1FE"), "green": ("#0E9F4F", "#E6F6EC"), "teal": ("#0D8F84", "#E1F6F3"), "violet": ("#7C3AED", "#F0EAFE"),
    "amber": ("#C27C00", "#FFF4D9"), "rose": ("#D03A5F", "#FDEAEF"), "slate": ("#475569", "#EEF2F7"),
    "good": ("#0E9F4F", "#E6F6EC"), "warning": ("#C27C00", "#FFF4D9"), "serious": ("#D4601F", "#FFEEE3"), "critical": ("#D03334", "#FDEAEA"),
    "info": ("#2563EB", "#EAF1FE"), "neutral": ("#64748B", "#F1F4F8"),
}


def tone_tile(icon_name: str, tone: str = "blue", size: str = "") -> str:
    fg, bg = TONE_TILE.get(tone, TONE_TILE["blue"])
    return tile(icon_name, fg, bg, size)


# ---------------------------------------------------------------- domain badges
def cert_badge(status: str | None, lg: bool = False) -> str:
    if not status or status == "N/A":
        return ""
    meta = CERTIFICATIONS.get(status, {"tone": "neutral", "icon": "minus-circle"})
    return badge(status.replace(" Certification", "") if status == "Pending Certification" else status.replace("Certification ", ""),
                 meta["tone"], meta["icon"], "lg" if lg else "", title=status)


def class_badge(level: str | None) -> str:
    if not level:
        return ""
    tone = CLASSIFICATIONS.get(level, {}).get("tone", "neutral")
    return badge(level, tone, "lock" if tone in ("serious", "critical", "warning") else None)


def dq_badge(status: str | None) -> str:
    if not status:
        return ""
    icon_name = {"Passing": "check-circle", "Warning": "alert", "Failing": "x-circle"}.get(status)
    return badge(status, DQ_STATUS_TONE.get(status, "neutral"), icon_name)


def rule_badge(status: str) -> str:
    return badge(status, RULE_STATUS_TONE.get(status, "neutral"), {"Pass": "check-circle", "Warning": "alert", "Fail": "x-circle"}.get(status))


def severity_badge(severity: str) -> str:
    return badge(severity, SEVERITY_TONE.get(severity, "neutral"))


def crit_badge(criticality: str | None) -> str:
    return badge(criticality, CRITICALITY_TONE.get(criticality, "neutral")) if criticality else ""


def lineage_badge(status: str) -> str:
    tone, ic = {"Complete": ("good", "check-circle"), "Incomplete": ("warning", "alert"), "Missing": ("critical", "unlink")}.get(status, ("neutral", None))
    return badge(status, tone, ic)


def refresh_badge(status: str) -> str:
    tone, ic = {"Succeeded": ("good", "check-circle"), "Failed": ("critical", "x-circle"), "Stale": ("warning", "clock"), "Disabled": ("neutral", "minus-circle")}.get(status, ("neutral", None))
    return badge(status, tone, ic)


def score_tone(score) -> str:
    if score is None:
        return "neutral"
    return "good" if score >= 98 else ("warning" if score >= 95 else "critical")


def quality_cell(score, status: str | None = None) -> str:
    if score is None:
        return '<span class="subtle">Not monitored</span>'
    tone = {"Failing": "critical", "Warning": "warning"}.get(status or "", score_tone(score))
    pct = max(0.0, min(100.0, (score - 85) / 15 * 100))     # the meter spans 85-100, where scores actually live
    return (f'<div class="row gap-8" style="min-width:120px"><span class="num ink" style="font-weight:600;width:44px">{score:.1f}%</span>'
            f'<span class="meter t-{tone}"><span style="--w:{pct:.0f}%"></span></span></div>')


def delta(text: str, direction: str = "neutral", up: bool | None = None, pill: bool = False) -> str:
    """direction: good | bad | neutral. `up` picks the arrow."""
    arrow = "" if up is None else icon("arrow-up" if up else "arrow-down")
    return f'<span class="delta {direction} {"pill" if pill else ""}">{arrow}{e(text)}</span>'


def pct_delta(value: float | None, good_when_up: bool = True, pill: bool = False, suffix: str = "%") -> str:
    if value is None:
        return '<span class="delta">—</span>'
    if abs(value) < 0.05:
        return delta(f"0{suffix}", "neutral", None, pill)
    good = (value > 0) == good_when_up
    return delta(f"{abs(value):.1f}{suffix}".replace(".0%", "%"), "good" if good else "bad", value > 0, pill)


# ---------------------------------------------------------------- structure
def page_head(title: str, sub: str | None = None, actions: str = "", crumbs: Sequence[tuple[str, str | None]] | None = None) -> str:
    crumb_html = ""
    if crumbs:
        parts = []
        for i, (label, target) in enumerate(crumbs):
            last = i == len(crumbs) - 1
            parts.append(f'<a class="{"here" if last else ""}"{goto(target)}>{e(label)}</a>')
        crumb_html = f'<div class="crumbs">{icon("home")}' + icon("chevron-right").join(parts) + "</div>"
    return (f'{crumb_html}<div class="page-head"><div><h1>{e(title)}</h1>' + (f'<div class="ph-sub">{e(sub)}</div>' if sub else "")
            + f'</div><div class="ph-actions">{actions}</div></div>')


def ctitle(title: str, sub: str | None = None, icon_name: str | None = None, action: tuple[str, str] | None = None,
           count: int | None = None, right: str = "") -> str:
    ic = icon(icon_name, cls="ct-icon") if icon_name else ""
    n = f'<span class="ct-count">{count}</span>' if count is not None else ""
    act = link(action[0], action[1]) if action else right
    return (f'<div class="ctitle"><div class="ct-main">{ic}<div style="min-width:0"><h3>{e(title)} {n}</h3>'
            + (f'<div class="ct-sub">{e(sub)}</div>' if sub else "") + f"</div></div>{act}</div>")


def link(label: str, target: str, icon_name: str | None = "arrow-right") -> str:
    return f'<a class="link"{goto(target)}>{e(label)}{icon(icon_name) if icon_name else ""}</a>'


def btn(label: str, target: str, kind: str = "", icon_name: str | None = None, size: str = "", title: str | None = None) -> str:
    tip = f' title="{e(title)}"' if title else ""
    body = (icon(icon_name) if icon_name else "") + (e(label) if label else "")
    return f'<a class="btn {kind} {size} {"icon" if not label else ""}"{goto(target)}{tip}>{body}</a>'


def tabs(options: Sequence[tuple], active: str, prefix: str, small: bool = False) -> str:
    """options: (key, label[, icon[, count]]). Clicking navigates to `<prefix><key>`."""
    out = []
    for opt in options:
        key, label = opt[0], opt[1]
        ic = icon(opt[2]) if len(opt) > 2 and opt[2] else ""
        n = f'<span class="tab-n">{opt[3]}</span>' if len(opt) > 3 and opt[3] is not None else ""
        out.append(f'<a class="tab {"is-active" if key == active else ""}"{goto(prefix + key)}>{ic}{e(label)}{n}</a>')
    return f'<div class="tabs {"sm" if small else ""}">{"".join(out)}</div>'


def seg(key: str, options: Sequence[tuple | str], active: str, blue: bool = False) -> str:
    """Segmented control bound to `ui.state(key)`."""
    out = []
    for opt in options:
        value, label = (opt, opt) if isinstance(opt, str) else (opt[0], opt[1])
        ic = icon(opt[2]) if not isinstance(opt, str) and len(opt) > 2 and opt[2] else ""
        out.append(f'<a class="seg-opt {"is-active" if value == active else ""}"{goto(f"set:{key}:{value}")}>{ic}{e(label)}</a>')
    return f'<div class="seg {"blue" if blue else ""}">{"".join(out)}</div>'


def pills(key: str, options: Sequence[tuple | str], active: str | None) -> str:
    """Pill filter bound to `ui.state(key)`. options: value | (value, label[, count[, icon]])."""
    out = []
    for opt in options:
        value, label = (opt, opt) if isinstance(opt, str) else (opt[0], opt[1])
        n = f'<span class="pill-n">{opt[2]}</span>' if not isinstance(opt, str) and len(opt) > 2 and opt[2] is not None else ""
        ic = icon(opt[3]) if not isinstance(opt, str) and len(opt) > 3 and opt[3] else ""
        out.append(f'<a class="pill {"is-active" if value == active else ""}"{goto(f"set:{key}:{value}")}>{ic}{e(label)}{n}</a>')
    return f'<div class="pills">{"".join(out)}</div>'


def kv(label: str, value_html: str) -> str:
    return f'<div class="kv"><div class="k">{e(label)}</div><div class="v">{value_html}</div></div>'


def kv_grid(items: Sequence[tuple[str, str]], cols: int = 3) -> str:
    return f'<div class="kv-grid" style="--cols:{cols}">' + "".join(kv(k, v) for k, v in items) + "</div>"


def kv_list(items: Sequence[tuple[str, str]]) -> str:
    return '<div class="kv-list">' + "".join(f'<div class="kvl"><div class="k">{e(k)}</div><div class="v">{v}</div></div>' for k, v in items) + "</div>"


def meter(pct: float, tone: str = "", thin: bool = False) -> str:
    return f'<span class="meter {"t-" + tone if tone else ""} {"thin" if thin else ""}"><span style="--w:{max(0, min(100, pct)):.1f}%"></span></span>'


def ring(pct: float, value_html: str, caption: str = "", fill: str | None = None, cls: str = "") -> str:
    style = f"--p:{max(0, min(100, pct)):.1f};" + (f"--fill:{fill};" if fill else "")
    cap = f'<div class="ring-cap">{e(caption)}</div>' if caption else ""
    return f'<div class="ring {cls}" style="{style}"><div><div class="ring-val">{value_html}</div>{cap}</div></div>'


def barlist(rows: Sequence[dict], label_w: int = 150, tone: str = "") -> str:
    """rows: label, value (text), pct (0-100), optional target / tone / prefix (html)."""
    out = []
    for r in rows:
        out.append(f'<div class="bl-row" style="--label-w:{label_w}px"{goto(r.get("target"))}>'
                   f'<div class="bl-label">{r.get("prefix", "")}<span class="truncate" title="{e(r["label"])}">{e(r["label"])}</span></div>'
                   f'{meter(r["pct"], r.get("tone", tone))}<div class="bl-val">{e(r["value"])}</div></div>')
    return f'<div class="barlist">{"".join(out)}</div>'


def stat(label: str, value: str, sub: str | None = None, tone: str = "", target: str | None = None, active: bool = False,
         icon_name: str | None = None, plain: bool = False, small: str | None = None) -> str:
    ic = icon(icon_name) if icon_name else ""
    sm = f"<small>{e(small)}</small>" if small else ""
    return (f'<div class="stat {"t-" + tone if tone else ""} {"is-active" if active else ""} {"plain" if plain else ""}"{goto(target)}>'
            f'<div class="stat-label">{ic}{e(label)}</div><div class="stat-val">{value}{sm}</div>'
            + (f'<div class="stat-sub">{sub}</div>' if sub else "") + "</div>")


def stat_grid(stats_html: Sequence[str], cols: int = 4) -> str:
    return f'<div class="stat-grid" style="--cols:{cols}">{"".join(stats_html)}</div>'


def callout(body_html: str, tone: str = "info", icon_name: str | None = None, title: str | None = None) -> str:
    default_icon = {"info": "info", "warning": "alert", "critical": "alert", "serious": "alert", "good": "check-circle", "neutral": "info"}.get(tone, "info")
    head = f'<div class="c-title">{e(title)}</div>' if title else ""
    return f'<div class="callout t-{tone}">{icon(icon_name or default_icon)}<div>{head}<div class="c-body">{body_html}</div></div></div>'


def empty(title: str, text: str = "", icon_name: str = "search", action: str = "") -> str:
    return (f'<div class="empty">{tile(icon_name, size="s44")}<div class="e-title">{e(title)}</div><div>{e(text)}</div>'
            + (f'<div class="mt-12">{action}</div>' if action else "") + "</div>")


def code(text: str | None, dark: bool = False) -> str:
    return f'<pre class="code {"dark" if dark else ""}">{e(text or "")}</pre>'


# ---------------------------------------------------------------- assets
def asset_cell(a: dict, sub: str | None = None, size: str = "s32", mono_sub: bool = True) -> str:
    sub_text = sub if sub is not None else a.get("technical_name", "")
    return (f'<div class="asset-cell">{type_tile(a["asset_type"], size)}<div class="ac-body"><div class="t-name truncate">{e(a["name"])}</div>'
            f'<div class="t-sub truncate {"mono" if mono_sub and sub is None else ""}">{e(sub_text)}</div></div></div>')


def asset_row(a: dict, sub: str | None = None, meta: str = "", target: str | None = None, prefix: str = "", chevron: bool = True) -> str:
    sub_text = sub if sub is not None else f'{a["asset_type"]} · {a.get("domain") or ""}'
    tgt = target or f'asset:{a["asset_id"]}'
    return (f'<div class="rl-row"{goto(tgt)}>{prefix}{type_tile(a["asset_type"], "s32")}<div class="rl-body"><div class="rl-title">{e(a["name"])}</div>'
            f'<div class="rl-sub">{e(sub_text)}</div></div><div class="rl-meta">{meta}</div>'
            + (icon("chevron-right", cls="rl-chev") if chevron else "") + "</div>")


def row(title_html: str, sub_html: str = "", lead: str = "", meta: str = "", target: str | None = None, chevron: bool = False) -> str:
    return (f'<div class="rl-row"{goto(target)}>{lead}<div class="rl-body"><div class="rl-title">{title_html}</div>'
            + (f'<div class="rl-sub">{sub_html}</div>' if sub_html else "") + f'</div><div class="rl-meta">{meta}</div>'
            + (icon("chevron-right", cls="rl-chev") if chevron else "") + "</div>")


def rowlist(rows: Iterable[str]) -> str:
    return f'<div class="rowlist">{"".join(rows)}</div>'


def table(headers: Sequence[str | tuple[str, str]], rows: Iterable[str], cls: str = "", inset: bool = False) -> str:
    """headers: label | (label, css class). rows: complete <tr> strings."""
    head = "".join(f'<th class="{h[1]}">{e(h[0])}</th>' if isinstance(h, tuple) else f"<th>{e(h)}</th>" for h in headers)
    return f'<div class="tbl-wrap {"inset" if inset else ""}"><table class="tbl {cls}"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def tr(cells: Sequence[str | tuple[str, str]], target: str | None = None, active: bool = False) -> str:
    tds = "".join(f'<td class="{c[1]}">{c[0]}</td>' if isinstance(c, tuple) else f"<td>{c}</td>" for c in cells)
    return f'<tr class="{"is-active" if active else ""}"{goto(target)}>{tds}</tr>'


def pager(key: str, page: int, pages: int, total: int, per_page: int, noun: str = "assets") -> str:
    if total == 0:
        return ""
    lo, hi = (page - 1) * per_page + 1, min(page * per_page, total)
    links = [f'<a class="{"off" if page <= 1 else ""}"{goto(f"set:{key}:{page - 1}")}>{icon("chevron-left")}</a>']
    for p in range(1, pages + 1):
        if pages > 7 and not (p <= 2 or p > pages - 2 or abs(p - page) <= 1):
            if links[-1] != "<span>…</span>":
                links.append("<span>…</span>")
            continue
        links.append(f'<a class="{"is-active" if p == page else ""}"{goto(f"set:{key}:{p}")}>{p}</a>')
    links.append(f'<a class="{"off" if page >= pages else ""}"{goto(f"set:{key}:{page + 1}")}>{icon("chevron-right")}</a>')
    return f'<div class="pager"><span>Showing {lo}–{hi} of {total} {e(noun)}</span><div class="pg">{"".join(links)}</div></div>'


# ---------------------------------------------------------------- text & micro-charts
def highlight(text: str | None, tokens: Sequence[str]) -> str:
    """Escape `text` and wrap case-insensitive token matches in <mark>."""
    text = "" if text is None else str(text)
    toks = sorted({t for t in tokens if t}, key=len, reverse=True)
    if not toks:
        return e(text)
    pattern = re.compile("|".join(re.escape(t) for t in toks), re.IGNORECASE)
    out, last = [], 0
    for m in pattern.finditer(text):
        out.append(e(text[last:m.start()]))
        out.append(f"<mark>{e(m.group(0))}</mark>")
        last = m.end()
    out.append(e(text[last:]))
    return "".join(out)


def sparkline(values: Sequence[float], color: str = "#2563EB", width: int = 74, height: int = 26, cls: str = "spark", zero: bool = False) -> str:
    """A tiny trend line as an <img> (inline SVG is stripped from st.html).

    `zero` anchors the scale at zero, which the filled area needs to be read as a quantity.
    """
    vals = [float(v) for v in values]
    if len(vals) < 2:
        return ""
    lo, hi = (0.0 if zero else min(vals)), max(vals)
    span = (hi - lo) or 1.0
    pad = 3.5
    pts = [(pad + i * (width - 2 * pad) / (len(vals) - 1), pad + (1 - (v - lo) / span) * (height - 2 * pad)) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{pts[0][0]:.1f},{height} {line} {pts[-1][0]:.1f},{height}"
    markup = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
              f'<polygon points="{area}" fill="{color}" opacity=".10"/>'
              f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
              f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.6" fill="{color}" stroke="#fff" stroke-width="1.4"/></svg>')
    return f'<img class="{cls}" alt="" width="{width}" height="{height}" src="{icons.data_uri(markup)}"/>'
