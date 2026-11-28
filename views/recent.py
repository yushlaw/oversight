"""Recent — assets you opened lately."""
from __future__ import annotations

from components import ui
from services import catalogue_service as cat
from services import user_service


def render() -> None:
    items = user_service.recent(40)
    favorites = set(user_service.favorite_ids())
    ui.render(ui.page_head("Recent", "Assets you have opened, most recent first.",
                           ui.btn("Clear list", "clear:recent", "", "trash") if items else ""))
    with ui.card("recent_table"):
        if not items:
            ui.render(ui.empty("Nothing viewed yet", "Assets you open from the catalogue, search or lineage will be listed here.", "clock",
                               ui.btn("Browse the catalogue", "view:catalogue", "primary")))
            return
        rows = []
        for a in items:
            star = ui.btn("", f"fav:{a['asset_id']}", "ghost sm is-on" if a["asset_id"] in favorites else "ghost sm", "star-filled" if a["asset_id"] in favorites else "star",
                          title="Remove from favorites" if a["asset_id"] in favorites else "Add to favorites")
            rows.append(ui.tr([ui.asset_cell(a), ui.e(a["asset_type"]), ui.chip(a["domain"], "violet"), ui.person(a["owner_name"], a.get("owner_department"), "sm"),
                               ui.cert_badge(a["certification_status"]) or '<span class="subtle">—</span>', ui.quality_cell(a["dq_score"], a["dq_status"]),
                               (f'<span title="{ui.e(cat.fmt_datetime(a["accessed_at"]))}">{ui.e(cat.rel_time(a["accessed_at"]))}</span>', "nowrap"), star],
                              target=f"asset:{a['asset_id']}"))
        ui.render(ui.ctitle("Recently accessed assets", icon_name="clock", count=len(items))
                  + f'<div class="mt-12">{ui.table(["Asset", "Type", "Domain", "Owner", "Certification", "Quality", "Last accessed", ""], rows)}</div>')
