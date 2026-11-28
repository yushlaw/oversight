"""Favorites — the assets you have starred."""
from __future__ import annotations

from components import ui
from services import catalogue_service as cat
from services import user_service


def _card(a: dict) -> str:
    quality = (f'<div class="row gap-8"><span class="muted" style="font-size:12px">Quality</span><span class="ink num" style="font-weight:620">{a["dq_score"]:.1f}%</span>{ui.dq_badge(a["dq_status"])}</div>'
               if a["dq_score"] is not None else f'<div class="muted" style="font-size:12px">{ui.e(a["platform"] or a["asset_type"])}</div>')
    return (f'<div class="stat plain" style="padding:18px 20px;display:flex;flex-direction:column;gap:12px"{ui.goto("asset:" + a["asset_id"])}>'
            f'<div class="row between top"><div class="row gap-14" style="min-width:0">{ui.type_tile(a["asset_type"], "s44")}<div style="min-width:0">'
            f'<div class="ink truncate" style="font-size:15px;font-weight:640;letter-spacing:-.012em">{ui.e(a["name"])}</div>'
            f'<div class="muted mono truncate" style="font-size:11.5px">{ui.e(a["technical_name"])}</div></div></div>'
            f'{ui.btn("", "fav:" + a["asset_id"], "ghost sm is-on", "star-filled", title="Remove from favorites")}</div>'
            f'<div class="clamp-2" style="font-size:13px;min-height:39px">{ui.e(a["description"])}</div>'
            f'<div class="row wrap gap-6">{ui.chip(a["asset_type"])}{ui.chip(a["domain"], "violet")}{ui.cert_badge(a["certification_status"])}{ui.class_badge(a["classification"])}</div>'
            f'<div class="row between" style="border-top:1px solid var(--border-soft);padding-top:12px">{ui.person(a["owner_name"], None, "sm")}{quality}</div>'
            f'<div class="row between muted" style="font-size:12px"><span>{ui.icon("eye")} {cat.compact(a["views_6m"])} views · 6 months</span>'
            f'<span>Updated {ui.e(cat.rel_time(a["updated_at"]))}</span></div></div>')


def render() -> None:
    favs = user_service.favorites()
    ui.render(ui.page_head("Favorites", f"{len(favs)} starred asset{'s' if len(favs) != 1 else ''} — your shortlist of the data you work with most.",
                           ui.btn("Browse catalogue", "view:catalogue", "", "book")))
    if not favs:
        ui.render(f'<div class="stat plain">{ui.empty("No favorites yet", "Open any asset and choose “Add to favorites” to pin it here.", "star", ui.btn("Browse the catalogue", "view:catalogue", "primary"))}</div>')
        return
    ui.render(f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:16px">{"".join(_card(a) for a in favs)}</div>')
