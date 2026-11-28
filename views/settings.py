"""Settings — profile, preferences, backend data and workspace information."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from components import ui
from config import APP_NAME, APP_VERSION, DB_PATH, NAV_ITEMS, NAV_PERSONAL
from database import db
from services import assistant_service
from services import catalogue_service as cat
from services import repository as repo
from services import user_service

# Where a new session opens.
_LANDING = {view: label for view, label, _ in NAV_ITEMS + NAV_PERSONAL if view != "settings"}
_DIRECTIONS = {"both": "End-to-end", "up": "Upstream", "down": "Downstream"}


def _save(setting: str, widget_key: str, transform=str) -> None:
    user_service.set_setting(setting, transform(st.session_state[widget_key]))
    st.session_state.pending_toast = ("Preference saved", ":material/check_circle:")


def _reset_data() -> None:
    from database.seed import seed

    seed(reset=True)
    st.cache_resource.clear()
    st.cache_data.clear()
    for key in list(st.session_state.keys()):
        if key not in ("view", "nav_stack", "nav_count"):
            del st.session_state[key]
    st.session_state.chat = []
    st.session_state.pending_toast = ("Sample data rebuilt", ":material/restart_alt:")


def _flat(frame: pd.DataFrame) -> pd.DataFrame:
    """Nested cells (lists of ids, lists of dicts) as JSON text so the frame exports cleanly."""
    out = frame.copy()
    for col in out.columns:
        if out[col].map(lambda v: isinstance(v, (list, dict))).any():
            out[col] = out[col].map(lambda v: json.dumps(v, default=str) if isinstance(v, (list, dict)) else v)
    return out


def _backend_card() -> None:
    with ui.card("set_backend"):
        full = cat.dataset_page_frame()
        ui.render(ui.ctitle("Backend data", "The dataframe behind the dataset detail page — one row per dataset, every attribute the page renders", "table")
                  + f'<p class="mt-8">Built by <code class="inl">services.catalogue_service.dataset_page_frame()</code> from the metadata repository: identity, ownership, classification, '
                  f'certification, quality by dimension, usage and popularity, lineage neighbours, top consumers, glossary terms and audit usage. '
                  f'Pass an asset id to get the single row a page is rendered from.</p>')
        pick, stats = st.columns([1.3, 2], gap="medium", vertical_alignment="bottom")
        with pick:
            options = ["All datasets"] + list(full["asset_id"])
            choice = st.selectbox("Rows", options, format_func=lambda v: v if v == "All datasets" else f"{cat.name_of(v)} — one row", key="p_set_frame")
        frame = full if choice == "All datasets" else cat.dataset_page_frame(choice)
        with stats:
            ui.render(ui.stat_grid([ui.stat("Rows", f"{len(frame):,}"), ui.stat("Columns", str(len(frame.columns))),
                                    ui.stat("Source", "SQLite", ui.e(DB_PATH.name)), ui.stat("As of", ui.e(cat.fmt_date(repo.now())))], 4))
        flat = _flat(frame)
        if choice == "All datasets":
            st.dataframe(flat, hide_index=True, width="stretch", height=360)
        else:
            record = flat.iloc[0]
            long = pd.DataFrame({"attribute": record.index, "value": [("" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v)) for v in record.values]})
            st.dataframe(long, hide_index=True, width="stretch", height=360, column_config={"attribute": st.column_config.TextColumn(width="medium"), "value": st.column_config.TextColumn(width="large")})
        d1, d2, _ = st.columns([1, 1, 3])
        with d1:
            st.download_button("Download CSV", flat.to_csv(index=False).encode("utf-8"), file_name="dataset_page_frame.csv", mime="text/csv", key="set_dl_csv", width="stretch",
                               icon=":material/download:")
        with d2:
            st.download_button("Download JSON", frame.to_json(orient="records", date_format="iso", indent=2).encode("utf-8"), file_name="dataset_page_frame.json",
                               mime="application/json", key="set_dl_json", width="stretch", icon=":material/download:")


def render() -> None:
    user = user_service.current_user()
    settings = user_service.settings()
    ui.render(ui.page_head("Settings", "Your profile, preferences and the data behind this workspace."))

    left, right = st.columns([1, 1.5], gap="medium")
    with left:
        with ui.card("set_profile", height="stretch"):
            ui.render(ui.ctitle("Profile", icon_name="user")
                      + f'<div class="row gap-14 mt-16">{ui.avatar(user["name"], "xl")}<div><div class="ink" style="font-size:17px;font-weight:650">{ui.e(user["name"])}</div>'
                      f'<div class="muted">{ui.e(user["title"])}</div></div></div>'
                      + f'<div class="mt-16">' + ui.kv_list([("Department", ui.e(user["department"])), ("E-mail", f'<span class="mono">{ui.e(user["email"])}</span>'),
                                                             ("Role", ui.badge("Audit analyst", "info")), ("Access", "Read all metadata · comment · favorite"),
                                                             ("Sign-in", '<span class="muted">Demo profile — connect an identity provider for single sign-on</span>')]) + "</div>")
    with right:
        with ui.card("set_prefs", height="stretch"):
            ui.render(ui.ctitle("Preferences", "Saved to your profile as soon as you change them", "settings"))
            a, b = st.columns(2, gap="medium")
            with a:
                landing = settings["landing_view"] if settings["landing_view"] in _LANDING else "home"
                st.selectbox("Landing page", list(_LANDING), index=list(_LANDING).index(landing), format_func=_LANDING.get, key="set_landing",
                             on_change=_save, args=("landing_view", "set_landing"))
                st.selectbox("Default lineage direction", list(_DIRECTIONS), index=list(_DIRECTIONS).index(settings["lineage_default_direction"]), format_func=_DIRECTIONS.get,
                             key="set_dir", on_change=_save, args=("lineage_default_direction", "set_dir"))
            with b:
                depths = [1, 2, 3]
                st.selectbox("Default lineage depth", depths, index=depths.index(int(settings["lineage_default_depth"])) if int(settings["lineage_default_depth"]) in depths else 0,
                             key="set_depth", on_change=_save, args=("lineage_default_depth", "set_depth"), help="How many data-asset hops to show either side of the selected asset.")
            ui.render('<div class="section-label mt-8">Notify me about</div>')
            n1, n2 = st.columns(2, gap="medium")
            toggles = [("notify_quality", "Failing quality rules on my favorites"), ("notify_lineage", "Broken or stale lineage"),
                       ("notify_governance", "Ownership and certification changes"), ("notify_audit", "Overdue audit evidence")]
            for i, (key, label) in enumerate(toggles):
                with (n1 if i % 2 == 0 else n2):
                    st.toggle(label, value=settings[key] == "1", key=f"set_{key}", on_change=_save, args=(key, f"set_{key}", lambda v: "1" if v else "0"))

    _backend_card()

    left, right = st.columns([1.5, 1], gap="medium")
    with left:
        with ui.card("set_about", height="stretch"):
            counts = {name: db.read_value(f"SELECT COUNT(*) FROM {table}") for name, table in (
                ("Assets", "assets"), ("Columns", "columns"), ("Lineage edges", "lineage_edges"), ("Column mappings", "column_lineage"),
                ("Quality rules", "dq_rules"), ("Glossary terms", "glossary_terms"), ("Audit engagements", "audit_engagements"), ("Usage records", "usage_daily"))}
            engine = assistant_service.get_engine()
            ui.render(ui.ctitle(f"About {APP_NAME}", f"Version {APP_VERSION}", "info")
                      + f'<div class="mt-16">{ui.stat_grid([ui.stat(k, f"{v:,}") for k, v in counts.items()], 4)}</div>'
                      + '<div class="mt-16">' + ui.kv_list([
                          ("Metadata store", f'SQLite · <span class="mono">{ui.e(str(DB_PATH))}</span>'),
                          ("Sample data", f'Synthetic banking estate, generated {ui.e(cat.fmt_datetime(repo.now()))} and re-based daily'),
                          ("Assistant engine", f'{ui.e(engine.name)} {ui.badge("Language model connected" if engine.is_llm else "No language model connected", "good" if engine.is_llm else "neutral")}'),
                          ("Integration points", "<span class='mono'>database/db.py</span> for the metadata source · <span class='mono'>services/assistant_service.py</span> for an LLM"),
                      ]) + "</div>")
    with right:
        with ui.card("set_reset", height="stretch"):
            ui.render(ui.ctitle("Sample data", "Rebuild the synthetic estate from its definitions", "refresh")
                      + '<p class="mt-12">Rebuilding recreates every table in the metadata store. Your comments, favorites, recently viewed list and preferences are removed.</p>')
            confirm = st.checkbox("I understand this deletes my comments, favorites and preferences", key="set_reset_confirm")
            st.button("Rebuild sample data", key="set_reset", disabled=not confirm, on_click=_reset_data, icon=":material/restart_alt:")
            ui.render(f'<div class="subtle mt-8" style="font-size:12px">Equivalent to running <code class="inl">python -m database.seed --reset</code>.</div>')
