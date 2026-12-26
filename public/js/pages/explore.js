window.Pages = window.Pages || {};

Pages.explore = async function (main, params) {
  let state = {
    q: params.get('q') || '',
    subject: params.get('subject') || '',
    subject_code: params.get('subject_code') || '',
    college: params.get('college') || '',
    branch: params.get('branch') || '',
    year_of_study: params.get('year_of_study') || '',
    semester: params.get('semester') || '',
    unit: params.get('unit') || '',
    material_type: params.get('material_type') || '',
    upload_year: params.get('upload_year') || '',
    collection: params.get('collection') || '',
    sort: params.get('sort') || 'latest',
    page: parseInt(params.get('page') || '1', 10) || 1,
  };

  let catalog = { colleges: [], upload_years: [new Date().getFullYear()] };
  try { catalog = await API.getCatalog(); } catch (e) {}

  const body = `
    <div class="page-header">
      <div>
        <h1>${state.collection === 'exam_prep' ? 'Exam Preparation Hub' : 'Explore Study Materials'}</h1>
        <p>${state.collection === 'exam_prep' ? 'Important questions, previous question papers, and last-minute study guides.' : 'Combine multiple filters simultaneously to find exact unit-wise notes and papers.'}</p>
      </div>
      <div class="flex gap-2 flex-wrap">
        <button class="btn btn-sm ${state.collection === 'exam_prep' ? 'btn-primary' : 'btn-outline'}" id="btn-exam-toggle">${icon('zap', 15)} Exam Prep Mode</button>
        <a href="#/upload" class="btn btn-sm btn-primary">${icon('upload', 15)} Upload Notes</a>
      </div>
    </div>

    <div class="filter-panel">
      <div class="flex gap-3 flex-wrap">
        <div class="search-bar-wrap">
          <span class="search-icon-left">${icon('search', 18)}</span>
          <input id="exp-q" class="search-input" value="${UI.esc(state.q)}" placeholder="Search title, subject (e.g. Digital Electronics), code (EC202), college..." autocomplete="off" />
          <div id="exp-suggestions" class="suggestions-box hidden"></div>
        </div>
        <select id="exp-sort" class="form-control" style="width:auto;min-width:170px;">
          <option value="latest" ${state.sort === 'latest' ? 'selected' : ''}>Sort: Latest Uploads</option>
          <option value="downloads" ${state.sort === 'downloads' ? 'selected' : ''}>Sort: Most Downloaded</option>
          <option value="rating" ${state.sort === 'rating' ? 'selected' : ''}>Sort: Highest Rated</option>
        </select>
        <button id="exp-search-btn" class="btn btn-primary">${icon('search', 16)} Search</button>
      </div>

      <div class="filters-grid">
        <input id="exp-subject" class="form-control" value="${UI.esc(state.subject)}" placeholder="Subject name..." />
        <input id="exp-code" class="form-control" value="${UI.esc(state.subject_code)}" placeholder="Subject code (e.g. EC202)" />
        <select id="exp-branch" class="form-control">
          <option value="">All Branches</option>
          ${ODB_CONFIG.branches.map((b) => `<option value="${UI.esc(b)}" ${state.branch === b ? 'selected' : ''}>${UI.esc(b)}</option>`).join('')}
        </select>
        <select id="exp-year" class="form-control">
          <option value="">All Years of Study</option>
          ${ODB_CONFIG.years.map((y) => `<option value="${UI.esc(y)}" ${state.year_of_study === y ? 'selected' : ''}>${UI.esc(y)}</option>`).join('')}
        </select>
        <select id="exp-semester" class="form-control">
          <option value="">All Semesters</option>
          ${ODB_CONFIG.semesters.map((s) => `<option value="${UI.esc(s)}" ${state.semester === s ? 'selected' : ''}>${UI.esc(s)}</option>`).join('')}
        </select>
        <select id="exp-unit" class="form-control">
          <option value="">All Units</option>
          ${ODB_CONFIG.units.map((u) => `<option value="${UI.esc(u)}" ${state.unit === u ? 'selected' : ''}>${UI.esc(u)}</option>`).join('')}
        </select>
        <select id="exp-type" class="form-control">
          <option value="">All Material Types</option>
          ${ODB_CONFIG.materialTypes.map((t) => `<option value="${UI.esc(t)}" ${state.material_type === t ? 'selected' : ''}>${UI.esc(t)}</option>`).join('')}
        </select>
        <select id="exp-college" class="form-control">
          <option value="">All Colleges</option>
          ${(catalog.colleges || []).map((c) => `<option value="${UI.esc(c.name)}" ${state.college === c.name ? 'selected' : ''}>${UI.esc(c.name)}</option>`).join('')}
        </select>
      </div>

      <div class="flex justify-between items-center mt-3 flex-wrap gap-2">
        <div class="flex items-center gap-2">
          <select id="exp-upload-year" class="form-control" style="width:auto;min-width:150px;padding:7px 10px;font-size:0.84rem;">
            <option value="">All Upload Years</option>
            ${(catalog.upload_years || []).map((yr) => `<option value="${yr}" ${String(state.upload_year) === String(yr) ? 'selected' : ''}>Uploaded ${yr}</option>`).join('')}
          </select>
          <span id="exp-count" class="text-sm text-muted"></span>
        </div>
        <button id="exp-clear" class="btn btn-sm btn-ghost">${icon('x', 14)} Clear Filters</button>
      </div>
    </div>

    <div id="exp-results">${UI.skeletonCards(6)}</div>
  `;

  main.innerHTML = APP.user
    ? UI.workspaceShell('explore', body)
    : `<div class="container section-tight">${body}</div>`;

  const resultsBox = main.querySelector('#exp-results');
  const countBox = main.querySelector('#exp-count');
  const qInput = main.querySelector('#exp-q');
  const suggBox = main.querySelector('#exp-suggestions');

  function readControls(resetPage = true) {
    state.q = qInput.value.trim();
    state.subject = main.querySelector('#exp-subject').value.trim();
    state.subject_code = main.querySelector('#exp-code').value.trim();
    state.branch = main.querySelector('#exp-branch').value;
    state.year_of_study = main.querySelector('#exp-year').value;
    state.semester = main.querySelector('#exp-semester').value;
    state.unit = main.querySelector('#exp-unit').value;
    state.material_type = main.querySelector('#exp-type').value;
    state.college = main.querySelector('#exp-college').value;
    state.upload_year = main.querySelector('#exp-upload-year').value;
    state.sort = main.querySelector('#exp-sort').value;
    if (resetPage) state.page = 1;
  }

  async function loadResults() {
    resultsBox.innerHTML = UI.skeletonCards(6);
    try {
      const res = await API.getMaterials({ ...state, limit: 12 });
      countBox.textContent = `${res.total} approved material${res.total === 1 ? '' : 's'} found`;
      if (!res.items.length) {
        resultsBox.innerHTML = UI.emptyState({
          iconName: 'search',
          title: 'No matching study materials',
          message: 'Try clearing some filters or searching a broader keyword.',
          actionHtml: `<button class="btn btn-outline" id="empty-clear-btn">Clear All Filters</button>`,
        });
        const ec = resultsBox.querySelector('#empty-clear-btn');
        if (ec) ec.addEventListener('click', clearFilters);
        return;
      }
      resultsBox.innerHTML = `
        <div class="grid-3">${res.items.map((m) => UI.renderMaterialCard(m)).join('')}</div>
        ${UI.renderPagination(res.page, res.total_pages)}
      `;
      UI.bindBookmarkButtons(resultsBox);
      resultsBox.querySelectorAll('[data-page]').forEach((b) => {
        b.addEventListener('click', () => {
          state.page = parseInt(b.dataset.page, 10);
          loadResults();
          window.scrollTo({ top: 0, behavior: 'smooth' });
        });
      });
    } catch (err) {
      resultsBox.innerHTML = UI.emptyState({ iconName: 'alert', title: 'Error loading materials', message: err.message });
    }
  }

  function clearFilters() {
    state = {
      q: '', subject: '', subject_code: '', college: '', branch: '',
      year_of_study: '', semester: '', unit: '', material_type: '',
      upload_year: '', collection: '', sort: 'latest', page: 1,
    };
    qInput.value = '';
    ['#exp-subject', '#exp-code', '#exp-branch', '#exp-year', '#exp-semester', '#exp-unit', '#exp-type', '#exp-college', '#exp-upload-year'].forEach((sel) => {
      main.querySelector(sel).value = '';
    });
    main.querySelector('#exp-sort').value = 'latest';
    main.querySelector('#btn-exam-toggle').classList.remove('btn-primary');
    main.querySelector('#btn-exam-toggle').classList.add('btn-outline');
    loadResults();
  }

  main.querySelector('#exp-search-btn').addEventListener('click', () => { readControls(); suggBox.classList.add('hidden'); loadResults(); });
  main.querySelector('#exp-clear').addEventListener('click', clearFilters);
  main.querySelector('#btn-exam-toggle').addEventListener('click', (e) => {
    state.collection = state.collection === 'exam_prep' ? '' : 'exam_prep';
    e.currentTarget.classList.toggle('btn-primary', state.collection === 'exam_prep');
    e.currentTarget.classList.toggle('btn-outline', state.collection !== 'exam_prep');
    state.page = 1;
    loadResults();
  });

  ['#exp-branch', '#exp-year', '#exp-semester', '#exp-unit', '#exp-type', '#exp-college', '#exp-upload-year', '#exp-sort'].forEach((sel) => {
    main.querySelector(sel).addEventListener('change', () => { readControls(); loadResults(); });
  });

  let debounce = null;
  qInput.addEventListener('input', () => {
    clearTimeout(debounce);
    const val = qInput.value.trim();
    if (!val) { suggBox.classList.add('hidden'); return; }
    debounce = setTimeout(async () => {
      try {
        const res = await API.getSuggestions(val);
        if (!res.suggestions.length) { suggBox.classList.add('hidden'); return; }
        suggBox.innerHTML = res.suggestions.map((s) => `
          <div class="suggestion-item" data-val="${UI.esc(s.text)}">
            <span>${UI.esc(s.text)}</span><span class="badge badge-neutral">${UI.esc(s.kind)}</span>
          </div>
        `).join('');
        suggBox.classList.remove('hidden');
        suggBox.querySelectorAll('.suggestion-item').forEach((item) => {
          item.addEventListener('click', () => {
            qInput.value = item.dataset.val;
            suggBox.classList.add('hidden');
            readControls();
            loadResults();
          });
        });
      } catch (e) {}
    }, 180);
  });
  qInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { suggBox.classList.add('hidden'); readControls(); loadResults(); }
  });
  document.addEventListener('click', (e) => {
    if (!suggBox.contains(e.target) && e.target !== qInput) suggBox.classList.add('hidden');
  });

  await loadResults();
};
