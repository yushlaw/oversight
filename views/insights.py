"""Insights — how data assets are consumed."""
from __future__ import annotations

import streamlit as st

from components import charts, ui
from services import catalogue_service as cat
from services import repository as repo
from services import usage_service as usage

_RANGE_LABEL = {"30D": "last 30 days", "90D": "last 90 days", "6M": "last 6 months", "12M": "last 12 months"}


def _ranking(key: str, title: str, sub: str, icon_name: str, data, value_col: str = "views") -> None:
    with ui.card(key, height="stretch"):
        top = max(float(data[value_col].max()), 1.0) if len(data) else 1.0
        rows = []
        for i, r in enumerate(data.to_dict("records"), start=1):
            trend = ui.pct_delta(r["delta_pct"]) if r.get("delta_pct") == r.get("delta_pct") and r.get("delta_pct") is not None else ""
            rows.append(f'<div class="bl-row" style="--label-w:230px"{ui.goto("asset:" + r["asset_id"])}>'
                        f'<div class="bl-label"><span class="rank {"n" if i > 3 else ""}">{i}</span>{ui.type_tile(r["asset_type"], "s28")}<span class="truncate" title="{ui.e(r["name"])}">{ui.e(r["name"])}</span></div>'
                        f'{ui.meter(r[value_col] / top * 100)}<div class="bl-val" style="min-width:104px"><span>{cat.compact(r[value_col])}</span> <span style="font-weight:500">{trend}</span></div></div>')
        ui.render(ui.ctitle(title, sub, icon_name) + f'<div class="barlist mt-16">{"".join(rows)}</div>')


def render() -> None:
    rng = ui.state("ins_range", "90D")
    days = usage.RANGES.get(rng, 90)
    period = _RANGE_LABEL[rng]
    ui.render(ui.page_head("Insights", "How the bank's data assets are being used — what is relied on, what is fading and what may be redundant.",
                           ui.seg("ins_range", list(usage.RANGES), rng)))
    t = usage.totals(days)
    ui.render(ui.stat_grid([
        ui.stat("Asset views", cat.compact(t["views"]), f"{ui.pct_delta(t['views_delta'])} vs previous period", plain=True, icon_name="eye"),
        ui.stat("Queries executed", cat.compact(t["queries"]), f"{ui.pct_delta(t['queries_delta'])} vs previous period", plain=True, icon_name="code"),
        ui.stat("Daily active users", f"{t['daily_users']:,}", f"{ui.pct_delta(t['users_delta'])} vs previous period", plain=True, icon_name="users"),
        ui.stat("Assets accessed", str(t["active_assets"]), f"of {len(cat.asset_frame())} in the catalogue", plain=True, icon_name="layers"),
    ], 4))

    with ui.card("ins_trend"):
        series = usage.series_by_group(days)
        unit = "day" if days <= 31 else "week"
        ui.render(ui.ctitle("Access trends over time", f"Views per {unit}, {period}", "trending-up"))
        charts.show(charts.multi_trend(series, "bucket", "views", "series", order=["Datasets", "Reports & apps"], height=300,
                                       x_format="%b %-d" if days <= 91 else "%b %Y", hover_format="%b %-d, %Y" if days <= 31 else "Week of %b %-d, %Y",
                                       n_ticks=9, compact_labels=True), "ins_trend_chart")
        with st.expander("View as table"):
            table = series.pivot(index="bucket", columns="series", values="views").reset_index().rename(columns={"bucket": "Period starting"})
            st.dataframe(table, hide_index=True, width="stretch", height=240, column_config={"Period starting": st.column_config.DateColumn(format="MMM D, YYYY")})

    left, right = st.columns(2, gap="medium")
    with left:
        _ranking("ins_datasets", "Most popular datasets", f"Curated data marts and target tables by views, {period}", "box",
                 usage.top_assets(["Data Mart", "Target Table"], days, 7))
    with right:
        tables = usage.top_assets(["Warehouse Table", "Source Table"], days, 7, metric="queries")
        _ranking("ins_tables", "Most frequently accessed tables", f"Warehouse and source tables by queries executed, {period}", "table", tables, "queries")

    left, right = st.columns(2, gap="medium")
    with left:
        _ranking("ins_reports", "Most accessed reports", f"Reports, dashboards and applications, {period}", "bar-chart", usage.most_accessed_reports(days, 7))
    with right:
        with ui.card("ins_apps", height="stretch"):
            apps = usage.applications()
            top = float(apps["queries_30d"].max())
            rows = [f'<div class="bl-row" style="--label-w:230px"><div class="bl-label"><span class="rank {"n" if i > 3 else ""}">{i}</span>'
                    f'<span style="min-width:0"><span class="truncate" style="display:block">{ui.e(r["application"])}</span><span class="muted" style="font-size:11.5px;font-weight:450">{ui.e(r["category"])} · {r["users_30d"]:,} users</span></span></div>'
                    f'{ui.meter(r["queries_30d"] / top * 100)}<div class="bl-val" style="min-width:104px"><span>{cat.compact(r["queries_30d"])}</span> <span style="font-weight:500">{ui.pct_delta(r["trend_pct"])}</span></div></div>'
                    for i, r in enumerate(apps.head(7).to_dict("records"), start=1)]
            ui.render(ui.ctitle("Top consuming applications", "Queries in the last 30 days, by client application", "cpu") + f'<div class="barlist mt-16">{"".join(rows)}</div>')

    left, right = st.columns(2, gap="medium")
    with left:
        with ui.card("ins_declining", height="stretch"):
            declining = usage.declining(7)
            rows = [ui.tr([ui.asset_cell(r, f'{r["asset_type"]} · {r["owner_name"] or "Unassigned"}', mono_sub=False), ui.sparkline(usage.sparkline(r["asset_id"]), "#8A99AE", 96, 28, "sp"),
                           (cat.compact(r["views_6m"]), "num"), (ui.pct_delta(r["views_trend_pct"], pill=True), "num")], target=f"asset:{r['asset_id']}:usage")
                    for r in (repo.record(x) for x in declining.to_dict("records"))]
            ui.render(ui.ctitle("Assets with declining usage", "Views down more than 15% against the previous six months", "trending-down", count=len(declining))
                      + f'<div class="mt-12">{ui.table(["Asset", "26-week trend", ("Views, 6 mo", "num"), ("Change", "num")], rows)}</div>')
    with right:
        with ui.card("ins_unused", height="stretch"):
            unused = usage.redundancy_candidates(90)
            rows = []
            for r in (repo.record(x) for x in unused.to_dict("records")):
                if r["kind"] == "Unused":
                    reasons = ["No access in 90 days" if r["recent_views"] == 0 else f'{int(r["recent_views"])} views in 90 days']
                else:
                    reasons = [f'{r["views_per_day"]:.0f} views a day, down {abs(r["views_trend_pct"]):.0f}%']
                if r["downstream_consumers"] == 0 and r["group"] == "Dataset":
                    reasons.append("no downstream consumers")
                if r["is_stale"]:
                    reasons.append("not refreshed")
                if not r["owner_name"]:
                    reasons.append("no owner")
                if r["size_mb"] and r["size_mb"] >= 1000:
                    reasons.append(cat.fmt_size(r["size_mb"]) + " stored")
                rows.append(ui.asset_row(r, " · ".join(reasons), ui.badge(r["kind"], "critical" if r["kind"] == "Unused" else "warning") + ui.class_badge(r["classification"]),
                                         target=f"asset:{r['asset_id']}:usage"))
            body = ui.rowlist(rows) if rows else ui.empty("Nothing looks redundant", "Every dataset and report is in regular use.", "check-circle")
            ui.render(ui.ctitle("Unused or potentially redundant", "No access in 90 days, or lightly used and falling fast", "trash", count=len(unused)) + f'<div class="mt-8">{body}</div>'
                      + ui.callout("Retiring unused assets that hold personal data reduces both storage cost and privacy exposure. Check the impact analysis before decommissioning.", "neutral", "info"))
