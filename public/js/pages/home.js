window.Pages = window.Pages || {};

Pages.home = async function (main) {
  main.innerHTML = `
    <section class="hero">
      <div class="container hero-grid">
        <div>
          <div class="hero-pill">${icon('sparkles', 14)} STUMAT · Student Material Network</div>
          <h1>Your Knowledge.<br /><span class="highlight">Your Community.</span><br />Your Success.</h1>
          <p class="hero-sub">Find, share and explore educational materials from students across different colleges and universities.</p>
          <div class="hero-cta">
            <a href="#/explore" class="btn btn-white btn-lg">${icon('search', 18)} Explore Study Materials</a>
            <a href="#/upload" class="btn btn-glass btn-lg">${icon('upload', 18)} Share Your Materials</a>
          </div>
          <p class="hero-mission">${icon('award', 16)} "One Student Shares. Thousands of Students Learn."</p>
        </div>
        <div class="hero-card">
          <div class="hero-card-title">Exam-Ready Highlights</div>
          <div class="hero-mini-list">
            <a href="#/explore?collection=exam_prep" class="hero-mini-item">
              <div class="hero-mini-icon">${icon('zap', 18)}</div>
              <div><strong>Exam Preparation Hub</strong><span>Important questions, past papers &amp; guides</span></div>
            </a>
            <a href="#/community" class="hero-mini-item">
              <div class="hero-mini-icon">${icon('award', 18)}</div>
              <div><strong>Top Contributors</strong><span>Recognising helpful students across colleges</span></div>
            </a>
            <a href="#/explore?sort=downloads" class="hero-mini-item">
              <div class="hero-mini-icon">${icon('download', 18)}</div>
              <div><strong>Most Downloaded</strong><span>Peer-reviewed notes trusted before exams</span></div>
            </a>
            <a href="#/upload" class="hero-mini-item">
              <div class="hero-mini-icon">${icon('shield', 18)}</div>
              <div><strong>Verified &amp; Moderated</strong><span>Every upload is reviewed before publishing</span></div>
            </a>
          </div>
        </div>
      </div>
    </section>

    <div class="container stats-strip" id="home-stats">
      <div class="stats-grid">
        ${Array.from({ length: 4 }).map(() => '<div class="skeleton" style="height:96px;border-radius:18px;"></div>').join('')}
      </div>
    </div>

    <div id="home-dynamic" class="container section">
      ${UI.skeletonCards(6)}
    </div>
  `;

  try {
    const data = await API.getHome();
    const s = data.stats || {};
    document.getElementById('home-stats').innerHTML = `
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-icon purple">${icon('users', 22)}</div>
          <div><div class="stat-value">${Number(s.total_students || 0).toLocaleString()}</div><div class="stat-label">Registered Students</div></div>
        </div>
        <div class="stat-card">
          <div class="stat-icon navy">${icon('file', 22)}</div>
          <div><div class="stat-value">${Number(s.total_materials || 0).toLocaleString()}</div><div class="stat-label">Approved Materials</div></div>
        </div>
        <div class="stat-card">
          <div class="stat-icon amber">${icon('building', 22)}</div>
          <div><div class="stat-value">${Number(s.total_colleges || 0).toLocaleString()}</div><div class="stat-label">Participating Colleges</div></div>
        </div>
        <div class="stat-card">
          <div class="stat-icon green">${icon('download', 22)}</div>
          <div><div class="stat-value">${Number(s.total_downloads || 0).toLocaleString()}</div><div class="stat-label">Total Downloads</div></div>
        </div>
      </div>
    `;

    const recentHtml = data.recent_materials.length
      ? `<div class="grid-3">${data.recent_materials.map((m) => UI.renderMaterialCard(m)).join('')}</div>`
      : UI.emptyState({ iconName: 'file', title: 'No materials published yet', message: 'Be the first student to upload and help the community.' });

    const topDlHtml = data.most_downloaded.length
      ? `<div class="grid-3">${data.most_downloaded.map((m) => UI.renderMaterialCard(m)).join('')}</div>`
      : '';

    const subjectsHtml = data.popular_subjects.length
      ? `<div class="grid-4">
          ${data.popular_subjects.map((sub) => `
            <a href="#/explore?subject=${encodeURIComponent(sub.subject_name)}" class="dept-card">
              <span class="badge badge-purple" style="width:fit-content;">${UI.esc(sub.branch)}</span>
              <h4 style="font-size:1rem;">${UI.esc(sub.subject_name)}</h4>
              <div class="text-xs text-muted flex justify-between mt-2">
                <span>${sub.material_count} material${sub.material_count === 1 ? '' : 's'}</span>
                <span>${sub.total_downloads} downloads</span>
              </div>
            </a>
          `).join('')}
        </div>`
      : '';

    const deptsHtml = `
      <div class="grid-3">
        ${data.departments.map((d) => `
          <a href="#/explore?branch=${encodeURIComponent(d.name)}" class="dept-card">
            <div class="flex items-center justify-between">
              <span class="dept-code">${UI.esc(d.code || d.name.slice(0, 4))}</span>
              <span class="badge badge-neutral">${d.material_count} files</span>
            </div>
            <h4>${UI.esc(d.name)}</h4>
            <p class="text-sm text-muted">${UI.esc(d.description || 'Explore curated student resources.')}</p>
          </a>
        `).join('')}
      </div>
    `;

    const dyn = document.getElementById('home-dynamic');
    dyn.innerHTML = `
      <section class="section-tight">
        <div class="section-header">
          <div>
            <span class="section-eyebrow">Fresh Uploads</span>
            <h2 class="section-title">Recently Uploaded Materials</h2>
            <p class="section-desc">Approved notes, question banks, and study guides contributed by fellow students.</p>
          </div>
          <a href="#/explore?sort=latest" class="btn btn-outline">View All ${icon('arrowRight', 16)}</a>
        </div>
        ${recentHtml}
      </section>

      ${topDlHtml ? `
        <section class="section">
          <div class="section-header">
            <div>
              <span class="section-eyebrow">Student Favorites</span>
              <h2 class="section-title">Most Downloaded Materials</h2>
              <p class="section-desc">Top resources students rely on most during exam revision.</p>
            </div>
            <a href="#/explore?sort=downloads" class="btn btn-outline">Explore Top ${icon('arrowRight', 16)}</a>
          </div>
          ${topDlHtml}
        </section>
      ` : ''}

      ${subjectsHtml ? `
        <section class="section-tight">
          <div class="section-header">
            <div>
              <span class="section-eyebrow">Trending Courses</span>
              <h2 class="section-title">Popular Subjects</h2>
            </div>
            <a href="#/community?tab=subjects" class="btn btn-outline">Subject Collections ${icon('arrowRight', 16)}</a>
          </div>
          ${subjectsHtml}
        </section>
      ` : ''}

      <section class="section">
        <div class="section-header">
          <div>
            <span class="section-eyebrow">Academic Streams</span>
            <h2 class="section-title">Browse by Department</h2>
          </div>
          <a href="#/explore" class="btn btn-outline">All Filters ${icon('filter', 16)}</a>
        </div>
        ${deptsHtml}
      </section>

      <section class="section-tight">
        <div class="section-header">
          <div>
            <span class="section-eyebrow">Simple Workflow</span>
            <h2 class="section-title">How STUMAT Works</h2>
          </div>
        </div>
        <div class="grid-4">
          <div class="feature-card">
            <div class="feature-num">01</div>
            <h4>Create Your Account</h4>
            <p class="text-sm text-muted">Register with your college, branch, and year of study to unlock uploads and secure downloads.</p>
          </div>
          <div class="feature-card">
            <div class="feature-num">02</div>
            <h4>Search &amp; Filter Fast</h4>
            <p class="text-sm text-muted">Combine Subject, Branch, Year, Semester, Unit, and Material Type filters simultaneously.</p>
          </div>
          <div class="feature-card">
            <div class="feature-num">03</div>
            <h4>Share Study Notes</h4>
            <p class="text-sm text-muted">Upload PDF, DOC, DOCX, PPT, or PPTX files via our guided 3-section verification wizard.</p>
          </div>
          <div class="feature-card">
            <div class="feature-num">04</div>
            <h4>Publish Instantly</h4>
            <p class="text-sm text-muted">Uploaded materials go live immediately for fellow students. Moderators and reports keep the library clean.</p>
          </div>
        </div>
      </section>

      <section class="section">
        <div class="section-header">
          <div>
            <span class="section-eyebrow">Built For Students</span>
            <h2 class="section-title">Why Choose STUMAT</h2>
          </div>
        </div>
        <div class="grid-3">
          <div class="feature-card">
            <div class="stat-icon purple">${icon('shield', 22)}</div>
            <h4>Quality-Moderated Library</h4>
            <p class="text-sm text-muted">Uploaded documents are backed by ratings, helpful comments, and quick reporting so the library stays reliable.</p>
          </div>
          <div class="feature-card">
            <div class="stat-icon navy">${icon('lock', 22)}</div>
            <h4>Privacy &amp; Security First</h4>
            <p class="text-sm text-muted">Argon2id password hashing, HttpOnly sessions, private file access, and zero public exposure of student emails.</p>
          </div>
          <div class="feature-card">
            <div class="stat-icon green">${icon('zap', 22)}</div>
            <h4>Exam-Night Speed</h4>
            <p class="text-sm text-muted">Instant suggestions, unit-level filtering, inline PDF previews, bookmarks, and personalised recommendations.</p>
          </div>
        </div>
      </section>

      <section class="section-tight">
        <div class="cta-banner">
          <div>
            <h2>Have Great Notes or Question Papers?</h2>
            <p>Help thousands of students prepare with confidence. Upload your notes in under a minute and climb the contributor leaderboard.</p>
          </div>
          <div class="flex gap-3 flex-wrap">
            <a href="#/upload" class="btn btn-white btn-lg">${icon('upload', 18)} Upload Materials</a>
            <a href="#/community" class="btn btn-glass btn-lg">${icon('award', 18)} View Leaderboard</a>
          </div>
        </div>
      </section>

      <section class="section-tight">
        <div class="section-header" style="margin-bottom:18px;">
          <div>
            <span class="section-eyebrow">Establishers</span>
            <h2 class="section-title">Founded By</h2>
          </div>
          <a href="#/about" class="btn btn-sm btn-outline">About STUMAT ${icon('arrowRight', 15)}</a>
        </div>
        <div class="grid-2">
          <div class="card flex items-center gap-4">
            <div class="avatar avatar-lg" style="background:linear-gradient(135deg,#dc2626,#991b1b);">AG</div>
            <div style="min-width:0;">
              <span class="badge badge-purple" style="margin-bottom:6px;">Founder</span>
              <h4 style="font-size:1.12rem;">Aravind Gupta</h4>
              <a href="mailto:aravindguptaperumalla11@gmail.com" class="text-sm text-muted" style="word-break:break-all;">${icon('mail', 13)} aravindguptaperumalla11@gmail.com</a>
            </div>
          </div>
          <div class="card flex items-center gap-4">
            <div class="avatar avatar-lg" style="background:linear-gradient(135deg,#27272a,#b91c1c);">OA</div>
            <div style="min-width:0;">
              <span class="badge badge-navy" style="margin-bottom:6px;">Co-Founder</span>
              <h4 style="font-size:1.12rem;">Omkar Andavarapu</h4>
              <a href="mailto:andavarapuomkar@gmail.com" class="text-sm text-muted" style="word-break:break-all;">${icon('mail', 13)} andavarapuomkar@gmail.com</a>
            </div>
          </div>
        </div>
      </section>
    `;
    UI.bindBookmarkButtons(dyn);
  } catch (err) {
    document.getElementById('home-dynamic').innerHTML = UI.emptyState({
      iconName: 'alert', title: 'Unable to load homepage data', message: err.message,
    });
  }
};

Pages.infoPage = function (main, kind) {
  const pages = {
    about: {
      eyebrow: 'About STUMAT',
      title: 'Learn Together. Share Knowledge. Grow Together.',
      body: `
        <p class="text-muted" style="font-size:1.02rem;line-height:1.75;">
          <strong>STUMAT</strong> is a student-to-student educational material-sharing platform built to make exam preparation collaborative, organised, and stress-free across colleges and universities.
        </p>
        <div class="grid-3 mt-6">
          <div class="card"><h4>Our Mission</h4><p class="text-sm text-muted mt-2">"One Student Shares. Thousands of Students Learn." Great notes should never be locked inside a single chat group.</p></div>
          <div class="card"><h4>Open Across Colleges</h4><p class="text-sm text-muted mt-2">Students from any engineering, technology, or interdisciplinary college can contribute and discover unit-wise materials.</p></div>
          <div class="card"><h4>Peer Quality</h4><p class="text-sm text-muted mt-2">Moderator review, star ratings, helpful comments, and reporting keep the repository reliable and exam-focused.</p></div>
        </div>
        <div class="mt-6" style="padding-top:12px;">
          <span class="section-eyebrow">Establishers of STUMAT</span>
          <h2 style="font-size:1.45rem;font-weight:800;margin-bottom:16px;">Meet the Founders</h2>
          <div class="grid-2">
            <div class="card" style="border-color:rgba(239,68,68,0.32);">
              <div class="flex items-center gap-4">
                <div class="avatar avatar-lg" style="background:linear-gradient(135deg,#dc2626,#991b1b);">AG</div>
                <div style="min-width:0;">
                  <span class="badge badge-purple" style="margin-bottom:6px;">Founder</span>
                  <h3 style="font-size:1.2rem;">Aravind Gupta</h3>
                  <p class="text-xs text-muted mt-2">Establisher &amp; Founder, STUMAT</p>
                </div>
              </div>
              <div class="divider" style="margin:14px 0;"></div>
              <a href="mailto:aravindguptaperumalla11@gmail.com" class="flex items-center gap-2 text-sm font-semibold" style="color:var(--accent);word-break:break-all;">
                ${icon('mail', 16)} aravindguptaperumalla11@gmail.com
              </a>
            </div>
            <div class="card" style="border-color:rgba(239,68,68,0.26);">
              <div class="flex items-center gap-4">
                <div class="avatar avatar-lg" style="background:linear-gradient(135deg,#27272a,#b91c1c);">OA</div>
                <div style="min-width:0;">
                  <span class="badge badge-navy" style="margin-bottom:6px;">Co-Founder</span>
                  <h3 style="font-size:1.2rem;">Omkar Andavarapu</h3>
                  <p class="text-xs text-muted mt-2">Establisher &amp; Co-Founder, STUMAT</p>
                </div>
              </div>
              <div class="divider" style="margin:14px 0;"></div>
              <a href="mailto:andavarapuomkar@gmail.com" class="flex items-center gap-2 text-sm font-semibold" style="color:var(--accent);word-break:break-all;">
                ${icon('mail', 16)} andavarapuomkar@gmail.com
              </a>
            </div>
          </div>
        </div>
      `,
    },
    contact: {
      eyebrow: 'Contact & Support',
      title: 'We Are Here To Help',
      body: `
        <div class="grid-2 mt-4">
          <div class="card" style="border-color:rgba(239,68,68,0.32);">
            <span class="badge badge-purple" style="margin-bottom:10px;">Founder</span>
            <h4>Aravind Gupta</h4>
            <p class="text-sm text-muted mt-2">Reach out for general inquiries, institutional collaborations, or platform feedback.</p>
            <a href="mailto:aravindguptaperumalla11@gmail.com" class="flex items-center gap-2 mt-3 font-semibold text-sm" style="color:var(--accent);word-break:break-all;">${icon('mail', 16)} aravindguptaperumalla11@gmail.com</a>
          </div>
          <div class="card" style="border-color:rgba(239,68,68,0.26);">
            <span class="badge badge-navy" style="margin-bottom:10px;">Co-Founder</span>
            <h4>Omkar Andavarapu</h4>
            <p class="text-sm text-muted mt-2">Contact for community support, content moderation, or copyright/takedown requests.</p>
            <a href="mailto:andavarapuomkar@gmail.com" class="flex items-center gap-2 mt-3 font-semibold text-sm" style="color:var(--accent);word-break:break-all;">${icon('mail', 16)} andavarapuomkar@gmail.com</a>
          </div>
        </div>
      `,
    },
    privacy: {
      eyebrow: 'Privacy Policy',
      title: 'Your Privacy Matters',
      body: `
        <div class="card stack mt-4">
          <p class="text-sm text-muted"><strong>1. Email Privacy:</strong> Your email address is never displayed publicly on material cards, comments, leaderboards, or contributor pages.</p>
          <p class="text-sm text-muted"><strong>2. Secure Authentication:</strong> Passwords are hashed using Argon2id and never stored in plain text. Sessions use HttpOnly cookies with server-side expiration and revocation.</p>
          <p class="text-sm text-muted"><strong>3. Access Control:</strong> Only authenticated users can download or upload documents. Students can edit or delete only their own uploads, and only authorised administrators can review submissions.</p>
          <p class="text-sm text-muted"><strong>4. Supabase Readiness:</strong> For cloud deployment, complete PostgreSQL Row Level Security (RLS) and private Storage policies are provided in <code>supabase/schema.sql</code>.</p>
        </div>
      `,
    },
    terms: {
      eyebrow: 'Terms of Service',
      title: 'Community & Sharing Guidelines',
      body: `
        <div class="card stack mt-4">
          <p class="text-sm text-muted"><strong>1. Authorised Uploads Only:</strong> Only upload study materials you created yourself or have explicit permission to share. Do not upload pirated textbooks or copyrighted paid courseware.</p>
          <p class="text-sm text-muted"><strong>2. Academic Integrity:</strong> Use shared notes, past papers, and assignments as learning aids and exam revision guides.</p>
          <p class="text-sm text-muted"><strong>3. Respectful Community:</strong> Keep comments constructive and helpful. Spam, harassment, or misleading files will be removed by moderators.</p>
          <p class="text-sm text-muted"><strong>4. Moderation:</strong> Published materials can be reported by students and reviewed or removed by moderators if inappropriate or inaccurate.</p>
        </div>
      `,
    },
  };
  const cfg = pages[kind] || pages.about;
  main.innerHTML = `
    <div class="container section" style="max-width:960px;">
      <span class="section-eyebrow">${UI.esc(cfg.eyebrow)}</span>
      <h1 style="font-size:clamp(1.8rem,3.5vw,2.6rem);font-weight:800;margin-bottom:14px;">${UI.esc(cfg.title)}</h1>
      ${cfg.body}
      <div class="mt-6">
        <a href="#/explore" class="btn btn-primary">${icon('search', 16)} Explore Study Materials</a>
        <a href="#/" class="btn btn-outline ml-2" style="margin-left:8px;">Back to Home</a>
      </div>
    </div>
  `;
};
