// Shared helpers for every Data Intelligence Hub component.
// __ICONS__ and __TYPES__ are replaced with JSON literals when the component is registered (components/frontend.py).
const ICONS = __ICONS__;
const TYPES = __TYPES__;

function ic(name, size, cls) {
  const body = ICONS[name] || ICONS['database'];
  const s = size || 16;
  return `<svg class="ic ${cls || ''}" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}

function esc(value) {
  return String(value === null || value === undefined ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Escape `text` and wrap case-insensitive matches of any token in <mark>.
function hl(text, tokens) {
  const str = String(text === null || text === undefined ? '' : text);
  const toks = (tokens || []).filter(Boolean).sort((a, b) => b.length - a.length);
  if (!toks.length) return esc(str);
  const re = new RegExp(toks.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), 'ig');
  let out = '', last = 0, m;
  while ((m = re.exec(str)) !== null) {
    if (m[0].length === 0) { re.lastIndex++; continue; }
    out += esc(str.slice(last, m.index)) + '<mark>' + esc(m[0]) + '</mark>';
    last = m.index + m[0].length;
  }
  return out + esc(str.slice(last));
}

// `origin` is the element the action came from. The bridge uses it to tell which section
// of the main page the reader is in, so acting inside a section does not scroll the page.
function goto(target, origin) {
  if (window.__dihGoto) window.__dihGoto(target, origin || null);
}

function typeMeta(type) {
  return TYPES[type] || { icon: 'database', fg: '#2563EB', bg: '#E8F0FE', short: type || '', group: 'Dataset', stage: 3 };
}

function typeTile(type, size) {
  const m = typeMeta(type);
  const s = size || 32;
  return `<span class="tile" style="--fg:${m.fg};--bg:${m.bg};width:${s}px;height:${s}px;border-radius:${Math.round(s * 0.28)}px">${ic(m.icon, Math.round(s * 0.5))}</span>`;
}

function iconTile(name, fg, bg, size) {
  const s = size || 32;
  return `<span class="tile" style="--fg:${fg};--bg:${bg};width:${s}px;height:${s}px;border-radius:${Math.round(s * 0.28)}px">${ic(name, Math.round(s * 0.5))}</span>`;
}

const CLASS_TONE = { 'Public': 'neutral', 'Internal': 'info', 'Confidential': 'warning', 'Highly Confidential': 'serious', 'Restricted': 'critical' };
const CERT_TONE = { 'Certified': 'good', 'Pending Certification': 'info', 'Not Certified': 'neutral', 'Certification Expired': 'critical' };
const CERT_ICON = { 'Certified': 'badge-check', 'Pending Certification': 'clock', 'Not Certified': 'minus-circle', 'Certification Expired': 'alert' };
const DQ_TONE = { 'Passing': 'good', 'Warning': 'warning', 'Failing': 'critical', 'Not monitored': 'neutral' };

function badge(text, tone, icon) {
  return `<span class="badge t-${tone || 'neutral'}">${icon ? ic(icon, 12) : ''}${esc(text)}</span>`;
}

function certBadge(status) {
  if (!status || status === 'N/A') return '';
  const label = status === 'Pending Certification' ? 'Pending' : status.replace('Certification ', '');
  return badge(label, CERT_TONE[status], CERT_ICON[status]);
}

function initials(name) {
  const parts = String(name || '').trim().split(/[\s-]+/).filter(Boolean);
  if (!parts.length) return '?';
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

function scoreTone(score) {
  if (score === null || score === undefined) return 'neutral';
  return score >= 98 ? 'good' : (score >= 95 ? 'warning' : 'critical');
}

// The element that hosts a component: a ShadowRoot's host, or the element itself.
function hostOf(parentElement) {
  return parentElement.host || parentElement;
}
