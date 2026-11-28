"""Registers the custom front-end components.

Each component is plain HTML/CSS/JavaScript with no build step and no CDN
dependency, mounted in the page (not an iframe) through Streamlit's v2
component API. The sources live in components/frontend/ and are assembled
here: shared helpers first, then the component's own modules.

The sources are read once, when this module is imported: restart the server
after editing a file in components/frontend/.
"""
from __future__ import annotations

import json

import streamlit as st

from components import icons
from config import ASSET_TYPES, FRONTEND_DIR


def _read(name: str) -> str:
    return (FRONTEND_DIR / name).read_text(encoding="utf-8")


def _js(*modules: str) -> str:
    types = {name: {k: meta[k] for k in ("icon", "fg", "bg", "short", "group", "stage")} for name, meta in ASSET_TYPES.items()}
    common = _read("common.js").replace("__ICONS__", icons.as_js_map()).replace("__TYPES__", json.dumps(types, separators=(",", ":")))
    return "\n".join([common, *(_read(m) for m in modules)])


_BASE_CSS = _read("base.css")

# The header: the search tool that expands into the catalogue, notifications, help, profile.
topbar = st.components.v2.component("dih_topbar", css=_BASE_CSS + _read("topbar.css"), js=_js("searchtool.js", "topbar.js"))
lineage = st.components.v2.component("dih_lineage", css=_BASE_CSS + _read("lineage.css"), js=_js("lineage.js"))
