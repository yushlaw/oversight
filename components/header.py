"""Global header: the search tool, notifications, help and the profile menu.

The search tool is the catalogue. It filters, sorts and previews in the
browser from the index sent here, so Python is only involved when a result
is loaded.
"""
from __future__ import annotations

import streamlit as st

from components import frontend
from services import search_service, user_service


def render() -> None:
    user = user_service.current_user()
    index = search_service.tool_index()
    notifications = [{"notification_id": n["notification_id"], "title": n["title"], "body": n["body"], "severity": n["severity"],
                      "is_read": n["is_read"], "when": n["when"]} for n in user_service.notifications(8)]
    frontend.topbar(
        key="dih_topbar",
        data={
            "assets": index["assets"],
            "others": index["others"],
            "recent": [a["asset_id"] for a in user_service.recent(6)],
            # a one-off request to open the tool (router.open_search); each is sent once
            "open": st.session_state.pop("search_open", None),
            "unread": user_service.unread_count(),
            "notifications": notifications,
            "favorites": len(user_service.favorite_ids()),
            "user": {"name": user["name"], "title": user["title"], "department": user["department"], "email": user["email"]},
        },
    )
