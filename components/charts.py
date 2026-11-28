"""Plotly figure builders with one consistent visual language.

Conventions (applied everywhere): one y-axis; 2px lines; hairline, solid,
recessive gridlines; text in neutral inks, never in a series colour; series
hues taken in fixed order from the validated categorical palette; a legend
only when there are two or more series, plus a direct label at each line end;
an area wash only when the y-axis starts at zero; unified hover with a
crosshair so every value is readable.
"""
from __future__ import annotations

from typing import Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import CHART_SERIES, COLORS

FONT = "Inter, 'Segoe UI', system-ui, sans-serif"
INK, MUTED, GRID = COLORS["ink"], COLORS["muted"], COLORS["grid"]


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def _layout(fig: go.Figure, height: int, *, y_format: str = ",.0f", y_suffix: str = "", y_range: Sequence[float] | None = None,
            x_format: str | None = None, legend: bool = False, right_pad: int = 56, n_ticks: int | None = None,
            hover_format: str | None = None) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=4, r=right_pad, t=30 if legend else 10, b=4),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=12, color=MUTED),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#DDE3EC", font=dict(family=FONT, size=12.5, color=INK), namelength=-1),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=12, color=COLORS["ink_2"]),
                    bgcolor="rgba(0,0,0,0)", itemsizing="constant"),
        dragmode=False,
    )
    fig.update_xaxes(showgrid=False, showline=False, zeroline=False, ticks="", tickfont=dict(size=11.5, color=MUTED), tickformat=x_format, automargin=True,
                     fixedrange=True, showspikes=True, spikemode="across", spikecolor="#C5CFDC", spikethickness=1, spikedash="solid",
                     spikesnap="cursor", nticks=n_ticks, hoverformat=hover_format)
    fig.update_yaxes(showgrid=True, gridcolor=GRID, gridwidth=1, griddash="solid", showline=False, zeroline=False, ticks="", automargin=True,
                     tickfont=dict(size=11.5, color=MUTED), tickformat=y_format, ticksuffix=y_suffix, fixedrange=True,
                     range=list(y_range) if y_range else None, rangemode="tozero" if y_range is None else "normal", nticks=5)
    return fig


def _end_label(fig: go.Figure, x, y, text: str, color: str) -> None:
    """End marker with a surface ring, and the series' last value beside it."""
    fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers", marker=dict(size=9, color=color, line=dict(color="#FFFFFF", width=2)),
                             hoverinfo="skip", showlegend=False, cliponaxis=False))
    fig.add_annotation(x=x, y=y, text=text, showarrow=False, xanchor="left", xshift=9, font=dict(size=12, color=INK, family=FONT))


def trend(df: pd.DataFrame, x: str, y: str, *, name: str, height: int = 220, color: str | None = None, y_format: str = ",.0f",
          y_suffix: str = "", y_range: Sequence[float] | None = None, x_format: str | None = "%b", label_format: str | None = None,
          n_ticks: int | None = None, hover_format: str | None = None) -> go.Figure:
    """Single series over time. The title of the card names it, so there is no legend."""
    color = color or CHART_SERIES[0]
    zero_based = y_range is None
    fig = go.Figure(go.Scatter(
        x=df[x], y=df[y], mode="lines", name=name, line=dict(color=color, width=2, shape="spline", smoothing=0.5),
        fill="tozeroy" if zero_based else None, fillcolor=_rgba(color, 0.10),
        hovertemplate="%{y:" + y_format + "}" + y_suffix + "<extra>" + name + "</extra>",
    ))
    if len(df):
        last = df.iloc[-1]
        fmt = label_format or ("{:" + y_format + "}" + y_suffix)
        _end_label(fig, last[x], last[y], fmt.format(last[y]), color)
    return _layout(fig, height, y_format=y_format, y_suffix=y_suffix, y_range=y_range, x_format=x_format, n_ticks=n_ticks,
                   hover_format=hover_format)


def multi_trend(df: pd.DataFrame, x: str, y: str, series: str, *, order: Sequence[str], height: int = 260, y_format: str = ",.0f",
                y_suffix: str = "", y_range: Sequence[float] | None = None, x_format: str | None = "%b", emphasis: str | None = None,
                colors: dict[str, str] | None = None, n_ticks: int | None = None, compact_labels: bool = False,
                hover_format: str | None = None) -> go.Figure:
    """Two or more series: legend plus a direct label at each line end.

    Colour follows the entity: `order` fixes each series' slot in the palette,
    so filtering never repaints the survivors. `emphasis` keeps one series
    saturated and recedes the others to grey.
    """
    fig = go.Figure()
    ends = []
    for i, name in enumerate(order):
        d = df[df[series] == name]
        if d.empty:
            continue
        color = (colors or {}).get(name) or CHART_SERIES[i % len(CHART_SERIES)]
        if emphasis and name != emphasis:
            color = "#B6C0CE"
        fig.add_trace(go.Scatter(
            x=d[x], y=d[y], mode="lines", name=name, line=dict(color=color, width=2.4 if name == emphasis else 2, shape="spline", smoothing=0.5),
            hovertemplate="%{y:" + y_format + "}" + y_suffix + "<extra>" + name + "</extra>",
        ))
        ends.append((d.iloc[-1][x], float(d.iloc[-1][y]), color))
    for xv, yv, color in ends:
        text = (f"{yv / 1000:.1f}k" if compact_labels and yv >= 1000 else ("{:" + y_format + "}").format(yv)) + y_suffix
        _end_label(fig, xv, yv, text, color)
    return _layout(fig, height, y_format=y_format, y_suffix=y_suffix, y_range=y_range, x_format=x_format, legend=True, n_ticks=n_ticks,
                   hover_format=hover_format)


def show(fig: go.Figure, key: str) -> None:
    st.plotly_chart(fig, key=key, theme=None, width="stretch", config={"displayModeBar": False, "responsive": True, "scrollZoom": False})
