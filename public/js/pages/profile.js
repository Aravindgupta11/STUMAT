window.Pages = window.Pages || {};

Pages.profile = async function (main) {
  if (!APP.requireLogin()) return;
  const user = APP.user;
  let tab = 'profile';
  let history = { downloads: [], recently_viewed: [] };
  try { history = await API.getHistory(); } catch (e) {}

  function render() {
    let body = '';
    if (tab === 'profile') {
      body = `
        <div class="grid-2" style="align-items:start;">
          <div class="card">
            <h3 class="mb-4">Edit Profile</h3>
            <form id="prof-form" class="form-grid">
              <div class="form-group full">
                <label class="form-label">Full Name *</label>
                <input id="pf-name" class="form-control" required value="${UI.esc(user.full_name)}" />
              </div>
              <div class="form-group full">
                <label class="form-label">Email Address (private)</label>
                <input class="form-control" value="${UI.esc(user.email)}" disabled />
                <span class="form-hint">${user.email_verified ? 'Verified email address.' : 'Not verified yet.'} Never shown publicly.</span>
              </div>
              <div class="form-group full">
                <label class="form-label">College / University *</label>
                <input id="pf-college" class="form-control" required value="${UI.esc(user.college_name)}" />
              </div>
              <div class="form-group">
                <label class="form-label">Branch / Department</label>
                <select id="pf-branch" class="form-control">${ODB_CONFIG.branches.map((b) => `<option ${user.branch === b ? 'selected' : ''}>${UI.esc(b)}</option>`).join('')}</select>
              </div>
              <div class="form-group">
                <label class="form-label">Year of Study</label>
                <select id="pf-year" class="form-control">${ODB_CONFIG.years.map((y) => `<option ${user.year_of_study === y ? 'selected' : ''}>${UI.esc(y)}</option>`).join('')}</select>
              </div>
              <div class="form-group full">
                <label class="form-label">Favorite Subjects (comma-separated, for upload alerts)</label>
                <input id="pf-favs" class="form-control" value="${UI.esc(user.favorite_subjects || '')}" placeholder="e.g. Digital Electronics, Operating Systems" />
              </div>
              <div class="form-group full">
                <label class="form-label">Short Bio</label>
                <textarea id="pf-bio" class="form-control">${UI.esc(user.bio || '')}</textarea>
              </div>
              <div class="form-group full">
                <label class="checkbox-row"><input id="pf-notify-dl" type="checkbox" ${user.notify_downloads ? 'checked' : ''} /><span>Notify me when someone downloads my uploaded material</span></label>
                <label class="checkbox-row"><input id="pf-notify-new" type="checkbox" ${user.notify_new_materials ? 'checked' : ''} /><span>Notify me when new materials are approved in my favorite subjects</span></label>
              </div>
              <div class="form-group full">
                <button type="submit" class="btn btn-primary btn-block">Save Profile Changes</button>
              </div>
            </form>
          </div>

          <div class="card">
            <h3 class="mb-4">Account &amp; Security</h3>
            <div class="flex items-center gap-4 mb-4">
              <div class="avatar avatar-lg" style="background:${UI.esc(user.avatar_color || '#dc2626')};">${UI.esc(UI.initials(user.full_name))}</div>
              <div>
                <h4>${UI.esc(user.full_name)}</h4>
                <p class="text-sm text-muted">${UI.esc(user.branch)} · ${UI.esc(user.year_of_study)}</p>
                <div class="flex gap-2 mt-2">
                  ${user.email_verified ? '<span class="badge badge-success">Email Verified</span>' : '<button class="btn btn-sm btn-outline" id="pf-verify-btn">Verify Email</button>'}
                  ${user.is_admin ? `<span class="badge badge-purple">${UI.esc(user.admin_role || 'Admin')}</span>` : ''}
                </div>
              </div>
            </div>
            <div class="divider"></div>
            <h4 class="mb-3">Change Password</h4>
            <form id="pw-form" class="stack">
              <div class="form-group">
                <label class="form-label">Current Password</label>
                <input id="pw-curr" type="password" class="form-control" required />
              </div>
              <div class="form-group">
                <label class="form-label">New Password</label>
                <input id="pw-new" type="password" class="form-control" minlength="8" required />
              </div>
              <div class="form-group">
                <label class="form-label">Confirm New Password</label>
                <input id="pw-conf" type="password" class="form-control" minlength="8" required />
              </div>
              <button type="submit" class="btn btn-navy btn-block">Update Password</button>
            </form>
          </div>
        </div>
      `;
    } else if (tab === 'downloads') {
      body = history.downloads.length
        ? `<div class="grid-3">${history.downloads.map((m) => UI.renderMaterialCard(m)).join('')}</div>`
        : UI.emptyState({ iconName: 'download', title: 'No downloads yet', message: 'Documents you download will appear here for easy access.', actionHtml: '<a href="#/explore" class="btn btn-primary">Explore Library</a>' });
    } else {
      body = history.recently_viewed.length
        ? `<div class="grid-3">${history.recently_viewed.map((m) => UI.renderMaterialCard(m)).join('')}</div>`
        : UI.emptyState({ iconName: 'eye', title: 'No recently viewed materials', message: 'Open any material details page to start your history.' });
    }

    main.innerHTML = UI.workspaceShell('profile', `
      <div class="page-header">
        <div>
          <h1>My Profile</h1>
          <p>Manage your academic details, privacy settings, download history, and recently viewed files.</p>
        </div>
      </div>
      <div class="tabs">
        <button class="tab-btn ${tab === 'profile' ? 'active' : ''}" data-ptab="profile">${icon('user', 16)} Profile &amp; Security</button>
        <button class="tab-btn ${tab === 'downloads' ? 'active' : ''}" data-ptab="downloads">${icon('download', 16)} Download History (${history.downloads.length})</button>
        <button class="tab-btn ${tab === 'viewed' ? 'active' : ''}" data-ptab="viewed">${icon('eye', 16)} Recently Viewed (${history.recently_viewed.length})</button>
      </div>
      ${body}
    `);

    main.querySelectorAll('[data-ptab]').forEach((b) => b.addEventListener('click', () => { tab = b.dataset.ptab; render(); }));
    UI.bindBookmarkButtons(main);

    const profForm = main.querySelector('#prof-form');
    if (profForm) {
      profForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const res = await API.updateProfile({
            full_name: main.querySelector('#pf-name').value.trim(),
            college_name: main.querySelector('#pf-college').value.trim(),
            branch: main.querySelector('#pf-branch').value,
            year_of_study: main.querySelector('#pf-year').value,
            favorite_subjects: main.querySelector('#pf-favs').value.trim(),
            bio: main.querySelector('#pf-bio').value.trim(),
            notify_downloads: main.querySelector('#pf-notify-dl').checked,
            notify_new_materials: main.querySelector('#pf-notify-new').checked,
          });
          Object.assign(user, res.user);
          APP.user = res.user;
          APP.renderChrome();
          UI.toast(res.message, 'success');
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    }
    const pwForm = main.querySelector('#pw-form');
    if (pwForm) {
      pwForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const res = await API.changePassword({
            current_password: main.querySelector('#pw-curr').value,
            new_password: main.querySelector('#pw-new').value,
            confirm_password: main.querySelector('#pw-conf').value,
          });
          UI.toast(res.message, 'success');
          pwForm.reset();
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    }
    const vBtn = main.querySelector('#pf-verify-btn');
    if (vBtn) {
      vBtn.addEventListener('click', async () => {
        try {
          const res = await API.resendVerification();
          if (res.dev_verification_link) {
            UI.openModal({
              title: 'Verify Your Email',
              bodyHtml: '<p class="text-sm text-muted">SMTP is not configured locally. Click below to verify:</p>',
              footerHtml: `<a href="${UI.esc(res.dev_verification_link)}" class="btn btn-primary" data-close-modal>Verify Email Now</a>`,
            });
          } else UI.toast(res.message, 'success');
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    }
  }

  render();
};
