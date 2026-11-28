// Global header: the search tool (searchtool.js), notifications, help and the profile menu.
class TopBar {
  constructor(root) {
    this.root = root;
    const el = document.createElement('div');
    el.className = 'tb';
    el.innerHTML = `
      <div class="tb-search"></div>
      <div class="tb-right">
        <button class="tb-btn" data-menu="notif" title="Notifications" aria-label="Notifications">${ic('bell', 18)}<span class="tb-count" hidden></span></button>
        <button class="tb-btn" data-menu="help" title="Help" aria-label="Help">${ic('help', 18)}</button>
        <button class="tb-user" data-menu="user" aria-label="Profile menu">
          <span class="avatar"></span>
          <span class="tb-uname"><b></b><small></small></span>${ic('chevron-down', 14, 'tb-chev')}
        </button>
        <div class="tb-menu" data-for="notif" hidden></div>
        <div class="tb-menu" data-for="help" hidden></div>
        <div class="tb-menu" data-for="user" hidden></div>
      </div>`;
    root.appendChild(el);
    this.el = el;
    this.openMenu = null;
    // While the search tool is open the sticky header drops its blur, so that the dimmed
    // backdrop can cover the whole page (a filtered ancestor would confine it to the header).
    const bar = hostOf(root).closest ? hostOf(root).closest('.st-key-dih_topbar') : null;
    this.search = new SearchTool(el.querySelector('.tb-search'), el, (open) => {
      if (bar) bar.classList.toggle('is-searching', open);
      if (open && this.openMenu) this.toggle(null);
    });
    el.querySelectorAll('[data-menu]').forEach((btn) => btn.addEventListener('click', (e) => {
      e.stopPropagation();
      this.toggle(btn.dataset.menu);
    }));
    el.addEventListener('click', (e) => {
      const find = e.target.closest('[data-find]');
      if (find) {                   // open the search tool with a filter already applied
        e.stopPropagation();
        this.toggle(null);
        this.search.openWith({ filters: JSON.parse(find.dataset.find) });
        return;
      }
      const act = e.target.closest('[data-act]');
      if (!act) return;
      e.stopPropagation();          // the bridge must not also fire for these
      this.toggle(null);
      goto(act.dataset.act);
    });
    document.addEventListener('pointerdown', (e) => {
      if (this.openMenu && !e.composedPath().includes(this.el.querySelector('.tb-right'))) this.toggle(null);
    }, true);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') this.toggle(null); });
  }

  toggle(name) {
    this.openMenu = this.openMenu === name ? null : name;
    this.el.querySelectorAll('.tb-menu').forEach((m) => { m.hidden = m.dataset.for !== this.openMenu; });
    this.el.querySelectorAll('[data-menu]').forEach((b) => b.classList.toggle('is-open', b.dataset.menu === this.openMenu));
  }

  update(data) {
    this.search.update(data);
    const count = this.el.querySelector('.tb-count');
    count.hidden = !data.unread;
    count.textContent = data.unread > 9 ? '9+' : String(data.unread || '');
    const user = data.user || {};
    this.el.querySelector('.tb-user .avatar').textContent = initials(user.name);
    this.el.querySelector('.tb-uname b').textContent = user.name || '';
    this.el.querySelector('.tb-uname small').textContent = user.department || '';

    const sevIcon = { critical: 'alert', warning: 'alert', info: 'info' };
    const notes = (data.notifications || []).map((n) => `
      <a class="tb-note ${n.is_read ? '' : 'is-unread'}" data-act="notif:${n.notification_id}">
        <span class="tb-nic t-${esc(n.severity)}">${ic(sevIcon[n.severity] || 'info', 15)}</span>
        <span class="tb-nbody"><b>${esc(n.title)}</b><span>${esc(n.body)}</span><small>${esc(n.when)}</small></span>
        ${n.is_read ? '' : '<i class="tb-unread"></i>'}
      </a>`).join('');
    this.el.querySelector('[data-for="notif"]').innerHTML = `
      <div class="tb-mhead"><b>Notifications</b>${data.unread ? `<a data-act="notif:all">Mark all as read</a>` : '<span>All caught up</span>'}</div>
      <div class="tb-notes">${notes || '<div class="tb-none">Nothing new.</div>'}</div>
      <a class="tb-mfoot" data-find='{"dqStatus":["Failing"]}'>Browse datasets failing quality checks ${ic('arrow-right', 13)}</a>`;

    this.el.querySelector('[data-for="help"]').innerHTML = `
      <div class="tb-mhead"><b>Help</b></div>
      <div class="tb-keys">
        <div><span>Search and browse the catalogue</span><span><kbd>Ctrl</kbd><kbd>K</kbd></span></div>
        <div><span>Move through results, load one</span><span><kbd>↑</kbd><kbd>↓</kbd><kbd>↵</kbd></span></div>
        <div><span>Zoom the lineage graph</span><span><kbd>Ctrl</kbd> + scroll</span></div>
        <div><span>Pan the lineage graph</span><span>drag</span></div>
        <div><span>Close a panel or menu</span><span><kbd>Esc</kbd></span></div>
      </div>
      <a class="tb-item" data-act="view:assistant">${ic('sparkles', 16)}<span><b>Ask the Data Assistant</b><small>Plain-language questions about the estate</small></span></a>
      <a class="tb-item" data-act="gov:glossary">${ic('book', 16)}<span><b>Business glossary</b><small>Agreed definitions of business terms</small></span></a>
      <a class="tb-item" data-act="view:settings">${ic('info', 16)}<span><b>About this workspace</b><small>Data model, sample data and version</small></span></a>`;

    this.el.querySelector('[data-for="user"]').innerHTML = `
      <div class="tb-profile"><span class="avatar lg">${esc(initials(user.name))}</span>
        <span><b>${esc(user.name)}</b><small>${esc(user.title)}</small><small>${esc(user.email)}</small></span></div>
      <a class="tb-item" data-act="view:favorites">${ic('star', 16)}<span><b>Favorites</b></span><em>${data.favorites || 0}</em></a>
      <a class="tb-item" data-act="view:recent">${ic('clock', 16)}<span><b>Recently viewed</b></span></a>
      <a class="tb-item" data-act="view:settings">${ic('settings', 16)}<span><b>Settings</b></span></a>
      <div class="tb-sep"></div>
      <div class="tb-note-plain">Signed in through the demo profile. Connect your identity provider to enable single sign-on.</div>`;
  }
}

export default function (component) {
  const { data, parentElement } = component;
  if (!parentElement.__dihTopBar) parentElement.__dihTopBar = new TopBar(parentElement);
  parentElement.__dihTopBar.update(data || {});
}
