"""Single-page navigation.

Every interactive element in the app ultimately produces a *target* string —
`asset:fact_sales`, `col:fact_sales.NET_AMOUNT`, `rule:DQ-010`,
`set:ws_overlay:1` — and `handle()` turns it into session state. Because
targets arrive through the navigation bridge (a websocket message, not a
link), moving around the app never reloads the browser page.

Targets
    view:<view>                 a page; the old section ids resolve to the workspace
    asset:<id>                  load an asset on the workspace (the main page)
    asset:<id>:<tab>            the dataset detail page on that tab
    detail:<id>[:<tab>]         the dataset detail page
    lineage:<id>                load an asset on the workspace
    impact:<id>                 the same, with the impact overlay on
    impactcol:<id.COL>:<change> the same, for one column and one type of change
    column:<id.COL>             load the column's asset and trace the column
    col:<id.COL>                trace, or stop tracing, a column on the workspace
    dcol:<id.COL>               the column on the detail page
    rule:<id> / issue:<id>      the rule dialog, over whatever page is showing
    engagement: term: gov:      audit and governance pages
    owner:<id> search:<q>       open the search tool with a filter or a query
    find:<facet>=<value>        open the search tool filtered, e.g. find:dqStatus=Failing
    fav: notif: set: ask: clear: back
"""
from __future__ import annotations

import streamlit as st

from config import DEFAULT_ASSET, LEGACY_VIEWS, NAV_PARENT, VIEWS
from services import assistant_service
from services import catalogue_service as cat
from services import quality_service as dq
from services import repository as repo
from services import user_service

ASSET_TABS = ["overview", "lineage", "columns", "quality", "usage", "related", "governance", "history", "comments"]


def _default_asset() -> str:
    """Where the workspace opens: the asset viewed last, or the sample's flagship dataset."""
    recent = user_service.recent(1)
    return recent[0]["asset_id"] if recent else DEFAULT_ASSET


def _valid_column(column_id: str | None) -> bool:
    asset_id, _, name = (column_id or "").partition(".")
    if not name or not cat.get_asset(asset_id):
        return False
    return bool((repo.table("columns")["column_id"] == column_id).any())


def init() -> None:
    """Start a session: the saved landing page, or wherever the URL points."""
    ss = st.session_state
    if "view" in ss:
        return
    ss.view = "home"
    ss.nav_stack = []
    ss.nav_count = 0
    ss.chat = []
    ss.rule_id = None
    ss.ws_asset = _default_asset()
    ss.ws_column = None
    qp = st.query_params
    wanted = qp.get("view") or user_service.setting("landing_view")
    target = LEGACY_VIEWS.get(wanted, wanted)
    if target not in VIEWS:
        target = "home"
    asset = qp.get("asset") if qp.get("asset") and cat.get_asset(qp.get("asset")) else None
    if target == "asset" and not asset:
        target = "home"
    if target == "home":
        if asset:
            ss.ws_asset = asset
        if _valid_column(qp.get("col")):
            ss.ws_column = qp.get("col")
        if wanted == "search" and qp.get("q"):           # an old search-results link
            open_search(qp.get("q"))
    else:
        ss.view = target
        if asset:
            ss.asset_id = asset
    if qp.get("tab") in ASSET_TABS:
        ss.ui_asset_tab = qp.get("tab")


def sync_url() -> None:
    """Mirror the current location in the URL so a refresh or a shared link lands in the same place."""
    ss = st.session_state
    params = {"view": ss.view}
    if ss.view == "home":
        params["asset"] = ss.ws_asset
        if ss.get("ws_column"):
            params["col"] = ss.ws_column
    elif ss.view == "asset" and ss.get("asset_id"):
        params["asset"] = ss.asset_id
        params["tab"] = ss.get("ui_asset_tab", "overview")
    if dict(st.query_params) != params:
        st.query_params.from_dict(params)


def active_nav() -> str:
    """The sidebar entry to highlight."""
    view = st.session_state.get("view", "home")
    return NAV_PARENT.get(view, view)


def toast(message: str, icon: str = ":material/check_circle:") -> None:
    st.session_state.pending_toast = (message, icon)


def _location() -> tuple[str, str | None]:
    ss = st.session_state
    view = ss.get("view", "home")
    return view, ss.get("ws_asset") if view == "home" else (ss.get("asset_id") if view == "asset" else None)


def go(view: str, **params) -> None:
    """Show a page, setting any session values it needs. `nav_count` tells the bridge the reader has moved."""
    ss = st.session_state
    view = LEGACY_VIEWS.get(view, view)
    if view not in VIEWS:
        return
    here = _location()
    ss.view = view
    for key, value in params.items():
        ss[key] = value
    if _location() != here:
        ss.nav_stack = (ss.get("nav_stack", []) + [here])[-30:]
        ss.nav_count = ss.get("nav_count", 0) + 1


def load_asset(asset_id: str, column: str | None = None, overlay: bool = False, change: str | None = None) -> None:
    """Put an asset on the workspace, optionally tracing a column or showing what a change would reach."""
    if not cat.get_asset(asset_id):
        toast("That asset is no longer in the catalogue.", ":material/error:")
        return
    user_service.record_view(asset_id)
    go("home", ws_asset=asset_id, ws_column=column, ui_ws_overlay="1" if overlay else "0")
    if change:
        st.session_state.ui_ws_change = change


def open_detail(asset_id: str, tab: str = "overview", column: str | None = None) -> None:
    """The dataset detail page: every attribute, with a tab per topic."""
    if not cat.get_asset(asset_id):
        toast("That asset is no longer in the catalogue.", ":material/error:")
        return
    user_service.record_view(asset_id)
    go("asset", asset_id=asset_id, ui_asset_tab=tab if tab in ASSET_TABS else "overview", ui_column=column)


def open_search(query: str = "", filters: dict[str, list[str]] | None = None) -> None:
    """Ask the header's search tool to open, with some text or filters already applied.

    The request is numbered so the tool acts on it exactly once; the page underneath does not change.
    """
    ss = st.session_state
    ss.search_seq = ss.get("search_seq", 0) + 1
    ss.search_open = {"n": ss.search_seq, "q": query, "filters": filters or {}}


def _assistant_context() -> dict:
    """The asset and column "this dataset" or "this column" refer to in a question."""
    ss = st.session_state
    if ss.get("view") == "asset":
        return {"asset_id": ss.get("asset_id"), "column_id": ss.get("ui_column")}
    return {"asset_id": ss.get("ws_asset"), "column_id": ss.get("ws_column")}


def ask_assistant(question: str, context: dict | None = None) -> None:
    ss = st.session_state
    question = question.strip()
    if not question:
        return
    ss.setdefault("chat", [])
    ss.chat.append({"role": "user", "text": question})
    ss.chat.append({"role": "assistant", "answer": assistant_service.ask(question, context or _assistant_context())})


def handle(target: str) -> None:  # noqa: C901 - a flat dispatch table reads best
    ss = st.session_state
    kind, _, rest = (target or "").partition(":")
    if kind not in ("rule", "issue", "set", "fav", "notif"):
        ss.rule_id = None                       # moving on closes the rule dialog
    if kind != "set":
        ss.pop("ui_ws_cols", None)              # … and the expanded Columns card

    if kind == "view":
        if rest in ("catalogue", "search"):     # the catalogue is the search tool
            open_search()
        else:
            go(rest)
    elif kind == "asset":
        asset_id, _, tab = rest.partition(":")
        if tab:
            open_detail(asset_id, tab)
        else:
            load_asset(asset_id)
    elif kind == "detail":
        asset_id, _, tab = rest.partition(":")
        open_detail(asset_id, tab or "overview")
    elif kind == "tab":
        if rest in ASSET_TABS:
            ss.ui_asset_tab = rest
    elif kind == "lineage":
        load_asset(rest)
    elif kind == "impact":
        load_asset(rest, overlay=True)
    elif kind == "impactcol":
        column_id, _, change = rest.partition(":")
        if _valid_column(column_id):
            load_asset(column_id.partition(".")[0], column=column_id, overlay=True, change=change or "Rename column")
    elif kind == "column":
        if _valid_column(rest):
            load_asset(rest.partition(".")[0], column=rest)
    elif kind == "col":
        ss.ws_column = rest if _valid_column(rest) and ss.get("ws_column") != rest else None
    elif kind == "dcol":
        if _valid_column(rest):
            open_detail(rest.partition(".")[0], "columns", column=rest)
    elif kind == "rule":
        if dq.rule(rest):
            ss.rule_id = rest
    elif kind == "issue":
        issues = dq.issues()
        hit = issues[issues["issue_id"] == rest]
        if len(hit):
            rule_id = repo.clean(hit.iloc[0]["rule_id"])
            if rule_id:
                ss.rule_id = rule_id
            else:
                open_detail(hit.iloc[0]["asset_id"], "quality")
    elif kind == "engagement":
        go("audit", engagement_id=rest)
    elif kind == "term":
        go("governance", term_id=rest, ui_gov_tab="glossary")
    elif kind == "gov":
        go("governance", ui_gov_tab=rest)
    elif kind == "owner":
        name = repo.owner_name(rest)
        if name:
            owns = name in set(cat.asset_frame()["owner_name"].dropna())
            open_search(filters={"owner": [name]}) if owns else open_search(name)
    elif kind in ("search", "catq"):
        open_search(rest.strip())
    elif kind == "find":
        facet, _, value = rest.partition("=")
        if facet and value:
            open_search(filters={facet: [value]})
    elif kind == "fav":
        asset = cat.get_asset(rest)
        if asset:
            now_fav = user_service.toggle_favorite(rest)
            toast(f"{asset['name']} {'added to' if now_fav else 'removed from'} favorites", ":material/star:" if now_fav else ":material/star_border:")
    elif kind == "notif":
        if rest == "all":
            user_service.mark_all_read()
        elif rest.isdigit():
            follow = user_service.mark_read(int(rest))
            if follow:
                handle(follow)
    elif kind == "set":
        key, _, value = rest.partition(":")
        ss[f"ui_{key}"] = value
    elif kind == "ask":
        context = _assistant_context()
        go("assistant")
        ask_assistant(rest, context)
    elif kind == "clear":
        if rest == "recent":
            user_service.clear_recent()
            toast("Recently viewed list cleared")
        elif rest == "chat":
            ss.chat = []
        elif rest == "term":
            ss.term_id = None
        elif rest == "column":
            ss.ui_column = None
    elif kind == "back":
        stack = ss.get("nav_stack", [])
        if stack:
            view, asset_id = stack.pop()
            ss.nav_stack = stack
            ss.view = view or "home"
            if asset_id and ss.view == "home":
                ss.ws_asset, ss.ws_column = asset_id, None
            elif asset_id:
                ss.asset_id = asset_id
            ss.nav_count = ss.get("nav_count", 0) + 1
