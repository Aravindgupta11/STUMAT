window.Pages = window.Pages || {};

Pages.detail = async function (main, _params, materialId) {
  const wrap = (inner) => (APP.user ? UI.workspaceShell('explore', inner) : `<div class="container section-tight">${inner}</div>`);
  main.innerHTML = wrap('<div class="skeleton" style="height:420px;"></div>');

  try {
    const data = await API.getMaterial(materialId);
    const m = data.material;
    const isLogged = Boolean(APP.user);

    const renderStars = (score) => [1, 2, 3, 4, 5].map((i) => `
      <button class="star-btn ${i <= score ? 'filled' : ''}" data-rate="${i}" title="Rate ${i} star${i > 1 ? 's' : ''}" aria-label="Rate ${i}">
        ${icon(i <= score ? 'starFilled' : 'star', 22)}
      </button>
    `).join('');

    const content = `
      <div class="mb-4">
        <a href="#/explore" class="btn btn-sm btn-ghost">${icon('arrowLeft', 15)} Back to Library</a>
      </div>

      ${m.approval_status !== 'approved' ? `
        <div class="alert ${m.approval_status === 'rejected' ? 'alert-danger' : 'alert-warning'} mb-4">
          ${icon('alert', 18)}
          <div>
            <strong>Status: ${UI.esc(m.approval_status.toUpperCase())}</strong> — This material is not publicly visible yet.
            ${m.rejection_reason ? `<div class="mt-2">Moderator note: ${UI.esc(m.rejection_reason)}</div>` : ''}
          </div>
        </div>
      ` : ''}

      <div class="detail-grid">
        <div class="stack" style="gap:20px;">
          <div class="card">
            <div class="flex justify-between items-center gap-3 flex-wrap mb-3">
              <div class="mat-badges">
                <span class="badge badge-purple">${UI.esc(m.material_type)}</span>
                <span class="badge badge-navy">${UI.esc(m.unit_number)}</span>
                <span class="badge badge-neutral">${UI.esc(m.file_ext)} · ${UI.esc(UI.formatBytes(m.file_size))}</span>
                ${UI.statusBadge(m.approval_status)}
              </div>
              <div class="flex items-center gap-2">
                <span class="badge badge-neutral">${icon('eye', 13)} ${m.view_count || 0} views</span>
                <span class="badge badge-neutral" id="det-dl-count">${icon('download', 13)} ${m.download_count || 0} downloads</span>
              </div>
            </div>

            <h1 style="font-size:clamp(1.4rem,2.4vw,1.95rem);font-weight:800;">${UI.esc(m.material_title)}</h1>
            <div class="mat-subject mt-2" style="font-size:1rem;">${UI.esc(m.subject_name)}${m.subject_code ? ` (${UI.esc(m.subject_code)})` : ''}</div>
            ${m.description ? `<p class="text-muted mt-3" style="line-height:1.7;">${UI.esc(m.description)}</p>` : ''}

            <div class="flex gap-2 flex-wrap mt-6">
              ${isLogged ? `
                <a href="${UI.esc(m.download_url)}" class="btn btn-primary btn-lg" id="det-download-btn">${icon('download', 18)} Download Document</a>
                <button class="btn btn-outline btn-lg" id="det-preview-btn">${icon('eye', 18)} ${m.can_preview ? 'Full Preview' : 'Preview Info'}</button>
                <button class="btn btn-outline btn-lg" id="det-bookmark-btn">${icon(m.is_bookmarked ? 'bookmarkFilled' : 'bookmark', 18, m.is_bookmarked ? 'star-gold' : '')} ${m.is_bookmarked ? 'Bookmarked' : 'Bookmark'}</button>
                <button class="btn btn-ghost btn-lg" id="det-report-btn" style="color:var(--danger);">${icon('flag', 16)} Report</button>
              ` : `
                <a href="#/login" class="btn btn-primary btn-lg">${icon('lock', 18)} Sign In to Download &amp; Preview</a>
                <a href="#/register" class="btn btn-outline btn-lg">Create Free Account</a>
              `}
            </div>
          </div>

          <!-- Inline Document Preview -->
          <div class="card">
            <h3 class="mb-3">Document Preview</h3>
            ${!isLogged ? `
              <div class="empty-state">
                <div class="empty-icon">${icon('lock', 26)}</div>
                <h4>Authenticated Access Required</h4>
                <p class="text-muted mt-2">Sign in with your student account to preview and securely download this document.</p>
                <a href="#/login" class="btn btn-primary mt-4">Sign In Now</a>
              </div>
            ` : m.can_preview ? `
              <iframe class="preview-frame" src="${UI.esc(m.preview_url)}" title="${UI.esc(m.material_title)}"></iframe>
            ` : `
              <div class="empty-state">
                <div class="empty-icon">${icon('file', 26)}</div>
                <h4>Inline preview not available for .${UI.esc(m.file_ext.toLowerCase())}</h4>
                <p class="text-muted mt-2">Click <strong>Download Document</strong> to open <code>${UI.esc(m.file_name)}</code> in your office viewer.</p>
              </div>
            `}
          </div>

          <!-- Rating & Comments -->
          <div class="card">
            <div class="flex justify-between items-center flex-wrap gap-3 mb-4">
              <div>
                <h3>Ratings &amp; Student Feedback</h3>
                <p class="text-sm text-muted" id="det-rating-summary">
                  ${m.rating_count > 0 ? `${Number(m.avg_rating).toFixed(1)} / 5 average from ${m.rating_count} rating${m.rating_count === 1 ? '' : 's'}` : 'No ratings yet — be the first to rate!'}
                </p>
              </div>
              <div class="rating-stars" id="det-stars">
                ${isLogged ? renderStars(m.user_rating || 0) : `<span class="text-sm text-muted">Sign in to rate</span>`}
              </div>
            </div>

            <div class="divider"></div>

            <h4 class="mb-3">${icon('message', 16)} Comments (${data.comments.length})</h4>
            ${isLogged && m.approval_status === 'approved' ? `
              <form id="comment-form" class="mb-4">
                <textarea id="comment-input" class="form-control" rows="3" placeholder="Share how this material helped you, or suggest a clarification..." required></textarea>
                <div class="flex justify-between items-center mt-2">
                  <span class="text-xs text-muted">Your email is never shown publicly.</span>
                  <button type="submit" class="btn btn-primary btn-sm">${icon('send', 14)} Post Comment</button>
                </div>
              </form>
            ` : ''}

            <div id="comments-list" class="stack">
              ${data.comments.length ? data.comments.map((c) => `
                <div class="comment-item" data-comment-id="${UI.esc(c.id)}">
                  <div class="flex justify-between items-center gap-2">
                    <div class="flex items-center gap-2">
                      <span class="avatar avatar-sm" style="background:${UI.esc(c.avatar_color || '#dc2626')};">${UI.esc(UI.initials(c.full_name))}</span>
                      <div>
                        <strong class="text-sm">${UI.esc(c.full_name)}</strong>
                        <span class="text-xs text-muted" style="display:block;">${UI.esc(c.branch)} · ${UI.esc(c.college_name)} · ${UI.esc(UI.formatDate(c.created_at))}</span>
                      </div>
                    </div>
                    <div class="flex items-center gap-2">
                      <button class="btn btn-sm ${c.user_helpful ? 'btn-primary' : 'btn-outline'}" data-helpful="${UI.esc(c.id)}">
                        ${icon('thumbsUp', 13)} <span>${c.helpful_count || 0}</span>
                      </button>
                      ${c.can_delete ? `<button class="icon-btn" style="width:30px;height:30px;color:var(--danger);" data-del-comment="${UI.esc(c.id)}" title="Delete">${icon('trash', 14)}</button>` : ''}
                    </div>
                  </div>
                  <p class="text-sm" style="white-space:pre-wrap;">${UI.esc(c.content)}</p>
                </div>
              `).join('') : `<p class="text-sm text-muted">No comments yet. Start the discussion!</p>`}
            </div>
          </div>
        </div>

        <!-- Right Info Sidebar -->
        <aside class="stack" style="gap:20px;">
          <div class="card">
            <h3 class="mb-3">Contributor</h3>
            <div class="flex items-center gap-3">
              <div class="avatar" style="width:46px;height:46px;background:${UI.esc(m.contributor_color || '#dc2626')};">${UI.esc(UI.initials(m.student_name))}</div>
              <div>
                <strong style="display:block;">${UI.esc(m.student_name)}</strong>
                <span class="text-xs text-muted">${UI.esc(m.year_of_study)} · ${UI.esc(m.branch)}</span>
                <span class="text-xs text-muted" style="display:block;">${UI.esc(m.college_name)}</span>
              </div>
            </div>
          </div>

          <div class="card">
            <h3 class="mb-3">Material Details</h3>
            <div class="stack" style="gap:10px;font-size:0.87rem;">
              <div class="flex justify-between"><span class="text-muted">Subject</span><strong>${UI.esc(m.subject_name)}</strong></div>
              ${m.subject_code ? `<div class="flex justify-between"><span class="text-muted">Subject Code</span><strong>${UI.esc(m.subject_code)}</strong></div>` : ''}
              <div class="flex justify-between"><span class="text-muted">Semester</span><strong>${UI.esc(m.semester)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Unit</span><strong>${UI.esc(m.unit_number)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Material Type</span><strong>${UI.esc(m.material_type)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Branch</span><strong>${UI.esc(m.branch)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Year of Study</span><strong>${UI.esc(m.year_of_study)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Upload Year</span><strong>${UI.esc(m.upload_year)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">Uploaded On</span><strong>${UI.esc(UI.formatDate(m.created_at))}</strong></div>
              <div class="flex justify-between"><span class="text-muted">File</span><strong style="max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${UI.esc(m.file_name)}">${UI.esc(m.file_name)}</strong></div>
              <div class="flex justify-between"><span class="text-muted">File Size</span><strong>${UI.esc(UI.formatBytes(m.file_size))}</strong></div>
            </div>
          </div>

          ${data.related.length ? `
            <div class="card">
              <h3 class="mb-3">Related Materials</h3>
              <div class="stack">
                ${data.related.map((r) => `
                  <a href="#/material/${UI.esc(r.id)}" style="padding:10px 12px;border-radius:10px;background:var(--surface-muted);display:block;">
                    <strong class="text-sm" style="display:block;">${UI.esc(r.material_title)}</strong>
                    <span class="text-xs text-muted">${UI.esc(r.subject_name)} · ${UI.esc(r.unit_number)} · ${r.download_count} dl</span>
                  </a>
                `).join('')}
              </div>
            </div>
          ` : ''}
        </aside>
      </div>
    `;

    main.innerHTML = wrap(content);

    // Events
    const previewBtn = main.querySelector('#det-preview-btn');
    if (previewBtn) previewBtn.addEventListener('click', () => UI.openPreviewModal(m));

    const dlBtn = main.querySelector('#det-download-btn');
    if (dlBtn) {
      dlBtn.addEventListener('click', () => {
        setTimeout(() => {
          const el = main.querySelector('#det-dl-count');
          if (el) el.innerHTML = `${icon('download', 13)} ${(m.download_count || 0) + 1} downloads`;
        }, 400);
        UI.toast('Downloading document...', 'info');
      });
    }

    const bmBtn = main.querySelector('#det-bookmark-btn');
    if (bmBtn) {
      bmBtn.addEventListener('click', async () => {
        try {
          const res = await API.toggleBookmark(m.id);
          m.is_bookmarked = res.bookmarked;
          bmBtn.innerHTML = `${icon(res.bookmarked ? 'bookmarkFilled' : 'bookmark', 18, res.bookmarked ? 'star-gold' : '')} ${res.bookmarked ? 'Bookmarked' : 'Bookmark'}`;
          UI.toast(res.message, 'success');
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    }

    const reportBtn = main.querySelector('#det-report-btn');
    if (reportBtn) {
      reportBtn.addEventListener('click', () => {
        const close = UI.openModal({
          title: 'Report Material',
          bodyHtml: `
            <form id="report-form" class="stack">
              <div class="form-group">
                <label class="form-label">Reason <span class="req">*</span></label>
                <select id="rep-reason" class="form-control" required>
                  <option value="">Select reason...</option>
                  <option>Incorrect or misleading content</option>
                  <option>Incomplete or corrupted file</option>
                  <option>Copyright / unauthorised sharing</option>
                  <option>Spam or inappropriate material</option>
                  <option>Wrong subject or unit tagged</option>
                </select>
              </div>
              <div class="form-group">
                <label class="form-label">Additional Details</label>
                <textarea id="rep-details" class="form-control" placeholder="Help our moderators understand the issue..."></textarea>
              </div>
              <button type="submit" class="btn btn-danger btn-block">Submit Report</button>
            </form>
          `,
          onMount: (el) => {
            el.querySelector('#report-form').addEventListener('submit', async (e) => {
              e.preventDefault();
              try {
                const res = await API.reportMaterial(m.id, {
                  reason: el.querySelector('#rep-reason').value,
                  details: el.querySelector('#rep-details').value.trim(),
                });
                UI.toast(res.message, 'success');
                close();
              } catch (err) { UI.toast(err.message, 'error'); }
            });
          },
        });
      });
    }

    // Star ratings
    main.querySelectorAll('[data-rate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const score = parseInt(btn.dataset.rate, 10);
        try {
          const res = await API.rateMaterial(m.id, score);
          main.querySelector('#det-stars').innerHTML = renderStars(res.user_rating);
          main.querySelector('#det-rating-summary').textContent = `${Number(res.avg_rating).toFixed(1)} / 5 average from ${res.rating_count} rating${res.rating_count === 1 ? '' : 's'}`;
          UI.toast(res.message, 'success');
          // Rebind newly rendered stars
          Pages.detail(main, _params, materialId);
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    });

    // Comment submit
    const cForm = main.querySelector('#comment-form');
    if (cForm) {
      cForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const input = main.querySelector('#comment-input');
        const content = input.value.trim();
        if (!content) return;
        try {
          await API.postComment(m.id, content);
          UI.toast('Comment posted!', 'success');
          Pages.detail(main, _params, materialId);
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    }

    // Helpful votes & delete comment
    main.querySelectorAll('[data-helpful]').forEach((b) => {
      b.addEventListener('click', async () => {
        if (!APP.user) { UI.toast('Sign in to mark comments helpful.', 'info'); return; }
        try {
          const res = await API.toggleHelpful(b.dataset.helpful);
          b.classList.toggle('btn-primary', res.user_helpful);
          b.classList.toggle('btn-outline', !res.user_helpful);
          b.querySelector('span').textContent = res.helpful_count;
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    });
    main.querySelectorAll('[data-del-comment]').forEach((b) => {
      b.addEventListener('click', async () => {
        const ok = await UI.confirmDialog({ title: 'Delete Comment', message: 'Remove this comment permanently?', confirmText: 'Delete', danger: true });
        if (!ok) return;
        try {
          await API.deleteComment(b.dataset.delComment);
          UI.toast('Comment deleted.', 'success');
          Pages.detail(main, _params, materialId);
        } catch (err) { UI.toast(err.message, 'error'); }
      });
    });
  } catch (err) {
    main.innerHTML = wrap(UI.emptyState({ iconName: 'alert', title: 'Cannot view material', message: err.message, actionHtml: '<a href="#/explore" class="btn btn-primary">Back to Explore</a>' }));
  }
};
