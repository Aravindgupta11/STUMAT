/**
 * Reusable UI utilities: XSS escaping, formatting, toasts, modals,
 * material card renderer, skeletons, pagination, theme toggle, sidebar shell.
 */
(function () {
  function esc(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function initials(name) {
    if (!name) return 'ST';
    const parts = String(name).trim().split(/\s+/).slice(0, 2);
    return parts.map((p) => p[0] ? p[0].toUpperCase() : '').join('') || 'ST';
  }

  function formatDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
  }

  function formatBytes(bytes) {
    const b = Number(bytes || 0);
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${(b / (1024 * 1024)).toFixed(2)} MB`;
  }

  function toast(message, type = 'info') {
    const box = document.getElementById('toast-container');
    if (!box) return;
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    const iconName = type === 'success' ? 'checkCircle' : type === 'error' ? 'xCircle' : 'info';
    el.innerHTML = `${icon(iconName, 18)}<span>${esc(message)}</span>`;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transform = 'translateY(8px)';
      el.style.transition = 'all 0.25s ease';
      setTimeout(() => el.remove(), 260);
    }, 3600);
  }

  function openModal({ title, bodyHtml, footerHtml = '', size = '', onMount = null }) {
    const root = document.getElementById('modal-root');
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.innerHTML = `
      <div class="modal ${size === 'lg' ? 'modal-lg' : ''}" role="dialog" aria-modal="true">
        <div class="modal-header">
          <h3>${esc(title)}</h3>
          <button class="icon-btn" data-close-modal aria-label="Close modal">${icon('x', 18)}</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ''}
      </div>
    `;
    const close = () => {
      overlay.remove();
      document.removeEventListener('keydown', onEsc);
    };
    const onEsc = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onEsc);
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay || e.target.closest('[data-close-modal]')) close();
    });
    root.appendChild(overlay);
    if (typeof onMount === 'function') onMount(overlay, close);
    return close;
  }

  function confirmDialog({ title = 'Are you sure?', message = '', confirmText = 'Confirm', danger = false }) {
    return new Promise((resolve) => {
      const close = openModal({
        title,
        bodyHtml: `<p class="text-muted">${esc(message)}</p>`,
        footerHtml: `
          <button class="btn btn-outline" data-close-modal>Cancel</button>
          <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" id="confirm-yes-btn">${esc(confirmText)}</button>
        `,
        onMount: (el) => {
          el.querySelector('#confirm-yes-btn').addEventListener('click', () => {
            close();
            resolve(true);
          });
          el.addEventListener('click', (e) => {
            if (e.target === el || e.target.closest('[data-close-modal]')) resolve(false);
          });
        },
      });
    });
  }

  function openPreviewModal(material) {
    const title = material.material_title || 'Document Preview';
    const bodyHtml = material.can_preview
      ? `<iframe class="preview-frame" src="${esc(material.preview_url)}" title="${esc(title)}"></iframe>`
      : `<div class="empty-state">
           <div class="empty-icon">${icon('file', 28)}</div>
           <h3>Preview unavailable for .${esc((material.file_ext || 'DOC').toLowerCase())} files</h3>
           <p class="text-muted mt-2">Browser inline preview supports PDF documents. Download the file to view it in Word, PowerPoint, or LibreOffice.</p>
         </div>`;
    openModal({
      title,
      size: 'lg',
      bodyHtml,
      footerHtml: `
        <button class="btn btn-outline" data-close-modal>Close</button>
        <a class="btn btn-primary" href="${esc(material.download_url)}">${icon('download', 16)} Download (${esc(formatBytes(material.file_size))})</a>
      `,
    });
  }

  function statusBadge(status) {
    if (status === 'approved') return `<span class="badge badge-success">${icon('checkCircle', 12)} Approved</span>`;
    if (status === 'rejected') return `<span class="badge badge-danger">${icon('xCircle', 12)} Rejected</span>`;
    return `<span class="badge badge-warning">${icon('clock', 12)} Pending</span>`;
  }

  function renderMaterialCard(m, opts = {}) {
    const showBookmark = opts.showBookmark !== false;
    const ratingStr = Number(m.avg_rating || 0) > 0 ? `${Number(m.avg_rating).toFixed(1)}` : 'New';
    return `
      <article class="material-card" data-mat-id="${esc(m.id)}">
        <div class="mat-top">
          <div class="mat-badges">
            <span class="badge badge-purple">${esc(m.material_type)}</span>
            <span class="badge badge-navy">${esc(m.unit_number)}</span>
            <span class="badge badge-neutral">${esc(m.file_ext || 'PDF')}</span>
          </div>
          ${showBookmark ? `
            <button class="icon-btn" style="width:32px;height:32px;flex-shrink:0;" title="${m.is_bookmarked ? 'Remove bookmark' : 'Bookmark material'}"
                    data-bookmark-btn="${esc(m.id)}" aria-label="Bookmark">
              ${icon(m.is_bookmarked ? 'bookmarkFilled' : 'bookmark', 15, m.is_bookmarked ? 'star-gold' : '')}
            </button>
          ` : ''}
        </div>
        <div>
          <a href="#/material/${esc(m.id)}" class="mat-title">${esc(m.material_title)}</a>
          <div class="mat-subject mt-2">${esc(m.subject_name)}${m.subject_code ? ` · <span class="text-muted">${esc(m.subject_code)}</span>` : ''}</div>
        </div>
        <div class="mat-meta">
          <div class="mat-meta-item">${icon('layers', 13)}<span>${esc(m.branch)}</span></div>
          <div class="mat-meta-item">${icon('graduation', 13)}<span>${esc(m.year_of_study)}</span></div>
          <div class="mat-meta-item">${icon('building', 13)}<span title="${esc(m.college_name)}">${esc(m.college_name)}</span></div>
          <div class="mat-meta-item">${icon('user', 13)}<span>${esc(m.student_name)}</span></div>
          <div class="mat-meta-item">${icon('clock', 13)}<span>${esc(formatDate(m.created_at))}</span></div>
          <div class="mat-meta-item">${icon('file', 13)}<span>Year ${esc(m.upload_year)}</span></div>
        </div>
        <div class="mat-footer">
          <div class="mat-stats">
            <span title="Downloads">${icon('download', 14)} ${Number(m.download_count || 0)}</span>
            <span title="Rating">${icon(Number(m.avg_rating || 0) > 0 ? 'starFilled' : 'star', 14, Number(m.avg_rating || 0) > 0 ? 'star-gold' : '')} ${ratingStr}</span>
          </div>
          <a href="#/material/${esc(m.id)}" class="btn btn-sm btn-primary">VIEW DETAILS</a>
        </div>
      </article>
    `;
  }

  function renderPagination(page, totalPages, onPageAttr = 'data-page') {
    if (totalPages <= 1) return '';
    const btns = [];
    btns.push(`<button class="btn btn-sm btn-outline" ${onPageAttr}="${page - 1}" ${page <= 1 ? 'disabled' : ''}>Prev</button>`);
    const start = Math.max(1, page - 2);
    const end = Math.min(totalPages, page + 2);
    for (let i = start; i <= end; i++) {
      btns.push(`<button class="btn btn-sm ${i === page ? 'btn-primary' : 'btn-outline'}" ${onPageAttr}="${i}">${i}</button>`);
    }
    btns.push(`<button class="btn btn-sm btn-outline" ${onPageAttr}="${page + 1}" ${page >= totalPages ? 'disabled' : ''}>Next</button>`);
    return `<div class="pagination">${btns.join('')}</div>`;
  }

  function skeletonCards(count = 6) {
    return `<div class="grid-3">${Array.from({ length: count }).map(() => '<div class="skeleton card-skeleton"></div>').join('')}</div>`;
  }

  function emptyState({ iconName = 'folder', title = 'Nothing found', message = '', actionHtml = '' }) {
    return `
      <div class="empty-state">
        <div class="empty-icon">${icon(iconName, 28)}</div>
        <h3>${esc(title)}</h3>
        ${message ? `<p class="text-muted mt-2">${esc(message)}</p>` : ''}
        ${actionHtml ? `<div class="mt-4">${actionHtml}</div>` : ''}
      </div>
    `;
  }

  function bindBookmarkButtons(container) {
    container.querySelectorAll('[data-bookmark-btn]').forEach((btn) => {
      if (btn.dataset.bound) return;
      btn.dataset.bound = '1';
      btn.addEventListener('click', async (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (!window.APP.user) {
          toast('Please sign in to bookmark study materials.', 'info');
          window.location.hash = '#/login';
          return;
        }
        const id = btn.dataset.bookmarkBtn;
        try {
          const res = await API.toggleBookmark(id);
          btn.innerHTML = icon(res.bookmarked ? 'bookmarkFilled' : 'bookmark', 15, res.bookmarked ? 'star-gold' : '');
          btn.title = res.bookmarked ? 'Remove bookmark' : 'Bookmark material';
          toast(res.message, 'success');
        } catch (err) {
          toast(err.message, 'error');
        }
      });
    });
  }

  function workspaceShell(activeRoute, contentHtml) {
    const user = window.APP.user;
    if (!user) return contentHtml;
    const unread = Number(user.unread_notifications || 0);
    const items = [
      { route: 'dashboard', label: 'Dashboard', icon: 'grid', href: '#/dashboard' },
      { route: 'explore', label: 'Explore Materials', icon: 'search', href: '#/explore' },
      { route: 'upload', label: 'Upload Materials', icon: 'upload', href: '#/upload' },
      { route: 'my-uploads', label: 'My Uploads', icon: 'folder', href: '#/my-uploads' },
      { route: 'bookmarks', label: 'Bookmarks', icon: 'bookmark', href: '#/bookmarks' },
      { route: 'notifications', label: 'Notifications', icon: 'bell', href: '#/notifications', badge: unread },
      { route: 'profile', label: 'My Profile', icon: 'user', href: '#/profile' },
    ];
    return `
      <div class="workspace-layout">
        <aside class="sidebar" aria-label="Student navigation">
          <div class="sidebar-label">Student Workspace</div>
          ${items.map((it) => `
            <a href="${it.href}" class="side-link ${activeRoute === it.route ? 'active' : ''}">
              ${icon(it.icon, 18)}
              <span>${esc(it.label)}</span>
              ${it.badge > 0 ? `<span class="pill-count">${it.badge}</span>` : ''}
            </a>
          `).join('')}
          <div class="side-divider"></div>
          <div class="sidebar-label">Community</div>
          <a href="#/community" class="side-link ${activeRoute === 'community' ? 'active' : ''}">
            ${icon('award', 18)}<span>Leaderboard & Hubs</span>
          </a>
          ${user.is_admin ? `
            <a href="#/admin" class="side-link ${activeRoute === 'admin' ? 'active' : ''}">
              ${icon('shield', 18)}<span>Admin Dashboard</span>
            </a>
          ` : ''}
          <div class="side-divider"></div>
          <button class="side-link" data-action="logout" style="color:var(--danger);">
            ${icon('logout', 18)}<span>Logout</span>
          </button>
        </aside>
        <div class="workspace-content">
          ${contentHtml}
        </div>
      </div>
    `;
  }

  function toggleTheme() {
    const html = document.documentElement;
    const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-theme', next);
    try { localStorage.setItem('odb_theme_v2', next); } catch (e) {}
    document.querySelectorAll('[data-theme-icon]').forEach((el) => {
      el.innerHTML = icon(next === 'dark' ? 'sun' : 'moon', 18);
    });
  }

  function openGlobalSearch() {
    const close = openModal({
      title: 'Quick Search Materials',
      bodyHtml: `
        <div class="search-bar-wrap">
          <span class="search-icon-left">${icon('search', 18)}</span>
          <input id="global-search-input" class="search-input" placeholder="Search subject, code (e.g. EC202), title, college..." autofocus />
        </div>
        <div id="global-search-results" class="stack mt-3">
          <p class="text-sm text-muted">Start typing to see instant suggestions, or press Enter to search all materials.</p>
        </div>
      `,
      onMount: (el) => {
        const input = el.querySelector('#global-search-input');
        const results = el.querySelector('#global-search-results');
        let timer = null;
        setTimeout(() => input.focus(), 50);

        input.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            const val = input.value.trim();
            close();
            window.location.hash = val ? `#/explore?q=${encodeURIComponent(val)}` : '#/explore';
          }
        });
        input.addEventListener('input', () => {
          clearTimeout(timer);
          const q = input.value.trim();
          if (!q) {
            results.innerHTML = '<p class="text-sm text-muted">Start typing to see instant suggestions, or press Enter to search all materials.</p>';
            return;
          }
          timer = setTimeout(async () => {
            try {
              const data = await API.getSuggestions(q);
              if (!data.suggestions.length) {
                results.innerHTML = `<button class="btn btn-outline btn-block" id="gs-go">Search for "${esc(q)}"</button>`;
                results.querySelector('#gs-go').addEventListener('click', () => {
                  close();
                  window.location.hash = `#/explore?q=${encodeURIComponent(q)}`;
                });
                return;
              }
              results.innerHTML = data.suggestions.map((s) => `
                <button class="suggestion-item" style="width:100%;border:1px solid var(--border);border-radius:10px;background:var(--surface);" data-sg="${esc(s.text)}">
                  <span>${esc(s.text)}</span>
                  <span class="badge badge-neutral">${esc(s.kind)}</span>
                </button>
              `).join('');
              results.querySelectorAll('[data-sg]').forEach((b) => {
                b.addEventListener('click', () => {
                  close();
                  window.location.hash = `#/explore?q=${encodeURIComponent(b.dataset.sg)}`;
                });
              });
            } catch (e) {}
          }, 180);
        });
      },
    });
  }

  window.UI = {
    esc,
    initials,
    formatDate,
    formatBytes,
    toast,
    openModal,
    confirmDialog,
    openPreviewModal,
    statusBadge,
    renderMaterialCard,
    renderPagination,
    skeletonCards,
    emptyState,
    bindBookmarkButtons,
    workspaceShell,
    toggleTheme,
    openGlobalSearch,
  };
})();
