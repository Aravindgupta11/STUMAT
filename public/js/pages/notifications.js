window.Pages = window.Pages || {};

Pages.notifications = async function (main) {
  if (!APP.requireLogin()) return;
  let filter = 'all';

  async function render() {
    main.innerHTML = UI.workspaceShell('notifications', '<div class="skeleton" style="height:240px;"></div>');
    try {
      const data = await API.getNotifications(filter);
      if (APP.user) {
        APP.user.unread_notifications = data.unread_count;
        APP.renderChrome();
      }
      const iconFor = (t) => {
        if (t === 'approved') return 'checkCircle';
        if (t === 'rejected' || t === 'report') return 'alert';
        if (t === 'download') return 'download';
        if (t === 'announcement') return 'megaphone';
        if (t === 'comment') return 'message';
        return 'bell';
      };

      const content = `
        <div class="page-header">
          <div>
            <h1>Notification Centre</h1>
            <p>Stay updated on approvals, downloads, new materials, and administrator announcements.</p>
          </div>
          ${data.unread_count > 0 ? `<button class="btn btn-outline" id="notif-read-all">${icon('check', 16)} Mark All Read</button>` : ''}
        </div>

        <div class="tabs">
          <button class="tab-btn ${filter === 'all' ? 'active' : ''}" data-nf="all">All Notifications</button>
          <button class="tab-btn ${filter === 'unread' ? 'active' : ''}" data-nf="unread">Unread (${data.unread_count})</button>
        </div>

        ${data.items.length ? `
          <div class="stack">
            ${data.items.map((n) => `
              <div class="notif-item ${n.is_read ? '' : 'unread'}" style="justify-content:space-between;align-items:flex-start;">
                <div class="flex gap-3" style="min-width:0;flex:1;">
                  <div class="notif-icon">${icon(iconFor(n.type), 18)}</div>
                  <div style="min-width:0;">
                    <strong class="text-sm">${UI.esc(n.title)}</strong>
                    <p class="text-sm text-muted" style="margin-top:3px;">${UI.esc(n.message)}</p>
                    <div class="flex items-center gap-3 mt-2 text-xs text-muted">
                      <span>${UI.esc(UI.formatDate(n.created_at))}</span>
                      ${n.link ? `<a href="${UI.esc(n.link)}" style="color:var(--accent);font-weight:600;">Open &rarr;</a>` : ''}
                    </div>
                  </div>
                </div>
                <div class="flex gap-2">
                  ${!n.is_read ? `<button class="btn btn-sm btn-outline" data-read="${UI.esc(n.id)}" title="Mark as read">${icon('check', 14)}</button>` : ''}
                </div>
              </div>
            `).join('')}
          </div>
        ` : UI.emptyState({ iconName: 'bell', title: 'All caught up!', message: filter === 'unread' ? 'You have no unread notifications.' : 'Notifications will appear here when something happens.' })}
      `;
      main.innerHTML = UI.workspaceShell('notifications', content);

      main.querySelectorAll('[data-nf]').forEach((b) => b.addEventListener('click', () => { filter = b.dataset.nf; render(); }));
      const readAll = main.querySelector('#notif-read-all');
      if (readAll) readAll.addEventListener('click', async () => { await API.markAllNotificationsRead(); UI.toast('All marked as read.', 'success'); render(); });
      main.querySelectorAll('[data-read]').forEach((b) => b.addEventListener('click', async () => { await API.markNotificationRead(b.dataset.read); render(); }));
      main.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => { await API.deleteNotification(b.dataset.del); UI.toast('Removed.', 'info'); render(); }));
    } catch (err) {
      main.innerHTML = UI.workspaceShell('notifications', UI.emptyState({ iconName: 'alert', title: 'Could not load notifications', message: err.message }));
    }
  }

  await render();
};
