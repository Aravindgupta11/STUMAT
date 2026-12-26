window.Pages = window.Pages || {};

Pages.community = async function (main, params) {
  let tab = params.get('tab') || 'leaderboard';
  const wrap = (inner) => (APP.user ? UI.workspaceShell('community', inner) : `<div class="container section-tight">${inner}</div>`);
  main.innerHTML = wrap(UI.skeletonCards(6));

  try {
    const data = await API.getCommunity();

    function render() {
      let body = '';
      if (tab === 'leaderboard') {
        body = `
          <div class="grid-2" style="align-items:start;">
            <div class="card">
              <h3 class="mb-4">${icon('award', 18)} Top Student Contributors</h3>
              ${data.leaderboard.length ? `
                <div class="stack">
                  ${data.leaderboard.map((u, idx) => `
                    <div class="flex items-center justify-between gap-3" style="padding:12px;border-radius:12px;background:var(--surface-muted);">
                      <div class="flex items-center gap-3" style="min-width:0;">
                        <span class="rank-badge ${idx < 3 ? 'rank-' + (idx + 1) : ''}">${idx + 1}</span>
                        <span class="avatar avatar-sm" style="background:${UI.esc(u.avatar_color || '#dc2626')};">${UI.esc(UI.initials(u.full_name))}</span>
                        <div style="min-width:0;">
                          <strong class="text-sm" style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${UI.esc(u.full_name)}</strong>
                          <span class="text-xs text-muted">${UI.esc(u.branch)} · ${UI.esc(u.college_name)}</span>
                        </div>
                      </div>
                      <div style="text-align:right;white-space:nowrap;">
                        <strong class="text-sm">${u.upload_count} uploads</strong>
                        <div class="text-xs text-muted">${u.total_downloads} dl${u.avg_rating ? ` · ★ ${u.avg_rating}` : ''}</div>
                      </div>
                    </div>
                  `).join('')}
                </div>
              ` : '<p class="text-muted text-sm">No contributors yet.</p>'}
            </div>

            <div class="card">
              <h3 class="mb-4">${icon('clock', 18)} Recently Active Contributors</h3>
              <div class="stack">
                ${data.recently_active.map((u) => `
                  <div class="flex items-center justify-between gap-3" style="padding:12px;border-radius:12px;border:1px solid var(--border);">
                    <div class="flex items-center gap-3">
                      <span class="avatar avatar-sm" style="background:${UI.esc(u.avatar_color || '#dc2626')};">${UI.esc(UI.initials(u.full_name))}</span>
                      <div>
                        <strong class="text-sm" style="display:block;">${UI.esc(u.full_name)}</strong>
                        <span class="text-xs text-muted">${UI.esc(u.year_of_study)} · ${UI.esc(u.branch)}</span>
                      </div>
                    </div>
                    <span class="text-xs text-muted">${UI.esc(UI.formatDate(u.last_upload_at))}</span>
                  </div>
                `).join('')}
              </div>
              <div class="alert alert-info mt-4">
                ${icon('lock', 16)}
                <span class="text-xs">Student privacy protected: contributor email addresses are never displayed publicly.</span>
              </div>
            </div>
          </div>
        `;
      } else if (tab === 'colleges') {
        body = `
          <div class="grid-3">
            ${data.colleges_library.map((c) => `
              <a href="#/explore?college=${encodeURIComponent(c.college_name)}" class="dept-card">
                <div class="flex items-center justify-between">
                  <div class="stat-icon navy" style="width:40px;height:40px;">${icon('building', 20)}</div>
                  <span class="badge badge-purple">${c.material_count} files</span>
                </div>
                <h4>${UI.esc(c.college_name)}</h4>
                <div class="text-xs text-muted flex justify-between">
                  <span>${c.contributor_count} contributor${c.contributor_count === 1 ? '' : 's'}</span>
                  <span>${c.total_downloads} downloads</span>
                </div>
              </a>
            `).join('')}
          </div>
        `;
      } else {
        body = `
          <div class="grid-4">
            ${data.subjects_library.map((s) => `
              <a href="#/explore?subject=${encodeURIComponent(s.subject_name)}" class="dept-card">
                <span class="badge badge-navy" style="width:fit-content;">${UI.esc(s.branch)}</span>
                <h4 style="font-size:0.98rem;">${UI.esc(s.subject_name)}</h4>
                <div class="text-xs text-muted flex justify-between mt-2">
                  <span>${s.material_count} file${s.material_count === 1 ? '' : 's'}</span>
                  <span>${s.total_downloads} dl</span>
                </div>
              </a>
            `).join('')}
          </div>
        `;
      }

      main.innerHTML = wrap(`
        <div class="page-header">
          <div>
            <h1>Student Community &amp; Collections</h1>
            <p>Celebrate top contributors, browse college libraries, and jump into subject-wise collections.</p>
          </div>
          <a href="#/upload" class="btn btn-primary">${icon('upload', 16)} Contribute Material</a>
        </div>
        <div class="tabs">
          <button class="tab-btn ${tab === 'leaderboard' ? 'active' : ''}" data-tab="leaderboard">${icon('award', 16)} Leaderboard</button>
          <button class="tab-btn ${tab === 'colleges' ? 'active' : ''}" data-tab="colleges">${icon('building', 16)} College-wise Library</button>
          <button class="tab-btn ${tab === 'subjects' ? 'active' : ''}" data-tab="subjects">${icon('book', 16)} Subject Collections</button>
        </div>
        ${body}
      `);

      main.querySelectorAll('[data-tab]').forEach((b) => {
        b.addEventListener('click', () => { tab = b.dataset.tab; render(); });
      });
    }

    render();
  } catch (err) {
    main.innerHTML = wrap(UI.emptyState({ iconName: 'alert', title: 'Could not load community', message: err.message }));
  }
};
