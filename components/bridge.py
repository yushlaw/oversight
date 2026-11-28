"""Navigation bridge.

A tiny invisible component that listens for clicks on any element carrying a
`data-goto` attribute — in page HTML, in a dialog or inside another component —
and sends the target to Python as a trigger. This is what makes hand-built
HTML (navigation, tables, cards, tabs) interactive without browser page loads.

Targets that only open the header's search tool (`view:catalogue`,
`search:<text>`) are handled in the browser, with no round trip to Python.

Other components can call `window.__dihGoto(target)` directly.
"""
from __future__ import annotations

import streamlit as st

from components import router

_JS = """
export default function (component) {
  const { setTriggerValue, data } = component;
  const S = window.__dih || (window.__dih = { last: { target: null, at: 0 }, nav: undefined, bound: false });

  window.__dihGoto = (target) => {
    target = String(target);
    const now = Date.now();
    if (target === S.last.target && now - S.last.at < 350) return;      // swallow double clicks
    S.last = { target, at: now };
    const openSearch = window.__dihOpenSearch;       // set by the header's search tool
    if (openSearch) {
      if (target === 'view:catalogue' || target === 'view:search') { openSearch({}); return; }
      const m = /^(?:search|catq):(.*)$/.exec(target);
      if (m) { openSearch({ q: m[1] }); return; }
    }
    setTriggerValue('goto', { target, n: now });
  };

  if (!S.bound) {
    S.bound = true;
    const find = (event) => {
      for (const el of event.composedPath()) {
        if (el && el.getAttribute && el.hasAttribute('data-goto')) return el;
      }
      return null;
    };
    document.addEventListener('click', (event) => {
      const el = find(event);
      if (!el || event.defaultPrevented) return;
      const selection = window.getSelection ? String(window.getSelection()) : '';
      if (selection.length > 2 && el.tagName === 'TR') return;       // let people copy text out of tables
      event.preventDefault();
      window.__dihGoto(el.getAttribute('data-goto'));
    });
    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      const el = event.composedPath()[0];
      if (el && el.getAttribute && el.hasAttribute('data-goto')) {
        event.preventDefault();
        window.__dihGoto(el.getAttribute('data-goto'));
      }
    });
  }

  // a move to another page or asset starts at the top
  if (data && data.nav !== S.nav) {
    const first = S.nav === undefined;
    S.nav = data.nav;
    if (!first) { const main = document.querySelector('main'); if (main) main.scrollTo({ top: 0 }); }
  }
}
"""

_bridge = st.components.v2.component("dih_bridge", js=_JS)


def _on_goto() -> None:
    event = st.session_state.get("dih_bridge")
    payload = event.get("goto") if event is not None else None
    if payload and payload.get("target"):
        router.handle(payload["target"])


def mount() -> None:
    _bridge(key="dih_bridge", data={"nav": st.session_state.get("nav_count", 0)}, on_goto_change=_on_goto)
