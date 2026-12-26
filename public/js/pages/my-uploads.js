window.Pages = window.Pages || {};

Pages.myUploads = async function (main) {
  if (!APP.requireLogin()) return;
  let statusFilter = '';

  async function render() {
    main.innerHTML = UI.workspaceShell('my-uploads', UI.skeletonCards(3));
    try {
      const data = await API.getMyUploads(statusFilter);
      const s = data.summary || {};

      const rowsHtml = data.items.length ? `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Material</th>
                <th>Subject &amp; Unit</th>
                <th>Uploaded</th>
                <th>Status</th>
                <th>Downloads</th>
                <th style="text-align:right;">Actions</th>
              </tr>
            </thead>
            <tbody>
              ${data.items.map((m) => `
                <tr>
                  <td style="min-width:220px;">
                    <a href="#/material/${UI.esc(m.id)}" class="font-semibold" style="color:var(--text);">${UI.esc(m.material_title)}</a>
                    <div class="text-xs text-muted">${UI.esc(m.material_type)} · ${UI.esc(m.file_ext)} · ${UI.esc(UI.formatBytes(m.file_size))}</div>
                    ${m.rejection_reason ? `<div class="text-xs mt-2" style="color:var(--danger);margin-top:4px;"><strong>Note:</strong> ${UI.esc(m.rejection_reason)}</div>` : ''}
                  </td>
                  <td>
                    <span class="font-semibold">${UI.esc(m.subject_name)}</span>
                    <div class="text-xs text-muted">${UI.esc(m.unit_number)} · ${UI.esc(m.branch)}</div>
                  </td>
                  <td class="text-sm text-muted">${UI.esc(UI.formatDate(m.created_at))}</td>
                  <td>${UI.statusBadge(m.approval_status)}</td>
                  <td><strong>${m.download_count || 0}</strong> <span class="text-xs text-muted">(${m.view_count || 0} views)</span></td>
                  <td style="text-align:right;white-space:nowrap;">
                    <button class="btn btn-sm btn-outline" data-preview="${UI.esc(m.id)}" title="Preview">${icon('eye', 14)}</button>
                    <button class="btn btn-sm btn-outline" data-edit="${UI.esc(m.id)}" title="Edit / Replace file">${icon('edit', 14)} Edit</button>
                    <button class="btn btn-sm btn-outline" style="color:var(--danger);" data-delete="${UI.esc(m.id)}" title="Delete">${icon('trash', 14)}</button>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      ` : UI.emptyState({
        iconName: 'upload',
        title: statusFilter ? `No ${statusFilter} uploads` : 'No uploads yet',
        message: 'Share your notes, question banks, or lab manuals with students across colleges.',
        actionHtml: '<a href="#/upload" class="btn btn-primary">Upload Your First Material</a>',
      });

      const content = `
        <div class="page-header">
          <div>
            <h1>My Uploads</h1>
            <p>Track approval statuses, download statistics, edit details, or replace documents.</p>
          </div>
          <a href="#/upload" class="btn btn-primary">${icon('upload', 16)} Upload New Material</a>
        </div>

        <div class="stats-grid mb-6">
          <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon purple">${icon('file', 20)}</div><div><div class="stat-value">${s.total || 0}</div><div class="stat-label">Total Uploads</div></div></div>
          <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon green">${icon('checkCircle', 20)}</div><div><div class="stat-value">${s.approved || 0}</div><div class="stat-label">Approved</div></div></div>
          <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon amber">${icon('clock', 20)}</div><div><div class="stat-value">${s.pending || 0}</div><div class="stat-label">Pending Review</div></div></div>
          <div class="stat-card" style="box-shadow:var(--shadow-xs);"><div class="stat-icon navy">${icon('download', 20)}</div><div><div class="stat-value">${s.total_downloads || 0}</div><div class="stat-label">Total Downloads</div></div></div>
        </div>

        <div class="tabs">
          <button class="tab-btn ${statusFilter === '' ? 'active' : ''}" data-status="">All (${s.total || 0})</button>
          <button class="tab-btn ${statusFilter === 'approved' ? 'active' : ''}" data-status="approved">Approved (${s.approved || 0})</button>
          <button class="tab-btn ${statusFilter === 'pending' ? 'active' : ''}" data-status="pending">Pending (${s.pending || 0})</button>
          <button class="tab-btn ${statusFilter === 'rejected' ? 'active' : ''}" data-status="rejected">Rejected (${s.rejected || 0})</button>
        </div>

        ${rowsHtml}
      `;

      main.innerHTML = UI.workspaceShell('my-uploads', content);

      main.querySelectorAll('[data-status]').forEach((btn) => {
        btn.addEventListener('click', () => { statusFilter = btn.dataset.status; render(); });
      });

      const byId = Object.fromEntries(data.items.map((x) => [x.id, x]));

      main.querySelectorAll('[data-preview]').forEach((btn) => {
        btn.addEventListener('click', () => UI.openPreviewModal(byId[btn.dataset.preview]));
      });

      main.querySelectorAll('[data-delete]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const m = byId[btn.dataset.delete];
          const ok = await UI.confirmDialog({
            title: 'Delete Material',
            message: `Permanently delete "${m.material_title}" and its uploaded document?`,
            confirmText: 'Delete',
            danger: true,
          });
          if (!ok) return;
          try {
            const res = await API.deleteMaterial(m.id);
            UI.toast(res.message, 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });

      main.querySelectorAll('[data-edit]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const m = byId[btn.dataset.edit];
          const close = UI.openModal({
            title: 'Edit Material / Replace File',
            bodyHtml: `
              <form id="edit-mat-form" class="form-grid">
                <div class="form-group full">
                  <label class="form-label">Material Title *</label>
                  <input id="em-title" class="form-control" required value="${UI.esc(m.material_title)}" />
                </div>
                <div class="form-group">
                  <label class="form-label">Subject Name *</label>
                  <input id="em-subject" class="form-control" required value="${UI.esc(m.subject_name)}" />
                </div>
                <div class="form-group">
                  <label class="form-label">Subject Code</label>
                  <input id="em-code" class="form-control" value="${UI.esc(m.subject_code)}" />
                </div>
                <div class="form-group">
                  <label class="form-label">Unit Number</label>
                  <select id="em-unit" class="form-control">${ODB_CONFIG.units.map((u) => `<option ${m.unit_number === u ? 'selected' : ''}>${UI.esc(u)}</option>`).join('')}</select>
                </div>
                <div class="form-group">
                  <label class="form-label">Material Type</label>
                  <select id="em-type" class="form-control">${ODB_CONFIG.materialTypes.map((t) => `<option ${m.material_type === t ? 'selected' : ''}>${UI.esc(t)}</option>`).join('')}</select>
                </div>
                <div class="form-group">
                  <label class="form-label">Branch</label>
                  <select id="em-branch" class="form-control">${ODB_CONFIG.branches.map((b) => `<option ${m.branch === b ? 'selected' : ''}>${UI.esc(b)}</option>`).join('')}</select>
                </div>
                <div class="form-group">
                  <label class="form-label">Semester</label>
                  <select id="em-sem" class="form-control">${ODB_CONFIG.semesters.map((s2) => `<option ${m.semester === s2 ? 'selected' : ''}>${UI.esc(s2)}</option>`).join('')}</select>
                </div>
                <div class="form-group full">
                  <label class="form-label">Description</label>
                  <textarea id="em-desc" class="form-control">${UI.esc(m.description)}</textarea>
                </div>
                <div class="form-group full">
                  <label class="form-label">Replace Document (optional)</label>
                  <input id="em-file" type="file" class="form-control" accept=".pdf,.doc,.docx,.ppt,.pptx" />
                  <span class="form-hint">Current: ${UI.esc(m.file_name)}. Changes update immediately for all students.</span>
                </div>
                <div class="form-group full">
                  <button type="submit" class="btn btn-primary btn-block">Save Changes</button>
                </div>
              </form>
            `,
            onMount: (el) => {
              el.querySelector('#edit-mat-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const file = el.querySelector('#em-file').files[0];
                const fd = new FormData();
                fd.append('material_title', el.querySelector('#em-title').value.trim());
                fd.append('subject_name', el.querySelector('#em-subject').value.trim());
                fd.append('subject_code', el.querySelector('#em-code').value.trim());
                fd.append('unit_number', el.querySelector('#em-unit').value);
                fd.append('material_type', el.querySelector('#em-type').value);
                fd.append('branch', el.querySelector('#em-branch').value);
                fd.append('semester', el.querySelector('#em-sem').value);
                fd.append('description', el.querySelector('#em-desc').value.trim());
                if (file) fd.append('file', file);
                try {
                  const res = await API.updateMaterial(m.id, fd);
                  UI.toast(res.message, 'success');
                  close();
                  render();
                } catch (err) { UI.toast(err.message, 'error'); }
              });
            },
          });
        });
      });
    } catch (err) {
      main.innerHTML = UI.workspaceShell('my-uploads', UI.emptyState({ iconName: 'alert', title: 'Error loading uploads', message: err.message }));
    }
  }

  await render();
};
