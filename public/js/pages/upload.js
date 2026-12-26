window.Pages = window.Pages || {};

Pages.upload = async function (main) {
  if (!APP.requireLogin()) return;
  const user = APP.user;
  const currentYear = new Date().getFullYear();
  let subjects = [];
  let colleges = [];
  try {
    const cat = await API.getCatalog();
    subjects = cat.subjects || [];
    colleges = cat.colleges || [];
  } catch (e) {}

  let selectedFile = null;
  let previewObjectUrl = null;

  const content = `
    <div class="page-header">
      <div>
        <h1>Upload Study Materials</h1>
        <p>Complete all three sections and review your submission to publish instantly to all students.</p>
      </div>
      <a href="#/my-uploads" class="btn btn-outline">${icon('folder', 16)} My Uploads</a>
    </div>

    <div class="stepper" id="upload-stepper">
      <div class="step-item active" data-step="1"><span class="step-num"><span>1</span></span> Student Info</div>
      <div class="step-item active" data-step="2"><span class="step-num"><span>2</span></span> Subject Info</div>
      <div class="step-item active" data-step="3"><span class="step-num"><span>3</span></span> Document Upload</div>
      <div class="step-item" data-step="4"><span class="step-num"><span>4</span></span> Confirm &amp; Submit</div>
    </div>

    <div id="upload-error"></div>

    <form id="upload-wizard-form">
      <div id="upload-sections-wrap">
        <!-- SECTION A: STUDENT INFORMATION -->
        <div class="upload-section-card">
          <div class="upload-section-head">
            <div class="stat-icon navy" style="width:40px;height:40px;">${icon('user', 20)}</div>
            <div>
              <h3>Section A: Student Information</h3>
              <p class="text-xs text-muted">Auto-filled from your profile. Please verify before submitting.</p>
            </div>
          </div>
          <div class="form-grid">
            <div class="form-group">
              <label class="form-label" for="up-student">Student Name <span class="req">*</span></label>
              <input id="up-student" class="form-control" required value="${UI.esc(user.full_name)}" />
            </div>
            <div class="form-group">
              <label class="form-label" for="up-college">College Name <span class="req">*</span></label>
              <input id="up-college" class="form-control" list="up-colleges-list" required value="${UI.esc(user.college_name)}" />
              <datalist id="up-colleges-list">${colleges.map((c) => `<option value="${UI.esc(c.name)}"></option>`).join('')}</datalist>
            </div>
            <div class="form-group">
              <label class="form-label" for="up-branch">Branch / Department <span class="req">*</span></label>
              <select id="up-branch" class="form-control" required>
                ${ODB_CONFIG.branches.map((b) => `<option value="${UI.esc(b)}" ${user.branch === b ? 'selected' : ''}>${UI.esc(b)}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="up-year-study">Year of Study <span class="req">*</span></label>
              <select id="up-year-study" class="form-control" required>
                ${ODB_CONFIG.years.map((y) => `<option value="${UI.esc(y)}" ${user.year_of_study === y ? 'selected' : ''}>${UI.esc(y)}</option>`).join('')}
              </select>
            </div>
          </div>
        </div>

        <!-- SECTION B: SUBJECT INFORMATION -->
        <div class="upload-section-card">
          <div class="upload-section-head">
            <div class="stat-icon purple" style="width:40px;height:40px;">${icon('book', 20)}</div>
            <div>
              <h3>Section B: Subject Information</h3>
              <p class="text-xs text-muted">Tag the exact subject, unit, and material type so classmates can find it instantly.</p>
            </div>
          </div>
          <div class="form-grid">
            <div class="form-group">
              <label class="form-label" for="up-subject">Subject Name <span class="req">*</span></label>
              <input id="up-subject" class="form-control" list="up-subjects-list" required placeholder="e.g. Digital Electronics" />
              <datalist id="up-subjects-list">${subjects.map((s) => `<option value="${UI.esc(s.name)}"></option>`).join('')}</datalist>
            </div>
            <div class="form-group">
              <label class="form-label" for="up-code">Subject Code <span class="text-muted">(optional)</span></label>
              <input id="up-code" class="form-control" placeholder="e.g. EC202" />
            </div>
            <div class="form-group">
              <label class="form-label" for="up-unit">Unit Number <span class="req">*</span></label>
              <select id="up-unit" class="form-control" required>
                <option value="">Select unit...</option>
                ${ODB_CONFIG.units.map((u) => `<option value="${UI.esc(u)}">${UI.esc(u)}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="up-type">Material Type <span class="req">*</span></label>
              <select id="up-type" class="form-control" required>
                <option value="">Select material type...</option>
                ${ODB_CONFIG.materialTypes.map((t) => `<option value="${UI.esc(t)}">${UI.esc(t)}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="up-semester">Semester <span class="req">*</span></label>
              <select id="up-semester" class="form-control" required>
                ${ODB_CONFIG.semesters.map((s) => `<option value="${UI.esc(s)}">${UI.esc(s)}</option>`).join('')}
              </select>
            </div>
          </div>
        </div>

        <!-- SECTION C: MATERIAL UPLOAD INFORMATION -->
        <div class="upload-section-card">
          <div class="upload-section-head">
            <div class="stat-icon green" style="width:40px;height:40px;">${icon('upload', 20)}</div>
            <div>
              <h3>Section C: Material Upload Information</h3>
              <p class="text-xs text-muted">Supported formats: PDF, DOC, DOCX, PPT, PPTX · Maximum file size: ${ODB_CONFIG.maxUploadMB} MB</p>
            </div>
          </div>
          <div class="form-grid">
            <div class="form-group">
              <label class="form-label" for="up-title">Material Title <span class="req">*</span></label>
              <input id="up-title" class="form-control" required placeholder="e.g. Unit 2 K-Maps &amp; Logic Circuits Notes" />
            </div>
            <div class="form-group">
              <label class="form-label" for="up-upload-year">Year of Uploading Materials <span class="req">*</span></label>
              <input id="up-upload-year" type="number" class="form-control" required value="${currentYear}" min="2000" max="${currentYear + 1}" />
            </div>
            <div class="form-group full">
              <label class="form-label" for="up-desc">Short Description</label>
              <textarea id="up-desc" class="form-control" placeholder="Briefly describe what topics or exam questions this document covers..."></textarea>
            </div>
            <div class="form-group full">
              <label class="form-label">Upload Document <span class="req">*</span></label>
              <div class="dropzone" id="up-dropzone" tabindex="0" role="button" aria-label="Choose document to upload">
                <input id="up-file-input" type="file" accept=".pdf,.doc,.docx,.ppt,.pptx" class="hidden" />
                <div class="dropzone-icon">${icon('upload', 26)}</div>
                <h4>Click to browse or drag &amp; drop your file here</h4>
                <p class="text-xs text-muted mt-2">PDF, DOC, DOCX, PPT, PPTX · Max ${ODB_CONFIG.maxUploadMB} MB</p>
              </div>
              <div id="up-file-preview"></div>
            </div>
            <div class="form-group full">
              <label class="checkbox-row">
                <input id="up-perm" type="checkbox" required />
                <span>I confirm that I own this study material or have permission to share it for educational purposes.</span>
              </label>
            </div>
          </div>
        </div>

        <div class="flex justify-between items-center flex-wrap gap-3">
          <p class="text-xs text-muted">${icon('shield', 14)} Materials publish immediately for all viewers. Moderators can review or remove reported content anytime.</p>
          <button type="button" id="up-review-btn" class="btn btn-primary btn-lg">Review Before Publishing ${icon('arrowRight', 18)}</button>
        </div>
      </div>

      <!-- CONFIRMATION SCREEN -->
      <div id="upload-confirm-wrap" class="hidden">
        <div class="card">
          <div class="alert alert-info mb-4">
            ${icon('info', 18)}
            <span>Please verify all entered details carefully before clicking <strong>SUBMIT MATERIAL</strong>.</span>
          </div>
          <h3 class="mb-4">Submission Confirmation</h3>
          <div class="confirm-grid" id="confirm-summary-grid"></div>
          <div id="confirm-pdf-preview" class="mt-4"></div>
          <div id="upload-progress-wrap" class="hidden mt-4">
            <div class="flex justify-between text-sm font-semibold">
              <span>Uploading document securely...</span>
              <span id="upload-progress-pct">0%</span>
            </div>
            <div class="progress-wrap"><div class="progress-bar" id="upload-progress-bar"></div></div>
          </div>
          <div class="flex justify-between items-center flex-wrap gap-3 mt-6">
            <button type="button" id="up-back-edit" class="btn btn-outline btn-lg">${icon('arrowLeft', 18)} Edit Details</button>
            <button type="submit" id="up-submit-final" class="btn btn-primary btn-lg">${icon('checkCircle', 18)} SUBMIT MATERIAL</button>
          </div>
        </div>
      </div>
    </form>
  `;

  main.innerHTML = UI.workspaceShell('upload', content);

  const errBox = main.querySelector('#upload-error');
  const dropzone = main.querySelector('#up-dropzone');
  const fileInput = main.querySelector('#up-file-input');
  const filePreviewBox = main.querySelector('#up-file-preview');
  const sectionsWrap = main.querySelector('#upload-sections-wrap');
  const confirmWrap = main.querySelector('#upload-confirm-wrap');

  function showErr(msg) {
    errBox.innerHTML = msg ? `<div class="alert alert-danger mb-4">${icon('alert', 18)}<span>${UI.esc(msg)}</span></div>` : '';
    if (msg) window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function clearFile() {
    selectedFile = null;
    if (previewObjectUrl) { URL.revokeObjectURL(previewObjectUrl); previewObjectUrl = null; }
    fileInput.value = '';
    filePreviewBox.innerHTML = '';
  }

  function handleFile(file) {
    showErr('');
    if (!file) return;
    const ext = '.' + (file.name.split('.').pop() || '').toLowerCase();
    if (!ODB_CONFIG.allowedExtensions.includes(ext)) {
      showErr(`Unsupported file type "${ext}". Allowed: PDF, DOC, DOCX, PPT, PPTX.`);
      return;
    }
    if (file.size > ODB_CONFIG.maxUploadMB * 1024 * 1024) {
      showErr(`File is too large (${UI.formatBytes(file.size)}). Maximum allowed size is ${ODB_CONFIG.maxUploadMB} MB.`);
      return;
    }
    if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    selectedFile = file;
    previewObjectUrl = ext === '.pdf' ? URL.createObjectURL(file) : null;

    filePreviewBox.innerHTML = `
      <div class="file-chip">
        <div class="flex items-center gap-3" style="min-width:0;">
          <div class="stat-icon purple" style="width:40px;height:40px;">${icon('file', 18)}</div>
          <div style="min-width:0;">
            <strong class="text-sm" style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${UI.esc(file.name)}</strong>
            <span class="text-xs text-muted">${UI.esc(ext.slice(1).toUpperCase())} · ${UI.formatBytes(file.size)}</span>
          </div>
        </div>
        <div class="flex gap-2">
          ${previewObjectUrl ? `<button type="button" class="btn btn-sm btn-outline" id="preview-local-btn">${icon('eye', 14)} Preview</button>` : ''}
          <button type="button" class="btn btn-sm btn-outline" id="remove-file-btn" style="color:var(--danger);">${icon('trash', 14)} Remove</button>
        </div>
      </div>
    `;
    filePreviewBox.querySelector('#remove-file-btn').addEventListener('click', clearFile);
    const prevBtn = filePreviewBox.querySelector('#preview-local-btn');
    if (prevBtn) {
      prevBtn.addEventListener('click', () => {
        UI.openModal({
          title: `Preview: ${file.name}`,
          size: 'lg',
          bodyHtml: `<iframe class="preview-frame" src="${previewObjectUrl}"></iframe>`,
        });
      });
    }
  }

  dropzone.addEventListener('click', () => fileInput.click());
  dropzone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); } });
  fileInput.addEventListener('change', (e) => handleFile(e.target.files[0]));
  ['dragenter', 'dragover'].forEach((ev) => dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((ev) => dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove('dragover'); }));
  dropzone.addEventListener('drop', (e) => handleFile(e.dataTransfer.files[0]));

  function collectData() {
    return {
      student_name: main.querySelector('#up-student').value.trim(),
      college_name: main.querySelector('#up-college').value.trim(),
      branch: main.querySelector('#up-branch').value,
      year_of_study: main.querySelector('#up-year-study').value,
      subject_name: main.querySelector('#up-subject').value.trim(),
      subject_code: main.querySelector('#up-code').value.trim(),
      unit_number: main.querySelector('#up-unit').value,
      material_type: main.querySelector('#up-type').value,
      semester: main.querySelector('#up-semester').value,
      material_title: main.querySelector('#up-title').value.trim(),
      upload_year: main.querySelector('#up-upload-year').value.trim(),
      description: main.querySelector('#up-desc').value.trim(),
      permission_confirmed: main.querySelector('#up-perm').checked,
    };
  }

  main.querySelector('#up-review-btn').addEventListener('click', () => {
    showErr('');
    const d = collectData();
    if (!d.student_name || !d.college_name || !d.branch || !d.year_of_study) return showErr('Please complete all fields in Section A (Student Information).');
    if (!d.subject_name || !d.unit_number || !d.material_type || !d.semester) return showErr('Please complete all mandatory fields in Section B (Subject Information).');
    if (!d.material_title || !d.upload_year) return showErr('Please complete the Material Title and Upload Year in Section C.');
    if (!selectedFile) return showErr('Please attach a document (PDF, DOC, DOCX, PPT, or PPTX).');
    if (!d.permission_confirmed) return showErr('Please confirm that you own or have permission to share this document.');

    const entries = [
      ['Student Name', d.student_name],
      ['College Name', d.college_name],
      ['Branch / Department', d.branch],
      ['Year of Study', d.year_of_study],
      ['Subject Name', d.subject_name],
      ['Subject Code', d.subject_code || '—'],
      ['Unit Number', d.unit_number],
      ['Material Type', d.material_type],
      ['Semester', d.semester],
      ['Upload Year', d.upload_year],
      ['Material Title', d.material_title],
      ['Document', `${selectedFile.name} (${UI.formatBytes(selectedFile.size)})`],
      ['Short Description', d.description || '—'],
    ];
    main.querySelector('#confirm-summary-grid').innerHTML = entries.map(([k, v]) => `
      <div class="confirm-item"><small>${UI.esc(k)}</small><strong>${UI.esc(v)}</strong></div>
    `).join('');

    main.querySelector('#confirm-pdf-preview').innerHTML = previewObjectUrl
      ? `<h4 class="mb-2">Document Preview</h4><iframe class="preview-frame" style="height:360px;" src="${previewObjectUrl}"></iframe>`
      : '';

    sectionsWrap.classList.add('hidden');
    confirmWrap.classList.remove('hidden');
    main.querySelectorAll('.step-item').forEach((s, i) => {
      if (i < 3) { s.classList.remove('active'); s.classList.add('done'); }
      else s.classList.add('active');
    });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  main.querySelector('#up-back-edit').addEventListener('click', () => {
    confirmWrap.classList.add('hidden');
    sectionsWrap.classList.remove('hidden');
  });

  main.querySelector('#upload-wizard-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    showErr('');
    if (!selectedFile) return showErr('No file attached.');
    const d = collectData();
    const fd = new FormData();
    Object.entries(d).forEach(([k, v]) => fd.append(k, String(v)));
    fd.append('file', selectedFile);

    const submitBtn = main.querySelector('#up-submit-final');
    const progWrap = main.querySelector('#upload-progress-wrap');
    const progBar = main.querySelector('#upload-progress-bar');
    const progPct = main.querySelector('#upload-progress-pct');

    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner"></span> Submitting...';
    progWrap.classList.remove('hidden');

    try {
      const res = await API.uploadMaterial(fd, (pct) => {
        progBar.style.width = `${pct}%`;
        progPct.textContent = `${pct}%`;
      });
      if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
      UI.toast(res.message, 'success');
      window.location.hash = '#/my-uploads';
    } catch (err) {
      showErr(err.message);
      submitBtn.disabled = false;
      submitBtn.innerHTML = `${icon('checkCircle', 18)} SUBMIT MATERIAL`;
      progWrap.classList.add('hidden');
    }
  });
};
