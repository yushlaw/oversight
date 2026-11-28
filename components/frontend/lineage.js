// Interactive data-lineage graph.
//
// Python sends the nodes, edges and column mappings around a focus asset; everything
// else happens here: direction and depth, table/column level, layered left-to-right
// layout, pan and zoom, search, expand/collapse, dependency highlighting and the
// contextual detail panel. Navigation out of the graph goes through goto().
// Card geometry. A graph that shares the screen (options.compact) uses narrower cards set closer
// together, with larger type, so that more of it stays readable when it is scaled to fit.
const GEO = { w: 236, h: 74, gx: 84, gy: 16, colW: 264, pad: 34, tile: 38 };
const GEO_COMPACT = { w: 212, h: 68, gx: 44, gy: 12, colW: 244, pad: 12, tile: 32 };
const HEAD_SPACE = 40;
const COL_HEAD = 52, COL_ROW = 25, COL_PAD = 8, COL_MAX = 9, COMPACT_H = 58, DUMMY_H = 6;
const STAGE_LABEL = ['Source systems', 'Source tables', 'Ingestion', 'Warehouse', 'Transformations', 'Marts & targets', 'Reports & consumers'];
const TONE_ICON = { ok: 'check-circle', warn: 'clock', bad: 'x-circle', muted: 'minus-circle' };
// The two expanded sizes, as [icon, tooltip] for the header button that turns each on, and off again.
const SIZES = {
  large: { off: ['expand', 'Larger view'], on: ['shrink', 'Back to normal size (Esc)'] },
  full: { off: ['maximize', 'Full screen'], on: ['minimize', 'Exit full screen (Esc)'] },
};
// The header condenses in steps to stay on one row: FIT_STEPS of them, .fit-1 … in lineage.css. The title's
// second line is cut short whenever it has to be; the title itself only from step FIT_CUT on, once spacing
// and the finder have given what they can, and never to less than TITLE_MIN pixels.
const FIT_STEPS = 8, FIT_CUT = 2, TITLE_MIN = 96;
// A control's label, with the short form a narrow header switches to.
const label = (text, short) => `<span class="lg-l">${text}</span>${short ? `<span class="lg-s">${short}</span>` : ''}`;

const SKELETON = `
  <div class="lg-head">
    <div class="lg-title">${ic('lineage', 20)}<div><b></b><span></span></div></div>
    <div class="lg-tools">
      <div class="lg-seg lg-blue" data-ctl="dir">
        <button data-v="up" title="Upstream">${label('Upstream', 'Up')}</button>
        <button data-v="down" title="Downstream">${label('Downstream', 'Down')}</button>
        <button data-v="both" title="End-to-end: upstream and downstream">${label('End-to-end', 'Both')}</button>
      </div>
      <div class="lg-seg" data-ctl="level">
        <button data-v="asset" title="Assets only — pipelines are folded into the connections">${ic('database', 13)}${label('Assets')}</button>
        <button data-v="table" title="Pipelines — show every ETL process and transformation job">${ic('shuffle', 13)}${label('Pipelines')}</button>
        <button data-v="column" title="Columns — column-level lineage">${ic('columns', 13)}${label('Columns')}</button>
      </div>
      <div class="lg-seg" data-ctl="depth" title="Depth — data-asset hops from the selected asset"><span>Depth</span><button data-v="1">1</button><button data-v="2">2</button><button data-v="3">3</button><button data-v="99">All</button></div>
      <div class="lg-find">${ic('search', 14)}<input type="text" placeholder="Find in lineage" spellcheck="false" aria-label="Find in lineage"/><em></em></div>
    </div>
    <div class="lg-seg lg-win" role="group" aria-label="Graph size"><button data-size="large"></button><button data-size="full"></button></div>
  </div>
  <div class="lg-body">
    <div class="lg-canvas">
      <div class="lg-vp">
        <svg class="lg-edges" width="10" height="10">
          <defs>
            <marker id="lg-a" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1.5 9 5 1 8.5" fill="none" stroke="#B4C0D2" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></marker>
            <marker id="lg-a-hi" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1.5 9 5 1 8.5" fill="none" stroke="#2563EB" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>
            <marker id="lg-a-bad" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1.5 9 5 1 8.5" fill="none" stroke="#DC3C3D" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>
            <marker id="lg-a-warn" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1.5 9 5 1 8.5" fill="none" stroke="#D98A00" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>
          </defs>
          <g class="lg-eg"></g>
        </svg>
        <div class="lg-heads"></div>
        <div class="lg-nodes"></div>
      </div>
      <div class="lg-bar">
        <button data-act="locate" title="Centre on the focus asset">${ic('crosshair', 16)}</button>
        <button data-act="zin" title="Zoom in">${ic('plus', 16)}</button>
        <button data-act="zout" title="Zoom out">${ic('minus', 16)}</button>
        <button data-act="fit" title="Fit to view">${ic('grid', 16)}</button>
      </div>
      <div class="lg-mini" title="Overview — click to move"><svg></svg></div>
      <div class="lg-legend"></div>
      <div class="lg-empty" hidden></div>
    </div>
    <aside class="lg-panel" hidden></aside>
  </div>`;

class LineageView {
  constructor(root) {
    this.el = document.createElement('div');
    this.el.className = 'lg';
    this.el.innerHTML = SKELETON;
    // The slot is the graph's place in the page: it keeps the graph's height while the graph is expanded out of it.
    this.slot = document.createElement('div');
    this.slot.className = 'lg-slot';
    this.slot.appendChild(this.el);
    root.appendChild(this.slot);
    const q = (s) => this.el.querySelector(s);
    this.canvas = q('.lg-canvas'); this.vp = q('.lg-vp'); this.svg = q('.lg-edges'); this.eg = q('.lg-eg');
    this.nodesEl = q('.lg-nodes'); this.headsEl = q('.lg-heads'); this.panel = q('.lg-panel'); this.mini = q('.lg-mini svg');
    this.findInput = q('.lg-find input'); this.findCount = q('.lg-find em'); this.legend = q('.lg-legend'); this.emptyEl = q('.lg-empty');
    this.head = q('.lg-head'); this.titleText = q('.lg-title > div');
    this.t = { x: 0, y: 0, k: 1 };
    this.st = { dir: 'both', depth: 2, level: 'table' };
    this.collapsed = new Set(); this.expanded = new Set(); this.wideCols = new Set();
    this.sel = null; this.selCol = null; this.selEdge = null; this.hover = null; this.search = ''; this.hitIdx = -1;
    this.nodes = new Map(); this.out = new Map(); this.inn = new Map(); this.colOut = new Map(); this.colIn = new Map();
    this.L = { items: new Map(), edges: [], colEdges: [], w: 0, h: 0 };
    // An expanded graph is shown as a popover, over a second one that dims the page: popovers sit in the
    // browser's top layer, above the sidebar and the sticky header whatever stacking contexts the page has.
    this.size = 'normal';
    this.shade = document.createElement('div');
    this.shade.className = 'lg-shade';
    if (this.el.togglePopover) { this.shade.setAttribute('popover', 'manual'); root.appendChild(this.shade); }
    else q('.lg-win').hidden = true;
    this.bind();
    this.syncSize();
    if (document.fonts) document.fonts.ready.then(() => this.fitHead());      // text widths change when a web font arrives
  }

  // ================================================================ data
  update(data) {
    const o = data.options || {};
    this.opts = o;
    // a number is pixels; a string is any CSS length, e.g. a calc() on a variable the page sets
    this.slot.style.setProperty('--lg-h', typeof o.height === 'string' ? o.height : (o.height || 620) + 'px');
    this.el.classList.toggle('is-impact', o.mode === 'impact');
    this.el.classList.toggle('is-compact', !!o.compact);
    this.findInput.placeholder = o.compact ? 'Find asset' : 'Find in lineage';
    const head = this.el.querySelector('.lg-title');
    head.querySelector('b').textContent = o.title || 'Data Lineage';
    head.querySelector('span').textContent = o.subtitle || 'Explore the upstream and downstream data journey';
    const controls = o.controls || {};
    this.el.querySelectorAll('[data-ctl]').forEach((c) => { c.hidden = controls[c.dataset.ctl] === false; });

    if (data.version !== this.version) {
      const first = this.version === undefined;
      const refocus = (data.focus || null) !== this.focus;
      // The page can change direction, depth, level or mode for the same focus (the impact
      // overlay does); that resets the view just as a new focus does.
      const optKey = [o.direction, o.depth, o.level, o.mode].join('|');
      const reset = first || refocus || o.reset || optKey !== this.optKey;
      this.optKey = optKey;
      this.version = data.version;
      this.focus = data.focus || null;
      this.index(data);
      if (reset) {
        this.st = { dir: o.direction || 'both', depth: o.depth || 2, level: o.level || 'table' };
        this.collapsed.clear(); this.expanded.clear(); this.wideCols.clear();
        this.sel = null; this.selCol = null; this.selEdge = null; this.search = ''; this.findInput.value = '';
        this.backLevel = null; this.optCol = null;
      }
      // A column the page asks to trace switches to column level; when the page lets go
      // of it, the graph returns to the level it was on.
      const col = o.selectColumn && this.colIndex.has(o.selectColumn) ? o.selectColumn : null;
      if (col) {
        if (this.st.level !== 'column') { this.backLevel = this.st.level; this.st.level = 'column'; }
        this.selCol = col; this.sel = null; this.selEdge = null;
      } else if (this.optCol) {
        this.selCol = null;
        if (this.backLevel) { this.st.level = this.backLevel; this.backLevel = null; }
      }
      this.optCol = col;
      this.nodesEl.innerHTML = '';
      this.renderPanel();
      this.relayout(true, true);
    }
    this.syncControls();
    this.fitHead();
  }

  // ================================================================ header
  // Keep the header on one row: take the condensing steps of the stylesheet one at a time until it fits.
  // Runs whenever the graph's size or the header's content changes.
  fitHead() {
    const cl = this.el.classList;
    cl.add('is-fitting');
    for (let n = 0; n <= FIT_STEPS; n++) {
      for (let i = 1; i <= FIT_STEPS; i++) cl.toggle('fit-' + i, i <= n);
      if (this.headFits(n)) break;
    }
    cl.remove('is-fitting');
  }

  headFits(step) {
    // the size buttons come last: they must end inside the header's padding
    const room = this.head.getBoundingClientRect().right - parseFloat(getComputedStyle(this.head).paddingRight);
    if (this.head.lastElementChild.getBoundingClientRect().right > room + 1) return false;
    // the title gives way before the controls do, but only so far
    const title = this.titleText.firstElementChild;
    const cut = title.scrollWidth - title.clientWidth > 1;
    return !cut || (step >= FIT_CUT && title.clientWidth >= TITLE_MIN);
  }

  index(data) {
    this.nodes = new Map(data.nodes.map((n) => [n.id, n]));
    this.edges = data.edges.filter((e) => this.nodes.has(e.s) && this.nodes.has(e.t));
    this.out = new Map(); this.inn = new Map();
    for (const id of this.nodes.keys()) { this.out.set(id, []); this.inn.set(id, []); }
    for (const e of this.edges) { this.out.get(e.s).push(e); this.inn.get(e.t).push(e); }
    this.colEdges = data.colEdges || [];
    this.colOut = new Map(); this.colIn = new Map(); this.colIndex = new Map();
    for (const n of this.nodes.values()) (n.columns || []).forEach((c, i) => this.colIndex.set(n.id + '.' + c.n, { node: n, col: c, i }));
    for (const ce of this.colEdges) {
      if (!this.colOut.has(ce.s)) this.colOut.set(ce.s, []);
      if (!this.colIn.has(ce.t)) this.colIn.set(ce.t, []);
      this.colOut.get(ce.s).push(ce); this.colIn.get(ce.t).push(ce);
    }
    this.colRefs = new Map();
    for (const r of data.colRefs || []) { if (!this.colRefs.has(r.c)) this.colRefs.set(r.c, []); this.colRefs.get(r.c).push(r); }
    this.badges = (data.options || {}).badges || {};
  }

  nav(target) { goto(target, this.el); }

  // When the page owns the traced column (columnTarget), ending the trace inside the graph
  // has to be reported, or the page would go on showing a column that is no longer traced.
  releaseColumn() {
    if (!this.opts.columnTarget || !this.optCol) return;
    const col = this.optCol;
    this.optCol = null;
    this.nav(this.opts.columnClear || this.opts.columnTarget + col);
  }

  isPipe(id) { const n = this.nodes.get(id); return !!n && n.group === 'Pipeline'; }
  adj(id, dir) { return dir > 0 ? this.out.get(id).map((e) => e.t) : this.inn.get(id).map((e) => e.s); }

  // ================================================================ visible subgraph
  walk(dir) {
    const focus = this.focus;
    const best = new Map([[focus, { d: 0, a: this.st.depth }]]);
    const more = new Set();
    const dq = [focus];
    while (dq.length) {
      const id = dq.shift();
      const cur = best.get(id);
      if (id !== focus && this.collapsed.has(id)) { if (this.adj(id, dir).length) more.add(id); continue; }
      let allow = cur.a;
      if (this.expanded.has(id)) allow = Math.max(allow, cur.d + 1);
      for (const nid of this.adj(id, dir)) {
        const cost = this.isPipe(nid) ? 0 : 1;
        const nd = cur.d + cost;
        if (nd > allow) { more.add(id); continue; }
        const old = best.get(nid);
        if (!old || nd < old.d || allow > old.a) {
          best.set(nid, { d: old ? Math.min(old.d, nd) : nd, a: old ? Math.max(old.a, allow) : allow });
          if (cost === 0) dq.unshift(nid); else dq.push(nid);
        }
      }
    }
    best.delete(focus);
    // a pipeline with nothing visible beyond it is noise: fold it into an expand handle on its near side
    for (const id of [...best.keys()]) {
      if (!this.isPipe(id)) continue;
      if (!this.adj(id, dir).some((n) => best.has(n))) {
        best.delete(id);
        for (const near of this.adj(id, -dir)) more.add(near);
      }
    }
    return { best, more };
  }

  computeVisible() {
    const side = new Map(), more = new Set();
    if (!this.focus || !this.nodes.has(this.focus)) {
      for (const id of this.nodes.keys()) side.set(id, 0);
      return { side, more, focused: false };
    }
    side.set(this.focus, 0);
    if (this.st.dir !== 'down') { const r = this.walk(-1); r.best.forEach((_, id) => side.set(id, -1)); r.more.forEach((id) => { if (side.get(id) === -1 || id === this.focus) more.add(id + '|-1'); }); }
    if (this.st.dir !== 'up') { const r = this.walk(1); r.best.forEach((_, id) => { if (!side.has(id)) side.set(id, 1); }); r.more.forEach((id) => { if (side.get(id) === 1 || id === this.focus) more.add(id + '|1'); }); }
    return { side, more, focused: true };
  }

  buildGraph() {
    const vis = this.computeVisible();
    const column = this.st.level === 'column';
    // "Assets" and "Columns" fold pipelines into the connections between data assets. The asset
    // view keeps the job that builds the focus asset, because that is the one people ask about.
    const folded = this.st.level !== 'table';
    const builders = new Set(this.st.level === 'asset' && vis.focused ? this.inn.get(this.focus).map((e) => e.s) : []);
    const shown = (id) => !folded || !this.isPipe(id) || id === this.focus || builders.has(id);
    const ids = [...vis.side.keys()].filter(shown);
    const idSet = new Set(ids);
    const bypass = (s, t) => vis.focused && vis.side.get(s) < 0 && vis.side.get(t) > 0;
    const edges = [], seen = new Map();
    const rank = { active: 0, stale: 1, broken: 2 };
    const push = (s, t, status, note, via) => {
      if (s === t || bypass(s, t)) return;
      const key = s + '>' + t, old = seen.get(key);
      if (old) { if (rank[status] > rank[old.status]) { old.status = status; old.note = note; } if (via) old.via.push(via); return; }
      const e = { s, t, status, note, via: via ? [via] : [] };
      seen.set(key, e); edges.push(e);
    };
    for (const e of this.edges) {
      if (idSet.has(e.s) && idSet.has(e.t)) push(e.s, e.t, e.status, e.note);
    }
    if (folded) {
      for (const id of vis.side.keys()) {
        if (idSet.has(id)) continue;                 // only pipelines are ever folded away
        for (const a of this.inn.get(id)) for (const b of this.out.get(id)) {
          if (!idSet.has(a.s) || !idSet.has(b.t)) continue;
          const worst = rank[a.status] >= rank[b.status] ? a : b;
          push(a.s, b.t, worst.status, worst.note, id);
        }
      }
    }
    const pairs = new Set(edges.map((e) => e.s + '>' + e.t));
    const colEdges = column ? this.colEdges.filter((ce) => pairs.has(ce.s.split('.')[0] + '>' + ce.t.split('.')[0])) : [];
    const g = { ids, side: vis.side, more: vis.more, edges, colEdges, focused: vis.focused, column, trace: false };

    // Tracing a column: keep only the tables the value actually passes through.
    if (column && this.selCol && idSet.has(this.selCol.split('.')[0])) {
      const chain = this.chainOf(this.selCol, colEdges);
      const tables = new Set([...chain].map((c) => c.split('.')[0]));
      g.ids = ids.filter((id) => tables.has(id));
      g.edges = edges.filter((e) => tables.has(e.s) && tables.has(e.t));
      g.colEdges = colEdges.filter((ce) => chain.has(ce.s) && chain.has(ce.t));
      g.focused = vis.focused && tables.has(this.focus);
      g.trace = true;
    }
    return g;
  }

  // Which columns a table card lists. While a column is being traced, cards on its
  // path list only the columns on that path and every other card folds to its header,
  // so the trace stays readable; otherwise each card shows its first few columns.
  shownColumns(node, linked, chain) {
    const cols = node.columns || [];
    if (this.wideCols.has(node.id)) return { rows: cols, more: 0 };
    if (chain) {
      const rows = cols.filter((c) => chain.has(node.id + '.' + c.n));
      return { rows, more: cols.length - rows.length };
    }
    if (cols.length <= COL_MAX) return { rows: cols, more: 0 };
    const keep = new Set();
    cols.forEach((c) => { if (c.pk) keep.add(c.n); });
    cols.forEach((c) => { if (keep.size < COL_MAX && linked.has(node.id + '.' + c.n)) keep.add(c.n); });
    for (const c of cols) { if (keep.size >= COL_MAX) break; keep.add(c.n); }
    const rows = cols.filter((c) => keep.has(c.n));
    return { rows, more: cols.length - rows.length };
  }

  chainOf(colId, colEdges) {
    const chain = new Set([colId]);
    const visible = new Set(colEdges);
    const go = (id, map, key) => { for (const ce of map.get(id) || []) { if (!visible.has(ce)) continue; if (!chain.has(ce[key])) { chain.add(ce[key]); go(ce[key], map, key); } } };
    go(colId, this.colIn, 's'); go(colId, this.colOut, 't');
    return chain;
  }

  // ================================================================ layout
  layout(g) {
    const succ = new Map(), pred = new Map();
    g.ids.forEach((id) => { succ.set(id, []); pred.set(id, []); });
    g.edges.forEach((e) => { succ.get(e.s).push(e.t); pred.get(e.t).push(e.s); });

    // topological order
    const indeg = new Map(g.ids.map((id) => [id, pred.get(id).length]));
    const order = [], queue = g.ids.filter((id) => indeg.get(id) === 0);
    while (queue.length) {
      const id = queue.shift(); order.push(id);
      for (const t of succ.get(id)) { indeg.set(t, indeg.get(t) - 1); if (indeg.get(t) === 0) queue.push(t); }
    }
    g.ids.forEach((id) => { if (!order.includes(id)) order.push(id); });

    // ranks: longest path, measured from the focus when there is one
    const rank = new Map();
    if (g.focused) {
      const up = new Map([[this.focus, 0]]), down = new Map([[this.focus, 0]]);
      for (const id of [...order].reverse()) {
        if (g.side.get(id) !== -1) continue;
        let m = 1; for (const s of succ.get(id)) if (up.has(s)) m = Math.max(m, up.get(s) + 1);
        up.set(id, m);
      }
      for (const id of order) {
        if (g.side.get(id) !== 1) continue;
        let m = 1; for (const p of pred.get(id)) if (down.has(p)) m = Math.max(m, down.get(p) + 1);
        down.set(id, m);
      }
      g.ids.forEach((id) => rank.set(id, g.side.get(id) < 0 ? -up.get(id) : (g.side.get(id) > 0 ? down.get(id) : 0)));
    } else {
      for (const id of order) { let m = 0; for (const p of pred.get(id)) m = Math.max(m, (rank.get(p) || 0) + 1); rank.set(id, m); }
      for (const id of [...order].reverse()) {          // pull each source next to what it feeds
        if (pred.get(id).length || !succ.get(id).length) continue;
        rank.set(id, Math.min(...succ.get(id).map((s) => rank.get(s))) - 1);
      }
    }
    const minRank = Math.min(...rank.values());
    rank.forEach((v, k) => rank.set(k, v - minRank));
    const nRanks = Math.max(...rank.values()) + 1;

    // A column with many assets switches the whole graph to compact cards so it still fits on screen.
    const perRank = new Array(nRanks).fill(0);
    rank.forEach((r) => { perRank[r]++; });
    const geo = this.opts.compact ? GEO_COMPACT : GEO;
    const dense = !g.column && Math.max(...perRank) > 9;
    this.el.classList.toggle('is-dense', dense);
    const nodeH = dense ? 50 : geo.h, gapY = dense ? 9 : geo.gy;

    // items (real nodes + dummies that route long edges between the cards)
    const linked = new Set();
    g.colEdges.forEach((ce) => { linked.add(ce.s); linked.add(ce.t); });
    const chain = g.column && this.selCol && this.colIndex.has(this.selCol) ? this.chainOf(this.selCol, g.colEdges) : null;
    this.chain = chain;
    const items = new Map();
    const layers = Array.from({ length: nRanks }, () => []);
    const W = g.column ? geo.colW : geo.w;
    for (const id of g.ids) {
      const node = this.nodes.get(id);
      const it = { id, node, r: rank.get(id), w: W, real: true, up: [], dn: [], y: 0 };
      if (g.column && node.columns && node.columns.length) {
        const sc = this.shownColumns(node, linked, chain);
        it.rows = sc.rows; it.moreCols = sc.more; it.hasCols = true;
        const footer = sc.more || this.wideCols.has(id) ? COL_ROW : 0;
        it.h = COL_HEAD + sc.rows.length * COL_ROW + footer + (sc.rows.length || footer ? COL_PAD : 0);
      } else it.h = g.column ? COMPACT_H : nodeH;
      items.set(id, it); layers[it.r].push(it);
    }
    let dn = 0;
    for (const e of g.edges) {
      const a = items.get(e.s), b = items.get(e.t);
      e.route = [];
      let prev = a;
      for (let r = a.r + 1; r < b.r; r++) {
        const d = { id: '~' + (dn++), r, w: W, h: DUMMY_H, real: false, up: [], dn: [], y: 0 };
        items.set(d.id, d); layers[r].push(d); e.route.push(d);
        prev.dn.push(d); d.up.push(prev); prev = d;
      }
      prev.dn.push(b); b.up.push(prev);
    }

    // ordering: barycentre sweeps to reduce crossings
    const stageOf = (it) => (it.real ? typeMeta(it.node.type).stage : 99);
    layers.forEach((layer) => {
      layer.sort((p, q) => stageOf(p) - stageOf(q) || (p.real && q.real ? p.node.name.localeCompare(q.node.name) : 0));
      layer.forEach((it, i) => { it.pos = i; });
    });
    const sweep = (layer, key) => {
      layer.forEach((it) => { const nb = it[key]; it.bc = nb.length ? nb.reduce((s, n) => s + n.pos, 0) / nb.length : it.pos; });
      layer.sort((p, q) => p.bc - q.bc || p.pos - q.pos);
      layer.forEach((it, i) => { it.pos = i; });
    };
    for (let pass = 0; pass < 10; pass++) {
      for (let r = 1; r < nRanks; r++) sweep(layers[r], 'up');
      for (let r = nRanks - 2; r >= 0; r--) sweep(layers[r], 'dn');
    }

    // vertical placement: pull each item towards its neighbours while keeping order and spacing
    const gap = (p, q) => (p.real && q.real ? gapY : 8);
    layers.forEach((layer) => {
      let y = 0;
      layer.forEach((it, i) => { if (i) y += gap(layer[i - 1], it); it.y = y; y += it.h; });
      const shift = y / 2;
      layer.forEach((it) => { it.y -= shift; });
    });
    const place = (layer, key) => {
      const want = layer.map((it) => { const nb = it[key]; return nb.length ? nb.reduce((s, n) => s + n.y + n.h / 2, 0) / nb.length - it.h / 2 : it.y; });
      const a = [], b = new Array(layer.length);
      layer.forEach((it, i) => { a.push(i ? Math.max(want[i], a[i - 1] + layer[i - 1].h + gap(layer[i - 1], it)) : want[i]); });
      for (let i = layer.length - 1; i >= 0; i--) b[i] = i < layer.length - 1 ? Math.min(want[i], b[i + 1] - layer[i].h - gap(layer[i], layer[i + 1])) : want[i];
      layer.forEach((it, i) => { it.y = (a[i] + b[i]) / 2; });
    };
    for (let pass = 0; pass < 8; pass++) {
      for (let r = 1; r < nRanks; r++) place(layers[r], 'up');
      for (let r = nRanks - 2; r >= 0; r--) place(layers[r], 'dn');
    }
    if (g.focused) {       // one last pass outwards from the focus keeps its neighbours centred on it
      const fr = items.get(this.focus).r;
      for (let r = fr + 1; r < nRanks; r++) place(layers[r], 'up');
      for (let r = fr - 1; r >= 0; r--) place(layers[r], 'dn');
    }
    let top = Infinity, bottom = -Infinity;
    items.forEach((it) => { top = Math.min(top, it.y); bottom = Math.max(bottom, it.y + it.h); });
    items.forEach((it) => { it.y = it.y - top + HEAD_SPACE; it.x = it.r * (W + geo.gx); });

    return { items, layers, edges: g.edges, colEdges: g.colEdges, w: nRanks * (W + geo.gx) - geo.gx, h: bottom - top + HEAD_SPACE, W, gx: geo.gx, g };
  }

  // ================================================================ rendering
  relayout(fit, instant) {
    const g = this.buildGraph();
    if (!g.ids.length) return;
    this.L = this.layout(g);
    this.renderNodes(instant);
    this.renderHeads();
    this.renderEdges(instant);
    this.renderLegend();
    this.paint();
    this.emptyEl.hidden = g.ids.length > 1;
    if (!this.emptyEl.hidden) {
      const word = this.st.dir === 'up' ? 'upstream ' : (this.st.dir === 'down' ? 'downstream ' : '');
      const text = g.trace ? 'This column has no documented column-level lineage in the current view.' : `No ${word}lineage is documented for this asset.`;
      this.emptyEl.innerHTML = `${ic('unlink', 18)}<span>${text}</span>`;
    } else if (g.column && !g.trace) {
      this.emptyEl.hidden = false;
      this.emptyEl.innerHTML = `${ic('columns', 16)}<span>Select a column to trace where it comes from and what it feeds.</span>`;
    }
    if (fit) this.fit(!instant);
    else this.applyTransform(true);
  }

  toggleFor(it) {
    const g = this.L.g;
    if (!g.focused || g.trace || it.id === this.focus) return '';
    const side = g.side.get(it.id);
    const far = side < 0 ? it.up.length : it.dn.length;
    const canExpand = g.more.has(it.id + '|' + side);
    if (!far && !canExpand) return '';
    return `<button class="lg-tg ${side < 0 ? 'is-l' : 'is-r'}" data-tg="${esc(it.id)}" title="${far ? 'Collapse' : 'Expand'}">${ic(far ? 'minus' : 'plus', 11)}</button>`;
  }

  nodeHtml(it) {
    const n = it.node, m = typeMeta(n.type);
    const badge = this.badges[n.id];
    const flag = n.id === this.focus ? `<span class="lg-flag">${esc(this.opts.flag || 'This asset')}</span>` : '';
    const pill = badge ? `<span class="lg-pill t-${esc(badge.tone)}">${esc(badge.label)}</span>` : '';
    const gap = n.lineageStatus !== 'Complete' ? `<span class="lg-gap" title="Lineage ${esc((n.lineageStatus || '').toLowerCase())}">${ic('unlink', 11)}</span>` : '';
    if (this.st.level === 'column') {
      if (!it.hasCols) {
        return `${flag}${pill}<div class="lg-chead is-compact">${typeTile(n.type, 30)}<div class="lg-nb"><div class="lg-nn">${esc(n.name)}</div><div class="lg-nt">${esc(m.short)} · no column mapping</div></div></div>${this.toggleFor(it)}`;
      }
      const rows = it.rows.map((c) => `<div class="lg-crow" data-col="${esc(n.id + '.' + c.n)}"><i class="${c.pk ? 'is-pk' : ''}">${c.pk ? ic('key', 10) : ''}</i><span class="lg-cn">${esc(c.n)}</span>${c.pii ? '<b>PII</b>' : ''}<span class="lg-ct">${esc(c.t.split('(')[0])}</span></div>`).join('');
      const more = it.moreCols ? `<div class="lg-cmore" data-more="${esc(n.id)}">${it.rows.length ? '+ ' + it.moreCols + ' more columns' : 'Show ' + it.moreCols + ' columns'}</div>`
        : (this.wideCols.has(n.id) ? `<div class="lg-cmore" data-more="${esc(n.id)}">Show fewer</div>` : '');
      return `${flag}${pill}${gap}<div class="lg-chead">${typeTile(n.type, 30)}<div class="lg-nb"><div class="lg-nn">${esc(n.name)}</div><div class="lg-nt mono">${esc(n.tech)}</div></div></div><div class="lg-crows">${rows}${more}</div>${this.toggleFor(it)}`;
    }
    return `${flag}${pill}${gap}${typeTile(n.type, (this.opts.compact ? GEO_COMPACT : GEO).tile)}
      <div class="lg-nb"><div class="lg-nn">${esc(n.name)}</div><div class="lg-nt mono">${esc(n.tech)}</div>
      <div class="lg-ns t-${esc(n.tone)}">${ic(TONE_ICON[n.tone] || 'check-circle', 12)}<span>${esc(n.status)}</span></div></div>${this.toggleFor(it)}`;
  }

  renderNodes(instant) {
    const keep = new Set();
    this.L.items.forEach((it) => {
      if (!it.real) return;
      keep.add(it.id);
      let el = this.nodesEl.querySelector(`[data-id="${CSS.escape(it.id)}"]`);
      const fresh = !el;
      if (fresh) {
        el = document.createElement('div');
        el.dataset.id = it.id;
        el.style.opacity = '0';
        this.nodesEl.appendChild(el);
      }
      const n = it.node;
      el.className = `lg-node g-${n.group.toLowerCase()} ${this.st.level === 'column' ? 'lg-cnode' : ''} tone-${n.tone} ${n.id === this.focus ? 'is-focus' : ''} ${n.lineageStatus !== 'Complete' ? 'is-gap' : ''} ${this.badges[n.id] ? 'has-pill b-' + this.badges[n.id].tone : ''}`;
      el.style.width = it.w + 'px';
      el.style.height = it.h + 'px';
      el.innerHTML = this.nodeHtml(it);
      if (fresh || instant) el.style.transition = 'none';
      el.style.transform = `translate(${it.x}px, ${it.y}px)`;
      if (fresh || instant) { void el.offsetWidth; el.style.transition = ''; }
      requestAnimationFrame(() => { el.style.opacity = ''; });
    });
    this.nodesEl.querySelectorAll('.lg-node').forEach((el) => { if (!keep.has(el.dataset.id)) el.remove(); });
    this.vp.style.width = this.L.w + 'px';
    this.vp.style.height = this.L.h + 'px';
  }

  renderHeads() {
    const focusRank = this.L.g.focused ? this.L.items.get(this.focus).r : -1;
    this.headsEl.innerHTML = this.L.layers.map((layer, r) => {
      const real = layer.filter((it) => it.real);
      if (!real.length) return '';
      const counts = {};
      real.forEach((it) => { const s = typeMeta(it.node.type).stage; counts[s] = (counts[s] || 0) + 1; });
      const top = Object.keys(counts).sort((a, b) => counts[b] - counts[a] || a - b)[0];
      let label = STAGE_LABEL[top];
      if (r === focusRank && real.length === 1) label = this.opts.mode === 'impact' ? 'Change origin' : 'Selected asset';
      return `<div class="lg-colh" style="left:${r * (this.L.W + this.L.gx)}px;width:${this.L.W}px"><span>${esc(label)}</span><em>${real.length}</em></div>`;
    }).join('');
  }

  anchor(id, colName, right) {
    const it = this.L.items.get(id);
    let y = it.y + it.h / 2;
    if (colName && it.rows) {
      const i = it.rows.findIndex((c) => c.n === colName);
      y = it.y + COL_HEAD + (i >= 0 ? i : it.rows.length) * COL_ROW + COL_ROW / 2;
    }
    return { x: right ? it.x + it.w : it.x, y };
  }

  pathFor(a, b, route) {
    let d = `M${a.x.toFixed(1)} ${a.y.toFixed(1)}`, p = a;
    const curve = (q) => { const dx = Math.max((q.x - p.x) * 0.5, 22); d += ` C${(p.x + dx).toFixed(1)} ${p.y.toFixed(1)} ${(q.x - dx).toFixed(1)} ${q.y.toFixed(1)} ${q.x.toFixed(1)} ${q.y.toFixed(1)}`; p = q; };
    for (const dm of route || []) {
      curve({ x: dm.x, y: dm.y + dm.h / 2 });
      p = { x: dm.x + dm.w, y: dm.y + dm.h / 2 };
      d += ` L${p.x.toFixed(1)} ${p.y.toFixed(1)}`;
    }
    curve({ x: b.x - 3, y: b.y });
    return d;
  }

  renderEdges(instant) {
    this.svg.setAttribute('width', Math.max(this.L.w, 10));
    this.svg.setAttribute('height', Math.max(this.L.h, 10));
    let html = '';
    const routeOf = new Map();
    this.nodesEl.querySelectorAll('.lg-ebadge').forEach((b) => b.remove());
    this.L.edges.forEach((e, i) => {
      routeOf.set(e.s + '>' + e.t, e.route);
      const a = this.anchor(e.s, null, true), b = this.anchor(e.t, null, false);
      const hasCols = this.L.g.column && this.L.colEdges.some((ce) => ce.s.split('.')[0] === e.s && ce.t.split('.')[0] === e.t);
      const d = this.pathFor(a, b, e.route);
      if (!hasCols) html += `<path class="lg-e st-${e.status} ${this.L.g.column ? 'is-thin' : ''}" data-e="${i}" d="${d}" marker-end="url(#lg-a${e.status === 'broken' ? '-bad' : (e.status === 'stale' ? '-warn' : '')})"/>`;
      if (e.status !== 'active') {
        const mid = e.route.length ? { x: e.route[0].x + e.route[0].w / 2, y: e.route[0].y + e.route[0].h / 2 } : { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
        const el = document.createElement('button');
        el.className = `lg-ebadge st-${e.status}`;
        el.dataset.edge = String(i);
        el.title = (e.status === 'broken' ? 'Broken dependency' : 'Stale dependency') + (e.note ? ' — ' + e.note : '');
        el.innerHTML = ic(e.status === 'broken' ? 'x' : 'clock', 11);
        el.style.transform = `translate(${mid.x - 10}px, ${mid.y - 10}px)`;
        this.nodesEl.appendChild(el);
      }
    });
    this.L.colEdges.forEach((ce, i) => {
      const [sa, sc] = ce.s.split('.'), [ta, tc] = ce.t.split('.');
      if (!this.L.items.has(sa) || !this.L.items.has(ta)) return;
      const d = this.pathFor(this.anchor(sa, sc, true), this.anchor(ta, tc, false), routeOf.get(sa + '>' + ta));
      html += `<path class="lg-ce" data-ce="${i}" d="${d}"/>`;
    });
    this.eg.innerHTML = html;
    if (!instant) { this.svg.classList.add('is-moving'); clearTimeout(this.edgeTimer); this.edgeTimer = setTimeout(() => this.svg.classList.remove('is-moving'), 260); }
  }

  renderLegend() {
    const statuses = new Set(this.L.edges.map((e) => e.status));
    let html = '<span><i class="l-active"></i>Data flow</span>';
    if (statuses.has('stale')) html += '<span><i class="l-stale"></i>Stale</span>';
    if (statuses.has('broken')) html += '<span><i class="l-broken"></i>Broken</span>';
    if (this.opts.mode === 'impact') html += '<span><b class="l-direct"></b>Direct</span><span><b class="l-indirect"></b>Indirect</span>';
    html += '<span class="lg-hint"><kbd>Ctrl</kbd> + scroll to zoom · drag to pan</span>';
    this.legend.innerHTML = html;
  }

  // ---------------------------------------------------------------- highlight state
  reach(start, forward) {
    const seen = new Set(), stack = [start];
    while (stack.length) {
      const id = stack.pop();
      for (const e of this.L.edges) {
        const nxt = forward ? (e.s === id ? e.t : null) : (e.t === id ? e.s : null);
        if (nxt && !seen.has(nxt)) { seen.add(nxt); stack.push(nxt); }
      }
    }
    return seen;
  }

  hits() {
    const q = this.search;
    if (!q) return [];
    const out = [];
    this.L.items.forEach((it) => {
      if (!it.real) return;
      const n = it.node;
      const hay = (n.name + ' ' + n.tech + ' ' + n.full + ' ' + n.type + ' ' + (n.columns || []).map((c) => c.n).join(' ')).toLowerCase();
      if (hay.includes(q)) out.push(it.id);
    });
    return out.sort((a, b) => this.L.items.get(a).x - this.L.items.get(b).x || this.L.items.get(a).y - this.L.items.get(b).y);
  }

  paint() {
    const hits = new Set(this.hits());
    const column = this.st.level === 'column';
    let rel = null, upSet = null, downSet = null;
    if (this.sel && this.L.items.has(this.sel)) {
      upSet = this.reach(this.sel, false); downSet = this.reach(this.sel, true);
      rel = new Set([this.sel, ...upSet, ...downSet]);
    }
    const chain = column ? this.chain : null;
    const chainAssets = chain ? new Set([...chain].map((c) => c.split('.')[0])) : null;
    this.nodesEl.querySelectorAll('.lg-node').forEach((el) => {
      const id = el.dataset.id;
      el.classList.toggle('is-sel', id === this.sel);
      el.classList.toggle('is-dim', (rel ? !rel.has(id) : false) || (chainAssets ? !chainAssets.has(id) : false) || (this.search ? !hits.has(id) : false));
      el.classList.toggle('is-hit', this.search ? hits.has(id) : false);
      if (column) el.querySelectorAll('.lg-crow').forEach((row) => {
        row.classList.toggle('is-sel', row.dataset.col === this.selCol);
        row.classList.toggle('is-on', !!chain && chain.has(row.dataset.col));
        row.classList.toggle('is-off', !!chain && !chain.has(row.dataset.col));
      });
    });
    this.eg.querySelectorAll('.lg-e').forEach((p) => {
      const e = this.L.edges[+p.dataset.e];
      let hi = false, dim = false;
      if (rel) { hi = (upSet.has(e.s) || e.s === this.sel) && (upSet.has(e.t) || e.t === this.sel) || (downSet.has(e.s) || e.s === this.sel) && (downSet.has(e.t) || e.t === this.sel); dim = !hi; }
      if (this.hover && (e.s === this.hover || e.t === this.hover)) hi = true;
      if (this.selEdge === e) hi = true;
      if (chain) dim = true;
      p.classList.toggle('is-hi', hi); p.classList.toggle('is-dim', dim && !hi);
      const marker = e.status === 'broken' ? '-bad' : (e.status === 'stale' ? '-warn' : (hi ? '-hi' : ''));
      p.setAttribute('marker-end', `url(#lg-a${marker})`);
    });
    this.eg.querySelectorAll('.lg-ce').forEach((p) => {
      const ce = this.L.colEdges[+p.dataset.ce];
      const on = !!chain && chain.has(ce.s) && chain.has(ce.t);
      p.classList.toggle('is-hi', on); p.classList.toggle('is-dim', !!chain && !on);
      p.setAttribute('marker-end', on ? 'url(#lg-a-hi)' : '');
    });
    const all = [...hits];
    this.findCount.textContent = this.search ? (all.length ? `${Math.max(this.hitIdx, 0) + 1}/${all.length}` : '0') : '';
    this.el.querySelector('.lg-find').classList.toggle('is-none', !!this.search && !all.length);
    this.el.querySelector('.lg-find').classList.toggle('has-q', !!this.search);
    this.drawMini();
  }

  // ---------------------------------------------------------------- viewport
  space() {
    const r = this.canvas.getBoundingClientRect();
    return { w: Math.max(r.width - (this.panel.hidden ? 0 : Math.min(360, r.width * 0.5)), 120), h: Math.max(r.height, 120), fullW: r.width };
  }

  applyTransform(animate) {
    this.vp.classList.toggle('is-anim', !!animate);
    this.vp.style.transform = `translate(${this.t.x.toFixed(1)}px, ${this.t.y.toFixed(1)}px) scale(${this.t.k.toFixed(4)})`;
    // the overview map only earns its space when part of the graph is off screen
    const s = this.space();
    const inView = this.t.x >= -2 && this.t.y >= -2 && this.t.x + this.L.w * this.t.k <= s.fullW + 2 && this.t.y + this.L.h * this.t.k <= s.h + 2;
    this.el.querySelector('.lg-mini').hidden = inView;
    this.drawMini();
  }

  fit(animate, force) {
    const s = this.space(), pad = (this.opts.compact ? GEO_COMPACT : GEO).pad;
    if (!this.L.w || !this.L.h) return;
    const ideal = Math.min((s.w - pad * 2 - 44) / this.L.w, (s.h - pad * 2 - 16) / this.L.h, 1.05);
    // Column cards are unreadable when shrunk to fit a tall graph: keep them legible and let the reader pan.
    const floor = !force && this.st.level === 'column' ? 0.62 : 0.2;
    const k = Math.max(floor, ideal);
    this.t = { k, x: 44 + (s.w - 44 - this.L.w * k) / 2, y: (s.h - this.L.h * k) / 2 - 6 };
    if (k > ideal + 0.001) {
      const anchorId = (this.selCol && this.selCol.split('.')[0]) || this.focus || this.sel;
      const it = anchorId && this.L.items.get(anchorId);
      if (it) this.t = { k, x: s.w / 2 - (it.x + it.w / 2) * k, y: s.h / 2 - (it.y + Math.min(it.h, 260) / 2) * k };
    }
    this.applyTransform(animate);
  }

  centerOn(id, k) {
    const it = this.L.items.get(id);
    if (!it) return;
    const s = this.space();
    const scale = k || Math.max(this.t.k, 0.85);
    this.t = { k: scale, x: s.w / 2 - (it.x + it.w / 2) * scale, y: s.h / 2 - (it.y + it.h / 2) * scale };
    this.applyTransform(true);
  }

  zoom(factor, cx, cy) {
    const s = this.space();
    const px = cx === undefined ? s.w / 2 : cx, py = cy === undefined ? s.h / 2 : cy;
    const k = Math.max(0.2, Math.min(2.2, this.t.k * factor));
    this.t = { k, x: px - (px - this.t.x) * (k / this.t.k), y: py - (py - this.t.y) * (k / this.t.k) };
    this.applyTransform(cx === undefined);
  }

  reveal(id) {       // keep a selected node clear of the detail panel
    const it = this.L.items.get(id);
    if (!it) return;
    const s = this.space();
    const right = (it.x + it.w) * this.t.k + this.t.x, left = it.x * this.t.k + this.t.x;
    if (right > s.w - 16) { this.t.x -= right - (s.w - 28); this.applyTransform(true); }
    else if (left < 56) { this.t.x += 64 - left; this.applyTransform(true); }
  }

  drawMini() {
    const mw = 168, mh = 100;
    if (!this.L.w) { this.mini.innerHTML = ''; return; }
    const k = Math.min((mw - 12) / this.L.w, (mh - 12) / this.L.h);
    const ox = (mw - this.L.w * k) / 2, oy = (mh - this.L.h * k) / 2;
    this.miniMap = { k, ox, oy };
    let html = '';
    this.L.items.forEach((it) => {
      if (!it.real) return;
      const m = typeMeta(it.node.type);
      const cls = it.id === this.focus ? 'm-focus' : (it.id === this.sel ? 'm-sel' : '');
      html += `<rect class="${cls}" x="${(ox + it.x * k).toFixed(1)}" y="${(oy + it.y * k).toFixed(1)}" width="${Math.max(it.w * k, 3).toFixed(1)}" height="${Math.max(it.h * k, 2).toFixed(1)}" rx="1.5" fill="${m.fg}" opacity="${it.id === this.focus ? 1 : 0.42}"/>`;
    });
    const s = this.space();
    const vx = ox + (-this.t.x / this.t.k) * k, vy = oy + (-this.t.y / this.t.k) * k;
    html += `<rect class="m-view" x="${vx.toFixed(1)}" y="${vy.toFixed(1)}" width="${(s.fullW / this.t.k * k).toFixed(1)}" height="${(s.h / this.t.k * k).toFixed(1)}" rx="3"/>`;
    this.mini.setAttribute('viewBox', `0 0 ${mw} ${mh}`);
    this.mini.innerHTML = html;
  }

  // 'normal' sits in the page; 'large' floats over the main area with the page dimmed behind it; 'full' fills
  // the window. Esc, the active button or a click on the dimmed page returns to normal.
  setSize(size) {
    if (size === this.size) return;
    const on = size !== 'normal';
    this.size = size;
    this.el.classList.toggle('is-large', size === 'large');
    this.el.classList.toggle('is-full', size === 'full');
    this.shade.togglePopover(on);                 // first, so that the graph is the one on top
    if (on) this.el.setAttribute('popover', 'manual');
    this.el.togglePopover(on);
    if (!on) this.el.removeAttribute('popover');  // a closed popover is not displayed at all
    this.place();
    this.syncSize();
    setTimeout(() => this.fit(false), 30);
  }

  // The larger view leaves the sidebar in sight: its left edge follows the main area's.
  place() {
    const main = document.querySelector('main');
    this.el.style.setProperty('--lg-left', (main ? Math.max(0, Math.round(main.getBoundingClientRect().left)) : 0) + 'px');
  }

  syncSize() {
    this.el.querySelectorAll('.lg-win button').forEach((b) => {
      const on = b.dataset.size === this.size;
      const [icon, label] = SIZES[b.dataset.size][on ? 'on' : 'off'];
      b.classList.toggle('is-on', on);
      b.innerHTML = ic(icon, 15);
      b.title = label;
      b.setAttribute('aria-label', label);
      b.setAttribute('aria-pressed', String(on));
    });
  }

  syncControls() {
    this.el.querySelectorAll('[data-ctl]').forEach((ctl) => {
      const val = String(this.st[ctl.dataset.ctl]);
      ctl.querySelectorAll('button').forEach((b) => b.classList.toggle('is-on', b.dataset.v === val));
    });
    const depth = this.el.querySelector('[data-ctl="depth"]');
    if (depth && !this.focus) depth.hidden = true;
    const dir = this.el.querySelector('[data-ctl="dir"]');
    if (dir && !this.focus) dir.hidden = true;
  }

  // ================================================================ selection & panel
  selectNode(id) {
    this.sel = id; this.selCol = null; this.selEdge = null;
    this.renderPanel(); this.paint();
    if (id) this.reveal(id);
  }

  selectColumn(colId) {
    this.selCol = colId === this.selCol ? null : colId; this.sel = null; this.selEdge = null;
    this.renderPanel();
    this.relayout(true);
  }

  deselect() {
    if (!this.sel && !this.selCol && !this.selEdge) return;
    const hadCol = !!this.selCol;
    this.sel = null; this.selCol = null; this.selEdge = null;
    this.renderPanel();
    if (!hadCol) { this.paint(); return; }
    const back = this.backLevel;
    this.backLevel = null;
    if (back) { this.st.level = back; this.nodesEl.innerHTML = ''; this.syncControls(); }
    this.relayout(true, !!back);
    this.releaseColumn();
  }

  miniRow(id, extra) {
    const n = this.nodes.get(id);
    if (!n) return '';
    return `<a class="lp-row" data-sel="${esc(id)}">${typeTile(n.type, 26)}<span class="lp-rb"><b>${esc(n.name)}</b><small>${esc(typeMeta(n.type).short)}${extra ? ' · ' + esc(extra) : ''}</small></span>${ic('chevron-right', 13, 'lp-chev')}</a>`;
  }

  listSection(title, ids, extraOf) {
    if (!ids.length) return `<div class="lp-sec">${esc(title)} <em>0</em></div><div class="lp-none">None documented</div>`;
    const shown = ids.slice(0, 7).map((id) => this.miniRow(id, extraOf ? extraOf(id) : '')).join('');
    return `<div class="lp-sec">${esc(title)} <em>${ids.length}</em></div><div class="lp-list">${shown}${ids.length > 7 ? `<div class="lp-none">+ ${ids.length - 7} more</div>` : ''}</div>`;
  }

  renderPanel() {
    let html = '';
    if (this.selCol && this.colIndex.has(this.selCol)) html = this.opts.panel === false ? '' : this.columnPanel(this.selCol);
    else if (this.selEdge) html = this.edgePanel(this.selEdge);
    else if (this.sel && this.nodes.has(this.sel)) html = this.nodePanel(this.nodes.get(this.sel));
    const was = this.panel.hidden;
    this.panel.hidden = !html;
    this.panel.innerHTML = html;
    this.panel.scrollTop = 0;
    if (was !== this.panel.hidden) this.drawMini();
  }

  kv(label, value) { return value ? `<div class="lp-kv"><span>${esc(label)}</span><span>${value}</span></div>` : ''; }

  nodePanel(n) {
    const m = typeMeta(n.type);
    const badges = [certBadge(n.certification), n.classification ? badge(n.classification, CLASS_TONE[n.classification], 'lock') : '',
      n.qualityStatus && n.qualityStatus !== 'Not monitored' ? badge('Quality ' + n.qualityStatus.toLowerCase(), DQ_TONE[n.qualityStatus]) : '',
      n.criticality ? badge(n.criticality + ' criticality', n.criticality === 'Critical' ? 'critical' : (n.criticality === 'High' ? 'serious' : 'neutral')) : ''].join('');
    let alerts = '';
    const push = (tone, title, text) => { alerts += `<div class="lp-alert t-${tone}">${ic(tone === 'critical' ? 'alert' : 'clock', 15)}<div><b>${esc(title)}</b>${text ? `<span>${esc(text)}</span>` : ''}</div></div>`; };
    for (const e of this.inn.get(n.id)) {
      if (e.status === 'broken') push('critical', 'Broken dependency on ' + this.nodes.get(e.s).name, e.note);
      else if (e.status === 'stale') push('warning', 'Stale input from ' + this.nodes.get(e.s).name, e.note);
    }
    if (n.job && n.job.failure) push('critical', n.job.status === 'Disabled' ? 'Job disabled' : 'Last run failed', n.job.failure);
    else if (n.stale) push('warning', 'Stale asset', n.status);
    if (n.lineageStatus && n.lineageStatus !== 'Complete') push('warning', 'Lineage ' + n.lineageStatus.toLowerCase(), 'Parts of this asset’s lineage are not documented in the catalogue.');

    const quality = n.quality === null || n.quality === undefined ? '' :
      `<span class="lp-q"><b>${n.quality.toFixed(1)}%</b><i class="t-${DQ_TONE[n.qualityStatus] === 'good' ? scoreTone(n.quality) : DQ_TONE[n.qualityStatus]}"><u style="width:${Math.max(0, Math.min(100, (n.quality - 85) / 15 * 100)).toFixed(0)}%"></u></i></span>`;
    const where = n.db ? esc(n.db) + (n.schema ? ' <i>/</i> ' + esc(n.schema) : '') : '';
    let details = this.kv('Asset type', esc(n.type) + (n.platform ? ` · ${esc(n.platform)}` : '')) + this.kv('Database / schema', where)
      + this.kv('Technical name', `<span class="mono">${esc(n.full)}</span>`) + this.kv('Owner', esc(n.owner || '') || '<span class="lp-warn">Unassigned</span>')
      + (m.group === 'Dataset' ? this.kv('Data steward', esc(n.steward || '') || '<span class="lp-warn">Unassigned</span>') : '')
      + this.kv('Domain', esc(n.domain)) + this.kv('Last updated', esc(n.updated)) + this.kv('Refresh', esc(n.refresh || '')) + this.kv('Quality score', quality);

    let transform = '';
    if (n.job) {
      const dur = n.job.duration ? (n.job.duration >= 60 ? Math.round(n.job.duration / 60) + ' min' : n.job.duration + ' s') : '';
      transform = `<div class="lp-sec">Transformation details</div>` + this.kv('Engine', esc(n.job.engine)) + this.kv('Schedule', esc(n.job.schedule))
        + this.kv('Last run', badge(n.job.status, n.job.status === 'Succeeded' ? 'good' : (n.job.status === 'Failed' ? 'critical' : 'neutral')) + (dur ? ` <span class="lp-dim">${dur}</span>` : ''))
        + `<pre class="lp-sql">${esc(n.job.sql || '')}</pre>`;
    } else {
      const makers = this.inn.get(n.id).map((e) => e.s).filter((id) => this.isPipe(id));
      if (makers.length) transform = `<div class="lp-sec">Produced by</div><div class="lp-list">${makers.map((id) => this.miniRow(id, (this.nodes.get(id).job || {}).schedule)).join('')}</div>`;
    }
    const up = this.inn.get(n.id).map((e) => e.s), down = this.out.get(n.id).map((e) => e.t);
    const actions = `<div class="lp-actions">
        ${n.id !== this.focus || this.opts.mode === 'impact' ? `<button class="lp-btn is-primary" data-go="lineage:${esc(n.id)}">${ic('crosshair', 14)}Load this asset</button>` : ''}
        <button class="lp-btn" data-go="detail:${esc(n.id)}">Open full details ${ic('arrow-right', 14)}</button>
        ${this.opts.mode !== 'impact' ? `<button class="lp-btn" data-go="impact:${esc(n.id)}">${ic('target', 14)}Impact analysis</button>` : ''}
      </div>`;
    return `<div class="lp-head">${typeTile(n.type, 40)}<div class="lp-ht"><b>${esc(n.name)}</b><small>${esc(n.type)}</small></div><button class="lp-x" title="Close">${ic('x', 15)}</button></div>
      <div class="lp-scroll"><div class="lp-badges">${badges}</div>${alerts}<p class="lp-desc">${esc(n.desc)}</p>${details}${transform}
      ${this.listSection('Upstream dependencies', up)}${this.listSection('Downstream dependencies', down)}</div>${actions}`;
  }

  columnPanel(colId) {
    const { node, col } = this.colIndex.get(colId);
    const ins = this.colIn.get(colId) || [], outs = this.colOut.get(colId) || [];
    const qual = (id) => { const c = this.colIndex.get(id); return c ? (c.node.tech + '.' + c.col.n) : id; };
    const colLink = (id) => `<a class="lp-col" data-colsel="${esc(id)}">${esc(qual(id))}</a>`;
    let derivation = '';
    if (ins.length) {
      const first = ins[0], job = this.nodes.get(first.job);
      derivation = `<div class="lp-sec">How it is derived</div>
        <div class="lp-step"><label>Source column${ins.length > 1 ? 's' : ''}</label><div class="lp-cols">${ins.map((ce) => colLink(ce.s)).join('')}</div></div>
        <div class="lp-step"><label>Transformation logic</label><div>${badge(first.kind, 'info')} <span class="lp-dim">in</span> ${job ? `<a class="lp-joblink" data-go="lineage:${esc(job.id)}">${esc(job.name)}</a>` : esc(first.job)}</div></div>
        <div class="lp-step"><label>SQL expression</label><pre class="lp-sql">${esc(first.sql)}</pre></div>
        ${first.join ? `<div class="lp-step"><label>Join conditions</label><pre class="lp-sql">${esc(first.join)}</pre></div>` : ''}
        ${first.filter ? `<div class="lp-step"><label>Filters</label><pre class="lp-sql">${esc(first.filter)}</pre></div>` : ''}
        <div class="lp-step"><label>Destination column</label><div class="lp-cols"><span class="lp-col is-self">${esc(qual(colId))}</span></div></div>`;
    } else {
      derivation = `<div class="lp-sec">How it is derived</div><div class="lp-none">Captured at source — this is where the value originates.</div>`;
    }
    const feeds = outs.length ? `<div class="lp-sec">Feeds <em>${outs.length}</em></div>` + outs.slice(0, 10).map((ce) =>
      `<div class="lp-feed">${colLink(ce.t)}<div><span class="lp-kind">${esc(ce.kind)}</span><code>${esc(ce.sql.split('\n')[0])}</code></div></div>`).join('') + (outs.length > 10 ? `<div class="lp-none">+ ${outs.length - 10} more</div>` : '') : '';

    // downstream consumers: reports and applications reachable from any table holding a derived column
    const tables = new Set([node.id]);
    const stack = [colId], seenCols = new Set([colId]);
    while (stack.length) { for (const ce of this.colOut.get(stack.pop()) || []) if (!seenCols.has(ce.t)) { seenCols.add(ce.t); tables.add(ce.t.split('.')[0]); stack.push(ce.t); } }
    const consumers = new Set();
    for (const tid of tables) for (const e of this.out.get(tid) || []) { if (this.nodes.get(e.t).group === 'Consumer') consumers.add(e.t); }
    // transformations that depend on the column without projecting it
    const usage = new Map();
    for (const r of this.colRefs.get(colId) || []) { if (!usage.has(r.job)) usage.set(r.job, []); usage.get(r.job).push(r.usage === 'join' ? 'joins on it' : 'filters on it'); }
    const refs = usage.size ? `<div class="lp-sec">Used in joins and filters <em>${usage.size}</em></div><div class="lp-list">${[...usage.entries()].map(([job, how]) => this.miniRow(job, [...new Set(how)].join(' and '))).join('')}</div>` : '';
    return `<div class="lp-head">${iconTile('columns', '#2563EB', '#E8F0FE', 40)}<div class="lp-ht"><b class="mono">${esc(col.n)}</b><small>${esc(node.name)} · ${esc(col.t)}</small></div><button class="lp-x" title="Close">${ic('x', 15)}</button></div>
      <div class="lp-scroll"><div class="lp-badges">${col.pk ? badge('Primary key', 'info', 'key') : ''}${col.pii ? badge('Personal data', 'serious', 'lock') : ''}${badge(seenCols.size - 1 + ' derived columns', 'neutral')}</div>
      ${derivation}${feeds}${refs}${this.listSection('Downstream consumers', [...consumers])}</div>
      <div class="lp-actions"><button class="lp-btn is-primary" data-go="dcol:${esc(colId)}">Open column details ${ic('arrow-right', 14)}</button>
      <button class="lp-btn" data-go="impactcol:${esc(colId)}:Rename column">${ic('target', 14)}What if it is renamed?</button></div>`;
  }

  edgePanel(e) {
    const tone = e.status === 'broken' ? 'critical' : 'warning';
    return `<div class="lp-head">${iconTile(e.status === 'broken' ? 'unlink' : 'clock', e.status === 'broken' ? '#DC3C3D' : '#D98A00', e.status === 'broken' ? '#FDECEC' : '#FFF5DD', 40)}
      <div class="lp-ht"><b>${e.status === 'broken' ? 'Broken dependency' : 'Stale dependency'}</b><small>Between two assets</small></div><button class="lp-x" title="Close">${ic('x', 15)}</button></div>
      <div class="lp-scroll"><div class="lp-alert t-${tone}">${ic('alert', 15)}<div><b>${esc(e.note || 'This dependency is not healthy.')}</b></div></div>
      <div class="lp-sec">From</div><div class="lp-list">${this.miniRow(e.s)}</div><div class="lp-sec">To</div><div class="lp-list">${this.miniRow(e.t)}</div></div>`;
  }

  // ================================================================ events
  bind() {
    this.el.querySelector('.lg-tools').addEventListener('click', (ev) => {
      const b = ev.target.closest('button[data-v]');
      if (!b) return;
      const key = b.parentElement.dataset.ctl;
      const val = key === 'depth' ? +b.dataset.v : b.dataset.v;
      if (this.st[key] === val) return;
      this.st[key] = val;
      this.collapsed.clear(); this.expanded.clear();
      if (key === 'level') { this.sel = null; this.selCol = null; this.selEdge = null; this.backLevel = null; this.nodesEl.innerHTML = ''; this.renderPanel(); this.releaseColumn(); }
      this.syncControls();
      this.relayout(true, key === 'level');
    });
    this.findInput.addEventListener('input', () => { this.search = this.findInput.value.trim().toLowerCase(); this.hitIdx = -1; this.paint(); });
    this.el.querySelector('.lg-find').addEventListener('click', () => this.findInput.focus());      // it can be collapsed to its icon
    this.findInput.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        const hits = this.hits();
        if (!hits.length) return;
        this.hitIdx = (this.hitIdx + 1) % hits.length;
        this.centerOn(hits[this.hitIdx]);
        this.paint();
      } else if (ev.key === 'Escape') {
        if (this.findInput.value) ev.stopPropagation();      // clearing a search is all this Esc does
        this.findInput.value = ''; this.search = ''; this.paint(); this.findInput.blur();
      }
    });
    this.el.querySelector('.lg-bar').addEventListener('click', (ev) => {
      const b = ev.target.closest('button[data-act]');
      if (!b) return;
      if (b.dataset.act === 'fit') this.fit(true, true);
      else if (b.dataset.act === 'zin') this.zoom(1.25);
      else if (b.dataset.act === 'zout') this.zoom(0.8);
      else if (b.dataset.act === 'locate') this.centerOn(this.focus || this.sel || [...this.L.items.keys()][0], 1);
    });
    this.el.querySelector('.lg-win').addEventListener('click', (ev) => {
      const b = ev.target.closest('button[data-size]');
      if (b) this.setSize(b.dataset.size === this.size ? 'normal' : b.dataset.size);
    });
    this.shade.addEventListener('click', () => this.setSize('normal'));
    // the page behind an expanded graph must not scroll; the detail panel still scrolls itself
    const hold = (ev) => { if (this.size !== 'normal' && !ev.target.closest('.lp-scroll')) ev.preventDefault(); };
    this.el.addEventListener('wheel', hold, { passive: false });
    this.shade.addEventListener('wheel', hold, { passive: false });
    window.addEventListener('resize', () => { if (this.size === 'large') this.place(); });

    // pan
    let drag = null;
    this.canvas.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0 || ev.target.closest('.lg-node, .lg-bar, .lg-mini, .lg-legend, .lg-ebadge')) return;
      drag = { x: ev.clientX, y: ev.clientY, tx: this.t.x, ty: this.t.y, moved: false };
      this.canvas.setPointerCapture(ev.pointerId);
    });
    this.canvas.addEventListener('pointermove', (ev) => {
      if (!drag) return;
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      drag.moved = true;
      this.canvas.classList.add('is-drag');
      this.t.x = drag.tx + dx; this.t.y = drag.ty + dy;
      this.applyTransform(false);
    });
    const end = (ev) => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      this.canvas.classList.remove('is-drag');
      if (!moved && !ev.target.closest('.lg-node, .lg-bar, .lg-mini, .lg-legend, .lg-ebadge')) this.deselect();
    };
    this.canvas.addEventListener('pointerup', end);
    this.canvas.addEventListener('pointercancel', end);
    this.canvas.addEventListener('wheel', (ev) => {
      if (!(ev.ctrlKey || ev.metaKey)) return;
      ev.preventDefault();
      const r = this.canvas.getBoundingClientRect();
      this.zoom(ev.deltaY < 0 ? 1.12 : 0.89, ev.clientX - r.left, ev.clientY - r.top);
    }, { passive: false });

    // nodes
    this.nodesEl.addEventListener('click', (ev) => {
      const tg = ev.target.closest('[data-tg]');
      if (tg) {
        const id = tg.dataset.tg, it = this.L.items.get(id), side = this.L.g.side.get(id);
        const far = side < 0 ? it.up.length : it.dn.length;
        if (far) { this.collapsed.add(id); this.expanded.delete(id); } else { this.collapsed.delete(id); this.expanded.add(id); }
        this.relayout(true);
        return;
      }
      const eb = ev.target.closest('[data-edge]');
      if (eb) { this.selEdge = this.L.edges[+eb.dataset.edge]; this.sel = null; this.selCol = null; this.renderPanel(); this.paint(); return; }
      const more = ev.target.closest('[data-more]');
      if (more) { const id = more.dataset.more; if (this.wideCols.has(id)) this.wideCols.delete(id); else this.wideCols.add(id); this.relayout(false); return; }
      const row = ev.target.closest('.lg-crow');
      if (row) {
        // when the host page shows column details itself, let it own the selection
        if (this.opts.columnTarget) this.nav(this.opts.columnTarget + row.dataset.col); else this.selectColumn(row.dataset.col);
        return;
      }
      const node = ev.target.closest('.lg-node');
      if (node) this.selectNode(node.dataset.id === this.sel ? null : node.dataset.id);
    });
    this.nodesEl.addEventListener('dblclick', (ev) => {
      const node = ev.target.closest('.lg-node');
      if (node && node.dataset.id !== this.focus && !ev.target.closest('[data-tg], .lg-crow')) this.nav('lineage:' + node.dataset.id);
    });
    this.nodesEl.addEventListener('mouseover', (ev) => {
      const node = ev.target.closest('.lg-node');
      const id = node ? node.dataset.id : null;
      if (id !== this.hover) { this.hover = id; if (!this.sel && !this.selCol) this.paint(); }
    });
    this.nodesEl.addEventListener('mouseleave', () => { if (this.hover) { this.hover = null; if (!this.sel && !this.selCol) this.paint(); } });

    // panel
    this.panel.addEventListener('click', (ev) => {
      if (ev.target.closest('.lp-x')) { this.deselect(); return; }
      const go = ev.target.closest('[data-go]');
      if (go) { this.nav(go.dataset.go); return; }
      const colsel = ev.target.closest('[data-colsel]');
      if (colsel) {
        const asset = colsel.dataset.colsel.split('.')[0];
        if (this.L.items.has(asset)) this.selectColumn(colsel.dataset.colsel); else this.nav('column:' + colsel.dataset.colsel);
        return;
      }
      const sel = ev.target.closest('[data-sel]');
      if (sel) {
        const id = sel.dataset.sel;
        if (this.L.items.has(id)) { this.selectNode(id); this.centerOn(id); } else this.nav('lineage:' + id);
      }
    });

    // minimap
    this.el.querySelector('.lg-mini').addEventListener('pointerdown', (ev) => {
      if (!this.miniMap) return;
      const r = ev.currentTarget.getBoundingClientRect(), s = this.space();
      const gx = (ev.clientX - r.left - this.miniMap.ox) / this.miniMap.k, gy = (ev.clientY - r.top - this.miniMap.oy) / this.miniMap.k;
      this.t.x = s.w / 2 - gx * this.t.k; this.t.y = s.h / 2 - gy * this.t.k;
      this.applyTransform(true);
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Escape' || !this.el.isConnected) return;
      if (!this.panel.hidden) this.deselect();
      else if (this.size !== 'normal') this.setSize('normal');
    });
    if (window.ResizeObserver) {
      let width = 0, height = 0;
      new ResizeObserver((entries) => {
        const w = Math.round(entries[0].contentRect.width), h = Math.round(entries[0].contentRect.height);
        if (w && h && (Math.abs(w - width) > 8 || Math.abs(h - height) > 8)) { width = w; height = h; this.fit(false); }
      }).observe(this.canvas);
      new ResizeObserver(() => this.fitHead()).observe(this.el);
    }
  }
}

export default function (component) {
  const { data, parentElement } = component;
  if (!data || !data.nodes) return;
  if (!parentElement.__dihLineage) parentElement.__dihLineage = new LineageView(parentElement);
  parentElement.__dihLineage.update(data);
}
