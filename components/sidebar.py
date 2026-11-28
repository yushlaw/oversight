"""Left navigation."""
from __future__ import annotations

import streamlit as st

from components import icons, router, ui
from config import APP_NAME, APP_TAGLINE, NAV_ITEMS, NAV_PERSONAL
from services import user_service


def render() -> None:
    active = router.active_nav()
    counts = {"favorites": len(user_service.favorite_ids())}
    # Minimised (the default) it is a rail of icons; assets/styles.css narrows the sidebar to match.
    mini = ui.state("side", "mini") == "mini"

    def item(view: str, label: str, icon_name: str) -> str:
        n = f'<span class="nav-n">{counts[view]}</span>' if counts.get(view) else ""
        return (f'<a class="nav-item {"is-active" if view == active else ""}"{ui.goto("view:" + view)} title="{ui.e(label)}">'
                f'{ui.icon(icon_name)}<span>{ui.e(label)}</span>{n}</a>')

    if mini:
        assist = item("assistant", "Ask Data Assistant", "sparkles")
        toggle = f'<a class="nav-item"{ui.goto("set:side:full")} title="Expand the menu">{ui.icon("chevron-right")}<span>Expand</span></a>'
    else:
        assist = f"""
      <div class="assist {'is-active' if active == 'assistant' else ''}">
        {ui.icon("sparkles", cls="a-ic")}
        <div class="a-title">Ask Data Assistant</div>
        <div class="a-text">Find datasets, trace a column to its source, or check what a change would break.</div>
        {ui.btn("Open assistant", "view:assistant", "soft sm block", "arrow-right")}
      </div>"""
        toggle = f'<a class="nav-item"{ui.goto("set:side:mini")} title="Minimise the menu">{ui.icon("chevron-left")}<span>Minimise</span></a>'

    markup = f"""
    <nav class="side {'is-mini' if mini else ''}">
      <a class="brand"{ui.goto("view:home")} title="{ui.e(APP_NAME)}">
        <img src="{icons.LOGO_URI}" alt=""/>
        <div><div class="b-name">{ui.e(APP_NAME)}</div><div class="b-tag">{ui.e(APP_TAGLINE)}</div></div>
      </a>
      <div class="nav-label">Workspace</div>
      {"".join(item(*n) for n in NAV_ITEMS)}
      <div class="nav-label">Personal</div>
      {"".join(item(*n) for n in NAV_PERSONAL)}
      <div class="spacer"></div>
      {assist}
      <div class="side-foot">{toggle}</div>
    </nav>"""
    with st.sidebar:
        ui.render(markup)
