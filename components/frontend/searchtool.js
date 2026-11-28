// The search tool in the header.
//
// At rest it is a search bar. On focus, on typing or with Ctrl+K it expands into the
// catalogue: filters with live counts on the left, sortable results in the middle and a
// preview of the highlighted result on the right. It collapses again when a result is
// loaded, on Esc, or when the pointer is used anywhere else.
//
// Everything is filtered in the browser from the index Python sends, so typing and
// filtering never wait on the server.
const FACETS = [
  { key: 'type', label: 'Asset type' },
  { key: 'domain', label: 'Business domain' },
  { key: 'cls', label: 'Classification', order: ['Public', 'Internal', 'Confidential', 'Highly Confidential', 'Restricted'] },
  { key: 'cert', label: 'Certification', order: ['Certified', 'Pending Certification', 'Not Certified', 'Certification Expired'], skip: 'N/A' },
  { key: 'dqStatus', label: 'Data quality', order: ['Passing', 'Warning', 'Failing', 'Not monitored'] },
  { key: 'owner', label: 'Owner' },
  { key: 'systems', label: 'Source system', multi: true },
  { key: 'db', label: 'Database' },
  { key: 'schema', label: 'Schema' },
];
const SCOPES = [
  { key: 'assets', label: 'Data assets', icon: 'database' },
  { key: 'columns', label: 'Columns', icon: 'columns', type: 'Column' },
  { key: 'glossary', label: 'Glossary', icon: 'book', type: 'Term' },
  { key: 'people', label: 'People', icon: 'user', type: 'Person' },
  { key: 'audits', label: 'Engagements', icon: 'clipboard', type: 'Engagement' },
];
const SORTS = [['auto', 'Best match'], ['pop', 'Popularity'], ['name', 'Name'], ['quality', 'Quality'], ['updated', 'Updated']];
const FACET_LIMIT = 5;

class SearchTool {
  constructor(mount, host, onToggle) {
    this.mount = mount;
    this.host = host;                       // the .tb element; gets .is-searching while open
    this.onToggle = onToggle || (() => {});
    this.assets = []; this.others = []; this.recent = []; this.byId = new Map();
    this.open = false; this.scope = 'assets'; this.sort = 'auto'; this.active = 0;
    this.filters = new Map(); this.wide = new Set(); this.rows = []; this.openNonce = null;
    mount.innerHTML = `
      <div class="st">
        <div class="st-field">
          <span class="st-lead">${ic('search', 18)}</span>
          <input class="st-input" type="text" autocomplete="off" spellcheck="false" aria-label="Search the catalogue"
                 placeholder="Search datasets, tables, columns, reports, business terms and owners…"/>
          <button class="st-clear" type="button" title="Clear" hidden>${ic('x', 14)}</button>
          <span class="st-kbd st-kbd-open"><kbd>Ctrl</kbd><kbd>K</kbd></span>
          <span class="st-kbd st-kbd-close"><kbd>Esc</kbd></span>
        </div>
        <div class="st-panel" hidden></div>
      </div>
      <div class="st-backdrop" hidden></div>`;
    this.input = mount.querySelector('.st-input');
    this.panel = mount.querySelector('.st-panel');
    this.backdrop = mount.querySelector('.st-backdrop');
    this.clearBtn = mount.querySelector('.st-clear');

    this.input.addEventListener('focus', () => this.show());
    this.input.addEventListener('input', () => { this.active = 0; this.show(); });
    this.input.addEventListener('keydown', (e) => this.onKey(e));
    this.input.addEventListener('blur', () => setTimeout(() => {       // focus left the tool altogether (e.g. Tab)
      const root = this.mount.getRootNode();
      if (this.open && document.activeElement !== root.host && root.activeElement !== this.input) this.hide();
    }, 120));
    this.clearBtn.addEventListener('mousedown', (e) => e.preventDefault());
    this.clearBtn.addEventListener('click', () => { this.input.value = ''; this.active = 0; this.input.focus(); this.show(); });
    this.backdrop.addEventListener('pointerdown', () => this.hide());
    this.panel.addEventListener('mousedown', (e) => e.preventDefault());        // clicks inside keep the caret in the box
    this.panel.addEventListener('click', (e) => this.onClick(e));
    this.panel.addEventListener('mousemove', (e) => {
      const row = e.target.closest('[data-i]');
      if (row && +row.dataset.i !== this.active) { this.active = +row.dataset.i; this.paintActive(false); }
    });
    document.addEventListener('pointerdown', (e) => {
      if (this.open && !e.composedPath().includes(this.mount)) this.hide();
    }, true);
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); this.focus(); }
    });
    window.__dihOpenSearch = (opts) => this.openWith(opts || {});
  }

  // ---------------------------------------------------------------- data
  update(data) {
    this.assets = data.assets || [];
    this.others = data.others || [];
    this.recent = data.recent || [];
    this.byId = new Map(this.assets.map((a) => [a.id, a]));
    // Python asks for the tool to be opened (an owner link, a "browse the catalogue" button)
    // by sending a request with a fresh number; each request is honoured once.
    if (data.open && data.open.n !== this.openNonce) {
      this.openNonce = data.open.n;
      this.openWith(data.open);
    } else if (this.open) this.render();
  }

  // opts: q (text), scope, filters {facet key: [values]}
  openWith(opts) {
    this.filters.clear();
    this.scope = opts.scope || 'assets';
    for (const [key, values] of Object.entries(opts.filters || {})) this.filters.set(key, new Set(values));
    this.input.value = opts.q || '';
    this.active = 0;
    this.input.focus();
    if (opts.q) this.input.setSelectionRange(this.input.value.length, this.input.value.length);
    this.show();
  }

  focus() { this.input.focus(); this.input.select(); this.show(); }

  // ---------------------------------------------------------------- matching
  tokens() {
    const raw = this.input.value.trim().toLowerCase();
    return raw.length >= 2 ? raw.split(/\s+/).filter(Boolean) : [];      // suggestions start at two characters
  }

  // 0 = every token is in the name, 1 = matched elsewhere, -1 = no match. Names match anywhere;
  // other text matches on word starts only, so "ledg" does not find "pledged".
  matchAsset(a, tokens, starts) {
    if (!tokens.length) return 0;
    let inName = true;
    for (let i = 0; i < tokens.length; i++) {
      if (a._name.includes(tokens[i])) continue;
      inName = false;
      if (!starts[i].test(a._rest)) return -1;
    }
    return inName ? 0 : 1;
  }

  passes(a, exceptKey) {
    for (const [key, values] of this.filters) {
      if (key === exceptKey || !values.size) continue;
      const v = a[key];
      if (Array.isArray(v) ? !v.some((x) => values.has(x)) : !values.has(v)) return false;
    }
    return true;
  }

  compute() {
    const tokens = this.tokens();
    const starts = tokens.map((t) => new RegExp('(^|[^a-z0-9])' + t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
    for (const a of this.assets) {
      if (a._name === undefined) {
        a._name = (a.title + ' ' + a.tech).toLowerCase();
        a._rest = [a.type, a.domain, a.owner, a.steward, a.cls, a.cert, a.tags, a.cols, a.desc, a.db, a.schema, (a.systems || []).join(' ')].join(' ').toLowerCase();
      }
      a._tier = this.matchAsset(a, tokens, starts);
    }
    const textHits = this.assets.filter((a) => a._tier >= 0);
    const hits = textHits.filter((a) => this.passes(a));
    const sorters = {
      auto: (x, y) => x._tier - y._tier || y.pop - x.pop,
      pop: (x, y) => y.pop - x.pop,
      name: (x, y) => x.title.localeCompare(y.title, undefined, { sensitivity: 'base' }),
      quality: (x, y) => (y.dq === null ? -1 : y.dq) - (x.dq === null ? -1 : x.dq),
      updated: (x, y) => y.updatedTs - x.updatedTs,
    };
    hits.sort(sorters[this.sort] || sorters.auto);

    const facets = FACETS.map((f) => {
      const counts = new Map();
      for (const a of textHits) {
        if (!this.passes(a, f.key)) continue;
        const vals = f.multi ? (a[f.key] || []) : [a[f.key]];
        for (const v of vals) if (v && v !== f.skip) counts.set(v, (counts.get(v) || 0) + 1);
      }
      const selected = this.filters.get(f.key) || new Set();
      for (const v of selected) if (!counts.has(v)) counts.set(v, 0);
      let values = [...counts.entries()];
      if (f.order) values.sort((p, q) => f.order.indexOf(p[0]) - f.order.indexOf(q[0]));
      else values.sort((p, q) => (selected.has(q[0]) - selected.has(p[0])) || q[1] - p[1] || String(p[0]).localeCompare(String(q[0])));
      return { ...f, values, selected };
    });

    const textOther = (item) => {
      if (!tokens.length) return true;
      if (item._name === undefined) { item._name = (item.t + ' ' + item.s).toLowerCase(); item._rest = ((item.x || '') + ' ' + (item.m || '')).toLowerCase(); }
      return tokens.every((t, i) => item._name.includes(t) || starts[i].test(item._rest));
    };
    const lead = (item) => (tokens.length && item.t.toLowerCase().startsWith(tokens[0]) ? 0 : 1);
    const byScope = {};
    for (const s of SCOPES.slice(1)) {
      let list = this.others.filter((o) => o.y === s.type && textOther(o));
      if (s.key === 'columns') {
        list = tokens.length ? list.filter((o) => { const a = this.byId.get(o.a); return a && this.passes(a); }) : [];
      }
      list.sort((p, q) => lead(p) - lead(q) || (q.p || 0) - (p.p || 0) || p.t.localeCompare(q.t));
      byScope[s.key] = list;
    }
    byScope.assets = hits;
    return { tokens, facets, byScope };
  }

  // ---------------------------------------------------------------- rendering
  rowAsset(a, tokens, i) {
    const dq = a.dq === null || a.dq === undefined ? '<span class="st-na">Not monitored</span>'
      : `<span class="st-dq t-${DQ_TONE[a.dqStatus] === 'good' ? scoreTone(a.dq) : DQ_TONE[a.dqStatus]}"><i></i>${a.dq.toFixed(1)}%</span>`;
    return `<div class="st-row" data-i="${i}" role="option">${typeTile(a.type, 34)}
      <div class="st-main"><div class="st-title"><span>${hl(a.title, tokens)}</span>${certBadge(a.cert)}</div><div class="st-sub mono">${hl(a.tech, tokens)}</div></div>
      <div class="st-c st-type"><span>${esc(typeMeta(a.type).short)}</span><small>${hl(a.domain, tokens)}</small></div>
      <div class="st-c st-owner"><span>${hl(a.owner, tokens)}</span><small>Owner</small></div>
      <div class="st-c st-cls">${badge(a.cls, CLASS_TONE[a.cls])}</div>
      <div class="st-c st-q">${dq}<small>Quality</small></div>
      <div class="st-c st-pop"><span>${esc(a.viewsLabel)} views</span><small>${a.down} downstream</small></div>
    </div>`;
  }

  rowOther(o, tokens, i) {
    const lead = o.y === 'Person' ? `<span class="avatar">${esc(initials(o.t))}</span>`
      : iconTile({ Column: 'columns', Term: 'book', Engagement: 'clipboard' }[o.y] || 'database', '#475569', '#EEF2F7', 34);
    return `<div class="st-row is-other" data-i="${i}" role="option">${lead}
      <div class="st-main"><div class="st-title"><span class="${o.y === 'Column' ? 'mono' : ''}">${hl(o.t, tokens)}</span></div><div class="st-sub ${o.y === 'Column' ? 'mono' : ''}">${hl(o.s, tokens)}</div></div>
      <div class="st-c st-wide"><span>${hl(o.x || '', tokens)}</span></div>
      <div class="st-c st-meta"><span>${esc(o.m || '')}</span></div></div>`;
  }

  kv(label, value) { return value ? `<div class="sp-kv"><span>${esc(label)}</span><span>${value}</span></div>` : ''; }

  preview(item) {
    if (!item) return `<div class="sp-empty">${ic('search', 22)}<span>Nothing to preview.</span></div>`;
    if (this.scope === 'assets') {
      const a = item;
      const q = a.dq === null || a.dq === undefined ? '<span class="st-na">Not monitored</span>' : `${a.dq.toFixed(1)}% · ${esc(a.dqStatus)}`;
      const cols = (a.colNames || []).map((c) => `<span class="sp-chip mono">${esc(c)}</span>`).join('') + (a.colCount > (a.colNames || []).length ? `<span class="sp-chip">+${a.colCount - a.colNames.length}</span>` : '');
      return `<div class="sp-head">${typeTile(a.type, 44)}<div><b>${esc(a.title)}</b><small>${esc(a.type)}${a.platform ? ' · ' + esc(a.platform) : ''}</small></div></div>
        <div class="sp-tech mono" title="Technical name">${esc(a.tech)}</div>
        <div class="sp-badges">${certBadge(a.cert)}${badge(a.cls, CLASS_TONE[a.cls], 'lock')}${a.crit ? badge(a.crit + ' criticality', a.crit === 'Critical' ? 'critical' : (a.crit === 'High' ? 'serious' : 'neutral')) : ''}</div>
        <p class="sp-desc">${esc(a.desc)}</p>
        ${this.kv('Domain', esc(a.domain))}${this.kv('Owner', esc(a.owner))}${this.kv('Steward', esc(a.steward || ''))}
        ${this.kv('Source systems', esc((a.systems || []).join(', ')))}${this.kv('Data quality', q)}${this.kv('Popularity', `${esc(a.viewsLabel)} views · ${a.down} downstream`)}${this.kv('Updated', esc(a.updated))}
        ${cols ? `<div class="sp-sec">Columns <em>${a.colCount}</em></div><div class="sp-chips">${cols}</div>` : ''}
        <div class="sp-actions"><button class="sp-btn is-primary" data-load="${esc(a.target)}">Load dataset <kbd>↵</kbd></button>
        <button class="sp-btn" data-load="detail:${esc(a.id)}">Full details ${ic('arrow-right', 13)}</button></div>`;
    }
    const o = item;
    const verb = { Column: 'Trace this column', Term: 'Open glossary term', Person: 'Show their data assets', Engagement: 'Open engagement' }[o.y] || 'Open';
    const act = o.y === 'Person' ? `data-owner="${esc(o.t)}"` : `data-load="${esc(o.g)}"`;
    return `<div class="sp-head">${o.y === 'Person' ? `<span class="avatar lg">${esc(initials(o.t))}</span>` : iconTile({ Column: 'columns', Term: 'book', Engagement: 'clipboard' }[o.y], '#2563EB', '#E8F0FE', 44)}
        <div><b class="${o.y === 'Column' ? 'mono' : ''}">${esc(o.t)}</b><small>${esc(o.s)}</small></div></div>
      <p class="sp-desc">${esc(o.x || '')}</p>${this.kv(o.y === 'Column' ? 'Dataset' : 'About', esc(o.m || ''))}
      <div class="sp-actions"><button class="sp-btn is-primary" ${act}>${verb} <kbd>↵</kbd></button></div>`;
  }

  render() {
    const r = this.compute();
    const tokens = r.tokens;
    const raw = this.input.value.trim();
    this.rows = r.byScope[this.scope] || [];
    if (this.active >= this.rows.length) this.active = Math.max(0, this.rows.length - 1);

    const facetsOn = this.scope === 'assets' || this.scope === 'columns';
    let facetsHtml = '';
    for (const f of r.facets) {
      if (!f.values.length) continue;
      const wide = this.wide.has(f.key);
      const shown = wide ? f.values : f.values.slice(0, Math.max(FACET_LIMIT, f.selected.size));
      facetsHtml += `<div class="sf-group"><div class="sf-label">${esc(f.label)}</div>` + shown.map(([v, n]) =>
        `<a class="sf-opt ${f.selected.has(v) ? 'is-on' : ''} ${n ? '' : 'is-zero'}" data-facet="${esc(f.key)}" data-value="${esc(v)}"><i>${f.selected.has(v) ? ic('check', 11) : ''}</i><span>${esc(v)}</span><em>${n}</em></a>`).join('')
        + (f.values.length > shown.length || wide ? `<a class="sf-more" data-wide="${esc(f.key)}">${wide ? 'Show fewer' : `Show all ${f.values.length}`}</a>` : '') + `</div>`;
    }
    const nFilters = [...this.filters.values()].reduce((s, v) => s + v.size, 0);
    const chips = [...this.filters.entries()].flatMap(([key, vals]) => [...vals].map((v) =>
      `<a class="st-chip" data-facet="${esc(key)}" data-value="${esc(v)}">${esc(v)}${ic('x', 11)}</a>`)).join('');

    const tabs = SCOPES.map((s) => {
      const count = s.key === 'columns' && !tokens.length ? '' : `<em>${(r.byScope[s.key] || []).length}</em>`;
      return `<a class="st-tab ${s.key === this.scope ? 'is-on' : ''}" data-scope="${s.key}">${ic(s.icon, 14)}${esc(s.label)}${count}</a>`;
    }).join('');
    const sorts = this.scope === 'assets' ? `<div class="st-sort"><span>Sort</span>${SORTS.map(([k, l]) => `<a class="${k === this.sort ? 'is-on' : ''}" data-sort="${k}">${l}</a>`).join('')}</div>` : '';

    const nColumns = this.others.filter((o) => o.y === 'Column').length;
    let heading;
    if (this.scope === 'assets') {
      heading = tokens.length || nFilters ? `${this.rows.length} matching asset${this.rows.length === 1 ? '' : 's'}` + (this.sort === 'auto' && tokens.length ? ' · name matches first, then by popularity' : '')
        : 'Most popular data assets · ranked by usage, reach and downstream connections';
    } else if (this.scope === 'columns' && !tokens.length) heading = `Type at least two characters to search ${nColumns} columns`;
    else heading = `${this.rows.length} result${this.rows.length === 1 ? '' : 's'}`;
    if (raw.length === 1) heading = 'Keep typing — matching starts at two characters';

    const recent = this.scope === 'assets' && !tokens.length && !nFilters && this.recent.length
      ? `<div class="st-recent"><span>${ic('clock', 13)}Recently viewed</span>${this.recent.map((id) => this.byId.get(id)).filter(Boolean).slice(0, 6).map((a) =>
          `<a data-load="${esc(a.target)}">${typeTile(a.type, 20)}${esc(a.title)}</a>`).join('')}</div>` : '';

    const list = this.rows.length
      ? this.rows.slice(0, 120).map((item, i) => (this.scope === 'assets' ? this.rowAsset(item, tokens, i) : this.rowOther(item, tokens, i))).join('')
      : `<div class="st-none">${ic('search', 22)}<div><b>${this.scope === 'columns' && !tokens.length ? 'Search for a column' : 'No results'}</b>
          <span>${nFilters ? 'Try removing a filter.' : 'Try a dataset, column, owner or business term.'}</span></div></div>`;

    this.panel.innerHTML = `
      <aside class="st-facets ${facetsOn ? '' : 'is-off'}">
        <div class="sf-head"><b>${ic('filter', 13)}Filters</b>${nFilters ? `<a data-clear="1">Clear ${nFilters}</a>` : ''}</div>
        <div class="sf-scroll">${facetsOn ? facetsHtml : '<div class="sf-note">Filters apply to data assets and columns.</div>'}</div>
      </aside>
      <section class="st-results">
        <div class="st-bar"><div class="st-tabs">${tabs}</div></div>
        <div class="st-info"><span>${esc(heading)}</span>${chips ? `<div class="st-chips">${chips}</div>` : ''}${sorts}</div>
        ${recent}
        <div class="st-list" role="listbox">${list}</div>
        <div class="st-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> load</span><span><kbd>Esc</kbd> close</span>
          <span class="st-foot-r">${this.assets.length} assets · ${nColumns} columns indexed</span></div>
      </section>
      <aside class="st-preview"></aside>`;
    this.paintActive(false);
    this.clearBtn.hidden = !this.input.value;
  }

  paintActive(scroll) {
    this.panel.querySelectorAll('.st-row').forEach((el) => el.classList.toggle('is-active', +el.dataset.i === this.active));
    const pane = this.panel.querySelector('.st-preview');
    if (pane) pane.innerHTML = this.preview(this.rows[this.active]);
    if (scroll) { const el = this.panel.querySelector('.st-row.is-active'); if (el) el.scrollIntoView({ block: 'nearest' }); }
  }

  show() {
    if (!this.open) {
      this.open = true;
      this.panel.hidden = false; this.backdrop.hidden = false;
      this.host.classList.add('is-searching');
      this.onToggle(true);
    }
    this.render();
  }

  hide() {
    if (!this.open) return;
    this.open = false;
    this.panel.hidden = true; this.backdrop.hidden = true;
    this.host.classList.remove('is-searching');
    this.onToggle(false);
    this.input.blur();
  }

  // ---------------------------------------------------------------- interaction
  toggleFacet(key, value) {
    if (!this.filters.has(key)) this.filters.set(key, new Set());
    const set = this.filters.get(key);
    if (set.has(value)) set.delete(value); else set.add(value);
    this.active = 0;
    this.render();
  }

  load(target) {
    this.hide();
    this.input.value = '';
    this.clearBtn.hidden = true;
    goto(target);
  }

  choose(item) {
    if (!item) return;
    if (this.scope === 'assets') this.load(item.target);
    else if (item.y === 'Person') {                 // their data assets, still in the tool
      const owns = this.assets.some((a) => a.owner === item.t);
      this.openWith(owns ? { filters: { owner: [item.t] } } : { q: item.t });
    }
    else this.load(item.g);
  }

  onClick(e) {
    const t = e.target;
    let el;
    if ((el = t.closest('[data-load]'))) return this.load(el.dataset.load);
    if ((el = t.closest('[data-owner]'))) return this.choose({ y: 'Person', t: el.dataset.owner });
    if ((el = t.closest('[data-facet]'))) return this.toggleFacet(el.dataset.facet, el.dataset.value);
    if ((el = t.closest('[data-wide]'))) { if (this.wide.has(el.dataset.wide)) this.wide.delete(el.dataset.wide); else this.wide.add(el.dataset.wide); return this.render(); }
    if (t.closest('[data-clear]')) { this.filters.clear(); this.active = 0; return this.render(); }
    if ((el = t.closest('[data-scope]'))) { this.scope = el.dataset.scope; this.active = 0; return this.render(); }
    if ((el = t.closest('[data-sort]'))) { this.sort = el.dataset.sort; this.active = 0; return this.render(); }
    if ((el = t.closest('[data-i]'))) return this.choose(this.rows[+el.dataset.i]);
  }

  onKey(e) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!this.open) this.show();
      const n = Math.min(this.rows.length, 120);
      if (!n) return;
      this.active = e.key === 'ArrowDown' ? (this.active + 1) % n : (this.active <= 0 ? n - 1 : this.active - 1);
      this.paintActive(true);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (this.open) this.choose(this.rows[this.active]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      this.hide();
    }
  }
}
