window.Pages = window.Pages || {};

Pages.dashboard = async function (main) {
  if (!APP.requireLogin()) return;
  const user = APP.user;
  main.innerHTML = UI.workspaceShell('dashboard', `
    <div class="skeleton" style="height:120px;margin-bottom:20px;"></div>
    ${UI.skeletonCards(3)}
  `);

  try {
    const data = await API.getDashboard();
    const s = data.stats || {};
    const firstName = user.full_name.split(' ')[0];

    const content = `
      ${!user.email_verified ? `
        <div class="alert alert-warning mb-4" style="align-items:center;justify-content:space-between;flex-wrap:wrap;">
          <div class="flex items-center gap-2">${icon('mail', 18)}<span>Your email address is not verified yet. Verify it to keep your account secure.</span></div>
          <button class="btn btn-sm btn-outline" id="dash-resend-verify">Send Verification Link</button>
        </div>
      ` : ''}

      <div class="page-header">
        <div>
          <h1>Welcome back, ${UI.esc(firstName)}!</h1>
          <p>${UI.esc(user.college_name)} · ${UI.esc(user.branch)} · ${UI.esc(user.year_of_study)}</p>
        </div>
        <div class="flex gap-2 flex-wrap">
          <a href="#/explore" class="btn btn-outline">${icon('search', 16)} Explore Materials</a>
          <a href="#/upload" class="btn btn-primary">${icon('upload', 16)} Quick Upload</a>
        </div>
      </div>

      <div class="stats-grid mb-6">
        <div class="stat-card" style="box-shadow:var(--shadow-xs);">
          <div class="stat-icon purple">${icon('file', 22)}</div>
          <div><div class="stat-value">${s.total_uploads || 0}</div><div class="stat-label">My Uploaded Materials</div></div>
        </div>
        <div class="stat-card" style="box-shadow:var(--shadow-xs);">
          <div class="stat-icon green">${icon('download', 22)}</div>
          <div><div class="stat-value">${s.total_downloads || 0}</div><div class="stat-label">Downloads of My Files</div></div>
        </div>
        <div class="stat-card" style="box-shadow:var(--shadow-xs);">
          <div class="stat-icon navy">${icon('bookmark', 22)}</div>
          <div><div class="stat-value">${s.bookmarks_count || 0}</div><div class="stat-label">Saved Bookmarks</div></div>
        </div>
        <div class="stat-card" style="box-shadow:var(--shadow-xs);">
          <div class="stat-icon amber">${icon('bell', 22)}</div>
          <div><div class="stat-value">${s.unread_notifications || 0}</div><div class="stat-label">Unread Notifications</div></div>
        </div>
      </div>

      <div class="grid-2 mb-6" style="align-items:start;">
        <div class="card">
          <div class="flex justify-between items-center mb-3">
            <h3>My Upload Status</h3>
            <a href="#/my-uploads" class="text-sm" style="color:var(--accent);font-weight:600;">Manage All</a>
          </div>
          <div class="flex gap-2 flex-wrap mb-4">
            <span class="badge badge-success">${s.approved_uploads || 0} Approved</span>
            <span class="badge badge-warning">${s.pending_uploads || 0} Pending Review</span>
            <span class="badge badge-danger">${s.rejected_uploads || 0} Rejected</span>
          </div>
          ${data.my_recent_uploads.length ? `
            <div class="stack">
              ${data.my_recent_uploads.map((m) => `
                <div class="flex justify-between items-center gap-3" style="padding:10px 12px;border-radius:10px;background:var(--surface-muted);">
                  <div style="min-width:0;">
                    <a href="#/material/${UI.esc(m.id)}" class="font-semibold text-sm" style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${UI.esc(m.material_title)}</a>
                    <span class="text-xs text-muted">${UI.esc(m.subject_name)} · ${m.download_count} downloads</span>
                  </div>
                  ${UI.statusBadge(m.approval_status)}
                </div>
              `).join('')}
            </div>
          ` : `<p class="text-sm text-muted">You haven't uploaded any study materials yet. <a href="#/upload" style="color:var(--accent);font-weight:600;">Share your first note!</a></p>`}
        </div>

        <div class="card">
          <div class="flex justify-between items-center mb-3">
            <h3>Recent Notifications</h3>
            <a href="#/notifications" class="text-sm" style="color:var(--accent);font-weight:600;">Notification Centre</a>
          </div>
          ${data.notifications.length ? `
            <div class="stack">
              ${data.notifications.slice(0, 5).map((n) => `
                <a href="${UI.esc(n.link || '#/notifications')}" class="notif-item ${n.is_read ? '' : 'unread'}" style="padding:12px 14px;">
                  <div style="min-width:0;">
                    <strong class="text-sm">${UI.esc(n.title)}</strong>
                    <p class="text-xs text-muted mt-2" style="margin-top:2px;">${UI.esc(n.message)}</p>
                  </div>
                </a>
              `).join('')}
            </div>
          ` : `<p class="text-sm text-muted">You are all caught up!</p>`}
        </div>
      </div>

      ${data.bookmarks.length ? `
        <section class="mb-6">
          <div class="section-header" style="margin-bottom:14px;">
            <h3>Saved / Bookmarked Materials</h3>
            <a href="#/bookmarks" class="btn btn-sm btn-outline">View All Bookmarks</a>
          </div>
          <div class="grid-2">${data.bookmarks.map((m) => UI.renderMaterialCard(m)).join('')}</div>
        </section>
      ` : ''}

      ${data.recommended.length ? `
        <section class="mb-6">
          <div class="section-header" style="margin-bottom:14px;">
            <h3>Recommended For ${UI.esc(user.branch)}</h3>
            <a href="#/explore?branch=${encodeURIComponent(user.branch)}" class="btn btn-sm btn-outline">More in ${UI.esc(user.branch)}</a>
          </div>
          <div class="grid-2">${data.recommended.map((m) => UI.renderMaterialCard(m)).join('')}</div>
        </section>
      ` : ''}

      <section>
        <div class="section-header" style="margin-bottom:14px;">
          <h3>Recently Uploaded Across Colleges</h3>
          <a href="#/explore" class="btn btn-sm btn-outline">Explore Library</a>
        </div>
        <div class="grid-3">${data.recent_materials.map((m) => UI.renderMaterialCard(m)).join('')}</div>
      </section>
    `;

    main.innerHTML = UI.workspaceShell('dashboard', content);
    UI.bindBookmarkButtons(main);
    const resendBtn = main.querySelector('#dash-resend-verify');
    if (resendBtn) {
      resendBtn.addEventListener('click', async () => {
        try {
          const res = await API.resendVerification();
          if (res.dev_verification_link) {
            UI.openModal({
              title: 'Verify Your Email',
              bodyHtml: `<p class="text-sm text-muted">SMTP is not configured locally. Click below to verify your email:</p>`,
              footerHtml: `<a href="${UI.esc(res.dev_verification_link)}" class="btn btn-primary" data-close-modal>Verify Email Now</a>`,
            });
          } else {
            UI.toast(res.message, 'success');
          }
        } catch (err) {
          UI.toast(err.message, 'error');
        }
      });
    }
  } catch (err) {
    main.innerHTML = UI.workspaceShell('dashboard', UI.emptyState({ iconName: 'alert', title: 'Could not load dashboard', message: err.message }));
  }
};
