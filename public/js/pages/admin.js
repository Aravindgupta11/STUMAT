window.Pages = window.Pages || {};

Pages.admin = async function (main, params) {
  if (!APP.requireLogin()) return;
  if (!APP.user.is_admin) {
    main.innerHTML = UI.workspaceShell('admin', UI.emptyState({
      iconName: 'shield',
      title: 'Administrator Access Required',
      message: 'This control panel is restricted to authorised administrators.',
      actionHtml: '<a href="#/dashboard" class="btn btn-primary">Return to Dashboard</a>',
    }));
    return;
  }

  let tab = params.get('tab') || 'overview';

  async function render() {
    main.innerHTML = UI.workspaceShell('admin', '<div class="skeleton" style="height:260px;"></div>');
    try {
      const overview = await API.adminOverview();
      const s = overview.stats;
      let panelHtml = '';

      if (tab === 'overview') {
        panelHtml = `
          <div class="stats-grid mb-6">
            <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon navy">${icon('users', 20)}</div><div><div class="stat-value">${s.total_students}</div><div class="stat-label">Total Students</div></div></div>
            <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon purple">${icon('building', 20)}</div><div><div class="stat-value">${s.total_colleges}</div><div class="stat-label">Colleges</div></div></div>
            <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon amber">${icon('clock', 20)}</div><div><div class="stat-value">${s.pending_materials}</div><div class="stat-label">Pending Approval</div></div></div>
            <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon green">${icon('download', 20)}</div><div><div class="stat-value">${s.total_downloads}</div><div class="stat-label">Total Downloads</div></div></div>
          </div>
          <div class="grid-3 mb-6">
            <div class="card"><span class="text-xs text-muted font-bold">TOTAL MATERIALS</span><h2 style="font-size:2rem;margin-top:4px;">${s.total_materials}</h2><p class="text-xs text-muted mt-2">${s.approved_materials} approved · ${s.rejected_materials} rejected</p></div>
            <div class="card"><span class="text-xs text-muted font-bold">OPEN REPORTS</span><h2 style="font-size:2rem;margin-top:4px;color:${s.open_reports > 0 ? 'var(--danger)' : 'var(--success)'};">${s.open_reports}</h2><a href="#/admin?tab=reports" class="text-xs" style="color:var(--accent);font-weight:600;">Review reports &rarr;</a></div>
            <div class="card"><span class="text-xs text-muted font-bold">CATALOG</span><h2 style="font-size:2rem;margin-top:4px;">${s.total_subjects}</h2><p class="text-xs text-muted mt-2">${s.total_departments} departments · ${s.total_colleges} colleges</p></div>
          </div>
          <div class="card">
            <h3 class="mb-3">Recent Platform Activity</h3>
            <div class="table-wrap" style="border:none;">
              <table class="data-table">
                <thead><tr><th>Actor</th><th>Action</th><th>Summary</th><th>Time</th></tr></thead>
                <tbody>
                  ${overview.activity.map((a) => `
                    <tr>
                      <td class="font-semibold">${UI.esc(a.actor_name)}</td>
                      <td><span class="badge badge-neutral">${UI.esc(a.action)}</span></td>
                      <td class="text-sm">${UI.esc(a.summary)}</td>
                      <td class="text-xs text-muted">${UI.esc(UI.formatDate(a.created_at))}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        `;
      } else if (tab === 'pending' || tab === 'materials') {
        const res = await API.adminMaterials({ status: tab === 'pending' ? 'pending' : 'all' });
        const byId = Object.fromEntries(res.items.map((x) => [x.id, x]));
        panelHtml = `
          <div class="flex justify-between items-center mb-4 flex-wrap gap-2">
            <h3>${tab === 'pending' ? `Pending Approval Queue (${res.items.length})` : `All Uploaded Materials (${res.items.length})`}</h3>
          </div>
          ${res.items.length ? `
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>Material</th><th>Contributor</th><th>Subject / Unit</th><th>Status</th><th style="text-align:right;">Moderation Actions</th></tr></thead>
                <tbody>
                  ${res.items.map((m) => `
                    <tr>
                      <td style="min-width:220px;">
                        <strong>${UI.esc(m.material_title)}</strong>
                        <div class="text-xs text-muted">${UI.esc(m.material_type)} · ${UI.esc(m.file_ext)} · ${UI.esc(UI.formatBytes(m.file_size))}</div>
                      </td>
                      <td><strong>${UI.esc(m.student_name)}</strong><div class="text-xs text-muted">${UI.esc(m.college_name)} · ${UI.esc(m.branch)}</div></td>
                      <td>${UI.esc(m.subject_name)}<div class="text-xs text-muted">${UI.esc(m.unit_number)} · ${UI.esc(m.semester)}</div></td>
                      <td>${UI.statusBadge(m.approval_status)}</td>
                      <td style="text-align:right;white-space:nowrap;">
                        <button class="btn btn-sm btn-outline" data-adm-prev="${UI.esc(m.id)}">${icon('eye', 14)} Preview</button>
                        ${m.approval_status !== 'approved' ? `<button class="btn btn-sm btn-success" data-adm-approve="${UI.esc(m.id)}">${icon('check', 14)} Approve</button>` : ''}
                        ${m.approval_status !== 'rejected' ? `<button class="btn btn-sm btn-outline" style="color:var(--warning);" data-adm-reject="${UI.esc(m.id)}">Reject</button>` : ''}
                        ${m.user_id === APP.user.id ? `<button class="btn btn-sm btn-outline" style="color:var(--danger);" data-adm-del="${UI.esc(m.id)}" title="Delete your own file">${icon('trash', 14)}</button>` : ''}
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : UI.emptyState({ iconName: 'checkCircle', title: 'Queue is clear!', message: 'All submitted materials have been reviewed.' })}
        `;
        setTimeout(() => bindMaterialActions(byId), 0);
      } else if (tab === 'users') {
        const res = await API.adminUsers();
        panelHtml = `
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Student</th><th>Email</th><th>College &amp; Branch</th><th>Uploads</th><th>Role</th><th>Status</th><th style="text-align:right;">Manage</th></tr></thead>
              <tbody>
                ${res.items.map((u) => `
                  <tr>
                    <td><strong>${UI.esc(u.full_name)}</strong><div class="text-xs text-muted">${UI.esc(u.year_of_study)}</div></td>
                    <td class="text-sm text-muted">${UI.esc(u.email)}</td>
                    <td class="text-sm">${UI.esc(u.college_name)}<div class="text-xs text-muted">${UI.esc(u.branch)}</div></td>
                    <td><strong>${u.upload_count}</strong> <span class="text-xs text-muted">(${u.total_downloads} dl)</span></td>
                    <td>${u.admin_role ? `<span class="badge badge-purple">${UI.esc(u.admin_role)}</span>` : '<span class="badge badge-neutral">Student</span>'}</td>
                    <td>${u.is_active ? '<span class="badge badge-success">Active</span>' : '<span class="badge badge-danger">Suspended</span>'}</td>
                    <td style="text-align:right;white-space:nowrap;">
                      ${u.id !== APP.user.id ? `
                        <button class="btn btn-sm btn-outline" data-usr-act="${u.is_active ? 'suspend' : 'activate'}" data-uid="${UI.esc(u.id)}">${u.is_active ? 'Suspend' : 'Activate'}</button>
                        ${!u.admin_role ? `<button class="btn btn-sm btn-outline" data-usr-act="make_admin" data-uid="${UI.esc(u.id)}">Make Admin</button>` : ''}
                      ` : '<span class="text-xs text-muted">Current Admin</span>'}
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `;
      } else if (tab === 'reports') {
        const res = await API.adminReports();
        panelHtml = res.items.length ? `
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Material</th><th>Reported By</th><th>Reason</th><th>Status</th><th style="text-align:right;">Actions</th></tr></thead>
              <tbody>
                ${res.items.map((r) => `
                  <tr>
                    <td><a href="#/material/${UI.esc(r.material_id)}" class="font-semibold">${UI.esc(r.material_title)}</a><div class="text-xs text-muted">By ${UI.esc(r.uploader_name)}</div></td>
                    <td>${UI.esc(r.reporter_name)}</td>
                    <td><strong>${UI.esc(r.reason)}</strong><div class="text-xs text-muted">${UI.esc(r.details)}</div></td>
                    <td><span class="badge ${r.status === 'open' ? 'badge-danger' : r.status === 'resolved' ? 'badge-success' : 'badge-neutral'}">${UI.esc(r.status)}</span></td>
                    <td style="text-align:right;white-space:nowrap;">
                      <button class="btn btn-sm btn-success" data-rep-id="${UI.esc(r.id)}" data-rep-st="resolved">Resolve</button>
                      <button class="btn btn-sm btn-outline" data-rep-id="${UI.esc(r.id)}" data-rep-st="dismissed">Dismiss</button>
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        ` : UI.emptyState({ iconName: 'checkCircle', title: 'No reports', message: 'The community has not flagged any content.' });
      } else if (tab === 'catalog') {
        const cat = await API.getCatalog();
        panelHtml = `
          <div class="grid-3" style="align-items:start;">
            <div class="card">
              <h3 class="mb-3">Colleges (${cat.colleges.length})</h3>
              <form class="flex gap-2 mb-3" data-cat-form="colleges">
                <input name="name" class="form-control" placeholder="Add college name..." required />
                <button class="btn btn-primary btn-sm" type="submit">${icon('plus', 15)}</button>
              </form>
              <div class="stack" style="max-height:360px;overflow-y:auto;">
                ${cat.colleges.map((c) => `<div class="flex justify-between items-center text-sm" style="padding:8px 10px;background:var(--surface-muted);border-radius:8px;"><span>${UI.esc(c.name)}</span></div>`).join('')}
              </div>
            </div>
            <div class="card">
              <h3 class="mb-3">Departments (${cat.departments.length})</h3>
              <form class="flex gap-2 mb-3" data-cat-form="departments">
                <input name="name" class="form-control" placeholder="Add department..." required />
                <button class="btn btn-primary btn-sm" type="submit">${icon('plus', 15)}</button>
              </form>
              <div class="stack" style="max-height:360px;overflow-y:auto;">
                ${cat.departments.map((d) => `<div class="flex justify-between items-center text-sm" style="padding:8px 10px;background:var(--surface-muted);border-radius:8px;"><span>${UI.esc(d.name)}</span></div>`).join('')}
              </div>
            </div>
            <div class="card">
              <h3 class="mb-3">Subjects (${cat.subjects.length})</h3>
              <form class="stack mb-3" data-cat-form="subjects">
                <input name="name" class="form-control" placeholder="Subject name..." required />
                <div class="flex gap-2">
                  <input name="code" class="form-control" placeholder="Code" />
                  <select name="department_name" class="form-control">${ODB_CONFIG.branches.map((b) => `<option>${UI.esc(b)}</option>`).join('')}</select>
                  <button class="btn btn-primary btn-sm" type="submit">${icon('plus', 15)}</button>
                </div>
              </form>
              <div class="stack" style="max-height:320px;overflow-y:auto;">
                ${cat.subjects.map((sub) => `<div class="flex justify-between items-center text-sm" style="padding:8px 10px;background:var(--surface-muted);border-radius:8px;"><span><strong>${UI.esc(sub.name)}</strong> <small class="text-muted">${UI.esc(sub.department_name)}</small></span></div>`).join('')}
              </div>
            </div>
          </div>
        `;
      } else if (tab === 'announcements') {
        panelHtml = `
          <div class="grid-2" style="align-items:start;">
            <div class="card">
              <h3 class="mb-3">${icon('megaphone', 18)} Send Platform Announcement</h3>
              <form id="ann-form" class="stack">
                <div class="form-group">
                  <label class="form-label">Announcement Title *</label>
                  <input id="ann-title" class="form-control" required placeholder="e.g. Semester Exam Notes Drive" />
                </div>
                <div class="form-group">
                  <label class="form-label">Target Audience</label>
                  <select id="ann-target" class="form-control">
                    <option value="ALL">All Active Students</option>
                    ${ODB_CONFIG.branches.map((b) => `<option value="${UI.esc(b)}">${UI.esc(b)} Students Only</option>`).join('')}
                  </select>
                </div>
                <div class="form-group">
                  <label class="form-label">Message *</label>
                  <textarea id="ann-msg" class="form-control" required placeholder="Write a helpful announcement..."></textarea>
                </div>
                <button type="submit" class="btn btn-primary btn-block">${icon('send', 16)} Send Announcement</button>
              </form>
            </div>
            <div class="card">
              <h3 class="mb-3">Sent History</h3>
              ${overview.announcements.length ? `
                <div class="stack">
                  ${overview.announcements.map((a) => `
                    <div style="padding:12px;border-radius:10px;background:var(--surface-muted);">
                      <strong class="text-sm">${UI.esc(a.title)}</strong>
                      <p class="text-xs text-muted mt-2" style="margin-top:4px;">${UI.esc(a.message)}</p>
                      <div class="text-xs text-muted mt-2">${UI.esc(a.target_branch)} · ${a.recipients_count} recipients · ${UI.esc(UI.formatDate(a.created_at))}</div>
                    </div>
                  `).join('')}
                </div>
              ` : '<p class="text-sm text-muted">No announcements sent yet.</p>'}
            </div>
          </div>
        `;
      }

      main.innerHTML = UI.workspaceShell('admin', `
        <div class="page-header">
          <div>
            <h1>Administrator Dashboard</h1>
            <p>Approve uploads, manage students, moderate reports, curate catalogs, and monitor platform activity.</p>
          </div>
          <span class="badge badge-purple" style="padding:8px 14px;">${icon('shield', 14)} ${UI.esc(APP.user.admin_role || 'Admin')}</span>
        </div>

        <div class="tabs">
          <button class="tab-btn ${tab === 'overview' ? 'active' : ''}" data-atab="overview">Overview &amp; Activity</button>
          <button class="tab-btn ${tab === 'pending' ? 'active' : ''}" data-atab="pending">Pending (${s.pending_materials})</button>
          <button class="tab-btn ${tab === 'materials' ? 'active' : ''}" data-atab="materials">All Materials (${s.total_materials})</button>
          <button class="tab-btn ${tab === 'users' ? 'active' : ''}" data-atab="users">Students (${s.total_students})</button>
          <button class="tab-btn ${tab === 'reports' ? 'active' : ''}" data-atab="reports">Reports (${s.open_reports})</button>
          <button class="tab-btn ${tab === 'catalog' ? 'active' : ''}" data-atab="catalog">Colleges / Depts / Subjects</button>
          <button class="tab-btn ${tab === 'announcements' ? 'active' : ''}" data-atab="announcements">Announcements</button>
        </div>

        ${panelHtml}
      `);

      main.querySelectorAll('[data-atab]').forEach((b) => b.addEventListener('click', () => { tab = b.dataset.atab; render(); }));

      main.querySelectorAll('[data-usr-act]').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            const res = await API.adminManageUser(b.dataset.uid, b.dataset.usrAct);
            UI.toast(res.message, 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });

      main.querySelectorAll('[data-rep-id]').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            const res = await API.adminResolveReport(b.dataset.repId, { status: b.dataset.repSt });
            UI.toast(res.message, 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });

      main.querySelectorAll('[data-cat-form]').forEach((f) => {
        f.addEventListener('submit', async (e) => {
          e.preventDefault();
          const entity = f.dataset.catForm;
          const body = Object.fromEntries(new FormData(f).entries());
          try {
            await API.adminAddCatalog(entity, body);
            UI.toast('Added successfully!', 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });
      main.querySelectorAll('[data-cat-del]').forEach((b) => {
        b.addEventListener('click', async () => {
          const ok = await UI.confirmDialog({ title: 'Delete Entry', message: 'Remove this catalog item?', confirmText: 'Delete', danger: true });
          if (!ok) return;
          try {
            await API.adminDeleteCatalog(b.dataset.catDel, b.dataset.cid);
            UI.toast('Deleted.', 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });

      const annForm = main.querySelector('#ann-form');
      if (annForm) {
        annForm.addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            const res = await API.adminAnnouncement({
              title: main.querySelector('#ann-title').value.trim(),
              target_branch: main.querySelector('#ann-target').value,
              message: main.querySelector('#ann-msg').value.trim(),
            });
            UI.toast(res.message, 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      }
    } catch (err) {
      main.innerHTML = UI.workspaceShell('admin', UI.emptyState({ iconName: 'alert', title: 'Admin dashboard error', message: err.message }));
    }
  }

  function bindMaterialActions(byId) {
    main.querySelectorAll('[data-adm-prev]').forEach((b) => {
      b.addEventListener('click', () => UI.openPreviewModal(byId[b.dataset.admPrev]));
    });
    main.querySelectorAll('[data-adm-approve]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          const res = await API.adminReviewMaterial(b.dataset.admApprove, { status: 'approved' });
          UI.toast(res.message, 'success');
          render();
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    });
    main.querySelectorAll('[data-adm-reject]').forEach((b) => {
      b.addEventListener('click', () => {
        const id = b.dataset.admReject;
        const close = UI.openModal({
          title: 'Reject Submission',
          bodyHtml: `
            <form id="rej-form" class="stack">
              <div class="form-group">
                <label class="form-label">Reason for rejection (sent to student)</label>
                <textarea id="rej-reason" class="form-control" required placeholder="e.g. Document pages are blurry or missing Unit 2 content..."></textarea>
              </div>
              <button type="submit" class="btn btn-danger btn-block">Reject Material</button>
            </form>
          `,
          onMount: (el) => {
            el.querySelector('#rej-form').addEventListener('submit', async (e) => {
              e.preventDefault();
              try {
                const res = await API.adminReviewMaterial(id, { status: 'rejected', rejection_reason: el.querySelector('#rej-reason').value.trim() });
                UI.toast(res.message, 'success');
                close();
                render();
              } catch (err) { UI.toast(err.message, 'error'); }
            });
          },
        });
      });
    });
    main.querySelectorAll('[data-adm-del]').forEach((b) => {
      b.addEventListener('click', async () => {
        const ok = await UI.confirmDialog({ title: 'Remove Material', message: 'Permanently delete this material and its file?', confirmText: 'Delete', danger: true });
        if (!ok) return;
        try {
          await API.deleteMaterial(b.dataset.admDel);
          UI.toast('Removed.', 'success');
          render();
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    });
  }

  await render();
};
