"""Python wrapper around the interactive lineage component."""
from __future__ import annotations

import hashlib
import json

import streamlit as st

from components import frontend
from database import db
from services import lineage_service as lin


@st.cache_data(show_spinner=False, max_entries=64)
def _payload(version: str, ids: tuple[str, ...]) -> dict:
    return lin.payload(set(ids))


def render(
    focus: str | None,
    *,
    key: str,
    node_ids: set[str] | None = None,
    height: int | str = 640,
    direction: str = "both",
    depth: int = 2,
    level: str = "table",
    title: str = "Data Lineage",
    subtitle: str = "Explore the upstream and downstream data journey",
    mode: str = "lineage",
    badges: dict[str, dict] | None = None,
    controls: dict[str, bool] | None = None,
    select_column: str | None = None,
    flag: str | None = None,
    column_panel: bool = True,
    column_target: str | None = None,
    column_clear: str | None = None,
    compact: bool = False,
) -> None:
    """Draw the lineage graph.

    focus      asset the graph is centred on (None shows `node_ids` as an overview)
    node_ids   assets to send; defaults to everything upstream and downstream of the focus
    height     pixels, or a CSS length such as "calc(var(--ws-h) * .7)" to follow the page
    direction  up | down | both                           depth  depth in data-asset hops
    level      asset | table | column                     mode   lineage | impact
               Changing direction, depth, level or mode for the same focus resets the view.
    badges     {asset_id: {"label": ..., "tone": ...}} drawn on nodes (used by impact analysis)
    select_column   "asset_id.COLUMN" to trace (switches to column level; None ends the trace)
    column_panel    False when the page shows column details itself
    column_target   router target prefix sent when a column is clicked, e.g. "col:" — the page
                    then owns which column is traced
    column_clear    target sent when the trace is ended inside the graph; defaults to
                    column_target + the column, which suits a target that toggles
    compact    a one-line header, for pages where the graph shares the screen
    """
    ids = tuple(sorted(node_ids if node_ids is not None else lin.closure(focus)))
    payload = _payload(db.data_version(), ids)
    options = {
        "height": height, "direction": direction, "depth": depth, "level": level, "title": title, "subtitle": subtitle,
        "mode": mode, "badges": badges or {}, "controls": controls or {}, "selectColumn": select_column, "flag": flag,
        "panel": column_panel, "columnTarget": column_target, "columnClear": column_clear, "compact": compact,
    }
    # The component re-reads the graph only when this fingerprint changes, so its
    # own state (zoom, selection, expanded nodes) survives ordinary reruns.
    fingerprint = hashlib.md5(json.dumps([db.data_version(), focus, ids, mode, badges or {}, select_column, direction, depth, level],
                                         sort_keys=True, default=str).encode()).hexdigest()
    frontend.lineage(key=key, data={"version": fingerprint, "focus": focus, **payload, "options": options})
