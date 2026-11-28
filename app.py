"""Data Intelligence Hub — application entry point.

    streamlit run app.py

A single-page application: the sidebar, header and every view are rendered
from session state, and all navigation travels over Streamlit's websocket
through the navigation bridge, so the browser never reloads the page.
"""
from __future__ import annotations

import importlib

import streamlit as st

from config import APP_NAME, ASSETS_DIR

st.set_page_config(page_title=APP_NAME, page_icon=str(ASSETS_DIR / "logo.svg"), layout="wide", initial_sidebar_state="expanded")

from database import db  # noqa: E402

db.ensure_database()

from components import bridge, header, router, sidebar, ui  # noqa: E402
from views import rule_dialog  # noqa: E402

# view id -> module in views/ exposing render(). "home" is the workspace: one asset on one
# screen, its lineage in the centre. The catalogue is the search tool in the header.
VIEW_MODULES = {
    "home": "home", "asset": "asset_detail", "governance": "governance", "audit": "audit_intelligence", "insights": "insights",
    "favorites": "favorites", "recent": "recent", "settings": "settings", "assistant": "assistant",
}


def main() -> None:
    ui.inject_css()
    router.init()
    bridge.mount()                       # navigation callbacks run before anything below is drawn

    # Streamlit drops the state of widgets that are not on the current view;
    # re-assigning keeps filters (keys prefixed "p_") alive across navigation.
    for key in list(st.session_state.keys()):
        if isinstance(key, str) and key.startswith("p_"):
            st.session_state[key] = st.session_state[key]

    sidebar.render()
    header.render()

    view = st.session_state.get("view", "home")
    module = importlib.import_module(f"views.{VIEW_MODULES.get(view, 'home')}")
    module.render()

    if st.session_state.get("rule_id"):  # a rule opens in a dialog over whichever page is showing
        rule_dialog.show(st.session_state.rule_id)

    router.sync_url()
    pending = st.session_state.pop("pending_toast", None)
    if pending:
        st.toast(pending[0], icon=pending[1])


main()
