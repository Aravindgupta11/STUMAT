/**
 * Client-side Hash Router & App Chrome — STUMAT
 */
window.APP = {
  user: null,
  currentRoute: 'home',

  requireLogin() {
    if (!this.user) {
      UI.toast('Please sign in to access this page.', 'info');
      window.location.hash = '#/login';
      return false;
    }
    return true;
  },

  async logout() {
    try { await API.logout(); } catch (e) {}
    this.user = null;
    this.renderChrome();
    UI.toast('Logged out successfully.', 'info');
    window.location.hash = '#/';
  },

  renderChrome() {
    const nav = document.getElementById('top-nav');
    const drawer = document.getElementById('mobile-drawer');
    const footer = document.getElementById('app-footer');
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    const user = this.user;
    const r = this.currentRoute;
    const unread = user ? Number(user.unread_notifications || 0) : 0;

    nav.innerHTML = `
      <div class="nav-inner">
        <a href="#/" class="brand" aria-label="STUMAT Home">
          <span class="brand-mark">${icon('graduation', 20)}</span>
          <span class="brand-text">
            STU<span>MAT</span>
            <span class="brand-sub">Student Material Hub</span>
          </span>
        </a>

        <nav class="nav-links" aria-label="Main navigation">
          <a href="#/" class="nav-link ${r === 'home' ? 'active' : ''}">Home</a>
          <a href="#/explore" class="nav-link ${r === 'explore' ? 'active' : ''}">Explore Materials</a>
          <a href="#/upload" class="nav-link ${r === 'upload' ? 'active' : ''}">Upload Materials</a>
          <a href="#/community" class="nav-link ${r === 'community' ? 'active' : ''}">Community</a>
          <a href="#/about" class="nav-link ${r === 'about' ? 'active' : ''}">About Us</a>
        </nav>

        <div class="nav-actions">
          <button class="search-trigger" id="nav-search-btn" title="Quick Search (Ctrl+K)">
            ${icon('search', 15)}
            <span class="search-label">Search...</span>
            <span class="kbd">Ctrl K</span>
          </button>
          <button class="icon-btn" id="nav-intro-btn" title="Replay STUMAT Title Launch" aria-label="Replay intro">
            ${icon('zap', 17)}
          </button>
          <button class="icon-btn" id="nav-theme-btn" title="Toggle light/dark mode" aria-label="Toggle theme">
            <span data-theme-icon>${icon(isDark ? 'sun' : 'moon', 18)}</span>
          </button>
          ${user ? `
            <a href="#/notifications" class="icon-btn" title="Notifications" aria-label="Notifications">
              ${icon('bell', 18)}
              ${unread > 0 ? `<span class="badge-dot">${unread > 99 ? '99+' : unread}</span>` : ''}
            </a>
            ${user.is_admin ? `<a href="#/admin" class="btn btn-sm btn-outline" style="border-color:var(--accent);color:var(--accent);">${icon('shield', 14)} Admin</a>` : ''}
            <a href="#/dashboard" class="nav-user-btn">
              <span class="avatar avatar-sm" style="background:${UI.esc(user.avatar_color || '#dc2626')};">${UI.esc(UI.initials(user.full_name))}</span>
              <span class="nav-user-name">${UI.esc(user.full_name.split(' ')[0])}</span>
            </a>
          ` : `
            <a href="#/login" class="btn btn-sm btn-ghost">Login</a>
            <a href="#/register" class="btn btn-sm btn-primary">Register</a>
          `}
          <button class="icon-btn mobile-toggle" id="nav-menu-btn" aria-label="Open menu">${icon('menu', 20)}</button>
        </div>
      </div>
    `;

    // Mobile drawer
    drawer.innerHTML = `
      <div class="flex justify-between items-center mb-2">
        <strong style="font-family:var(--font-display);">STU<span style="color:var(--accent);">MAT</span></strong>
        <button class="icon-btn" id="drawer-close-btn">${icon('x', 18)}</button>
      </div>
      <div class="mobile-nav-list">
        <a href="#/" class="mobile-nav-item ${r === 'home' ? 'active' : ''}">${icon('home', 18)} Home</a>
        <a href="#/explore" class="mobile-nav-item ${r === 'explore' ? 'active' : ''}">${icon('search', 18)} Explore Materials</a>
        <a href="#/upload" class="mobile-nav-item ${r === 'upload' ? 'active' : ''}">${icon('upload', 18)} Upload Materials</a>
        <a href="#/community" class="mobile-nav-item ${r === 'community' ? 'active' : ''}">${icon('award', 18)} Community</a>
        <a href="#/about" class="mobile-nav-item ${r === 'about' ? 'active' : ''}">${icon('info', 18)} About Us</a>
        ${user ? `
          <div class="divider" style="margin:8px 0;"></div>
          <a href="#/dashboard" class="mobile-nav-item ${r === 'dashboard' ? 'active' : ''}">${icon('grid', 18)} Dashboard</a>
          <a href="#/my-uploads" class="mobile-nav-item ${r === 'my-uploads' ? 'active' : ''}">${icon('folder', 18)} My Uploads</a>
          <a href="#/bookmarks" class="mobile-nav-item ${r === 'bookmarks' ? 'active' : ''}">${icon('bookmark', 18)} Bookmarks</a>
          <a href="#/notifications" class="mobile-nav-item ${r === 'notifications' ? 'active' : ''}">${icon('bell', 18)} Notifications ${unread > 0 ? `<span class="badge badge-danger">${unread}</span>` : ''}</a>
          <a href="#/profile" class="mobile-nav-item ${r === 'profile' ? 'active' : ''}">${icon('user', 18)} My Profile</a>
          ${user.is_admin ? `<a href="#/admin" class="mobile-nav-item ${r === 'admin' ? 'active' : ''}">${icon('shield', 18)} Admin Dashboard</a>` : ''}
          <button class="mobile-nav-item" style="border:none;background:none;width:100%;text-align:left;color:var(--danger);cursor:pointer;" data-action="logout">${icon('logout', 18)} Logout</button>
        ` : `
          <div class="divider" style="margin:8px 0;"></div>
          <a href="#/login" class="btn btn-outline btn-block">Login</a>
          <a href="#/register" class="btn btn-primary btn-block mt-2">Register</a>
        `}
      </div>
    `;

    // Footer
    footer.innerHTML = `
      <div class="container">
        <div class="footer-grid">
          <div>
            <div class="brand" style="color:#fff;margin-bottom:12px;">
              <span class="brand-mark">${icon('graduation', 20)}</span>
              <span>STU<span style="color:#ef4444;">MAT</span></span>
            </div>
            <p class="text-sm" style="color:#94a3b8;max-width:320px;">Learn Together. Share Knowledge. Grow Together.<br/>"One Student Shares. Thousands of Students Learn."</p>
          </div>
          <div>
            <h4>Platform</h4>
            <div class="footer-links">
              <a href="#/explore">Explore Materials</a>
              <a href="#/explore?collection=exam_prep">Exam Prep Hub</a>
              <a href="#/upload">Upload Materials</a>
              <a href="#/community">Contributor Leaderboard</a>
            </div>
          </div>
          <div>
            <h4>Account</h4>
            <div class="footer-links">
              <a href="#/dashboard">Student Dashboard</a>
              <a href="#/my-uploads">My Uploads</a>
              <a href="#/bookmarks">Bookmarks</a>
              <a href="#/register">Create Account</a>
            </div>
          </div>
          <div>
            <h4>Information</h4>
            <div class="footer-links">
              <a href="#/about">About Us</a>
              <a href="#/contact">Contact</a>
              <a href="#/privacy">Privacy Policy</a>
              <a href="#/terms">Terms of Service</a>
            </div>
          </div>
        </div>
        <div class="footer-bottom">
          <span>&copy; ${new Date().getFullYear()} STUMAT. Founded by <strong>Aravind Gupta</strong> &amp; Co-Founded by <strong>Omkar Andavarapu</strong>.</span>
          <span>Secure · Moderated · Privacy-First</span>
        </div>
      </div>
    `;

    // Bind chrome controls
    const themeBtn = document.getElementById('nav-theme-btn');
    if (themeBtn) themeBtn.addEventListener('click', UI.toggleTheme);
    const introBtn = document.getElementById('nav-intro-btn');
    if (introBtn) introBtn.addEventListener('click', () => window.IntroLaunch && window.IntroLaunch.replay());
    const searchBtn = document.getElementById('nav-search-btn');
    if (searchBtn) searchBtn.addEventListener('click', UI.openGlobalSearch);

    const backdrop = document.getElementById('mobile-backdrop');
    const closeDrawer = () => {
      drawer.classList.add('hidden');
      backdrop.classList.add('hidden');
      drawer.setAttribute('aria-hidden', 'true');
    };
    const menuBtn = document.getElementById('nav-menu-btn');
    if (menuBtn) menuBtn.addEventListener('click', () => {
      drawer.classList.remove('hidden');
      backdrop.classList.remove('hidden');
      drawer.setAttribute('aria-hidden', 'false');
    });
    const drawerClose = document.getElementById('drawer-close-btn');
    if (drawerClose) drawerClose.addEventListener('click', closeDrawer);
    backdrop.onclick = closeDrawer;
    drawer.querySelectorAll('a').forEach((a) => a.addEventListener('click', closeDrawer));
  },

  async route() {
    const rawHash = window.location.hash || '#/';
    const stripped = rawHash.replace(/^#/, '') || '/';
    const [pathPart, queryPart] = stripped.split('?');
    const path = pathPart.startsWith('/') ? pathPart : '/' + pathPart;
    const params = new URLSearchParams(queryPart || '');
    const main = document.getElementById('app-main');

    // Route matching
    if (path === '/' || path === '/home') {
      this.currentRoute = 'home'; this.renderChrome(); return Pages.home(main);
    }
    if (path === '/explore') {
      this.currentRoute = 'explore'; this.renderChrome(); return Pages.explore(main, params);
    }
    if (path.startsWith('/material/')) {
      const id = decodeURIComponent(path.slice('/material/'.length));
      this.currentRoute = 'explore'; this.renderChrome(); return Pages.detail(main, params, id);
    }
    if (path === '/login') {
      this.currentRoute = 'login'; this.renderChrome(); return Pages.login(main, params);
    }
    if (path === '/register') {
      this.currentRoute = 'register'; this.renderChrome(); return Pages.register(main);
    }
    if (path === '/verify-email') {
      this.currentRoute = 'verify'; this.renderChrome(); return Pages.verifyEmail(main, params);
    }
    if (path === '/forgot-password') {
      this.currentRoute = 'forgot'; this.renderChrome(); return Pages.forgotPassword(main);
    }
    if (path === '/reset-password') {
      this.currentRoute = 'reset'; this.renderChrome(); return Pages.resetPassword(main, params);
    }
    if (path === '/dashboard') {
      this.currentRoute = 'dashboard'; this.renderChrome(); return Pages.dashboard(main);
    }
    if (path === '/upload') {
      this.currentRoute = 'upload'; this.renderChrome(); return Pages.upload(main);
    }
    if (path === '/my-uploads') {
      this.currentRoute = 'my-uploads'; this.renderChrome(); return Pages.myUploads(main);
    }
    if (path === '/bookmarks') {
      this.currentRoute = 'bookmarks'; this.renderChrome(); return Pages.bookmarks(main);
    }
    if (path === '/community') {
      this.currentRoute = 'community'; this.renderChrome(); return Pages.community(main, params);
    }
    if (path === '/notifications') {
      this.currentRoute = 'notifications'; this.renderChrome(); return Pages.notifications(main);
    }
    if (path === '/profile') {
      this.currentRoute = 'profile'; this.renderChrome(); return Pages.profile(main);
    }
    if (path === '/admin') {
      this.currentRoute = 'admin'; this.renderChrome(); return Pages.admin(main, params);
    }
    if (['/about', '/contact', '/privacy', '/terms'].includes(path)) {
      this.currentRoute = path.slice(1); this.renderChrome(); return Pages.infoPage(main, path.slice(1));
    }

    this.currentRoute = 'home';
    this.renderChrome();
    return Pages.home(main);
  },

  async init() {
    // Global delegated logout handler
    document.addEventListener('click', (e) => {
      const lo = e.target.closest('[data-action="logout"]');
      if (lo) { e.preventDefault(); this.logout(); }
    });
    // Keyboard shortcut Ctrl/Cmd + K for global search
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        UI.openGlobalSearch();
      }
    });
    window.addEventListener('hashchange', () => {
      window.scrollTo({ top: 0 });
      this.route();
    });

    try {
      const me = await API.me();
      this.user = me.user || null;
    } catch (e) {
      this.user = null;
    }
    await this.route();
    if (window.IntroLaunch) window.IntroLaunch.start();
  },
};

document.addEventListener('DOMContentLoaded', () => APP.init());
