window.Pages = window.Pages || {};

const GOOGLE_SVG = `<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"/><path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24z"/><path fill="#FBBC05" d="M5.27 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.98-3.09z"/><path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"/></svg>`;

Pages.login = function (main, params) {
  if (APP.user) {
    window.location.hash = '#/dashboard';
    return;
  }
  const oauthErr = params && params.get ? params.get('oauth_error') : '';
  const cbUrl = `${window.location.origin}/auth/callback`;
  const initialAlert = oauthErr === 'google_not_enabled'
    ? `<div class="alert alert-warning">${icon('alert', 16)}<div><strong>Google Sign-In is ready to activate:</strong> Enable Google under <em>Supabase Dashboard → Authentication → Providers → Google</em>, add your Google OAuth Client ID &amp; Secret, and add <code>${UI.esc(cbUrl)}</code> as an allowed Redirect URL.</div></div>`
    : oauthErr
      ? `<div class="alert alert-danger">${icon('alert', 16)}<span>${UI.esc(oauthErr)}</span></div>`
      : '';

  main.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card narrow">
        <div class="auth-head">
          <div class="brand-mark" style="margin:0 auto;">${icon('graduation', 22)}</div>
          <h1>Welcome Back</h1>
          <p>Sign in to upload, download, and bookmark study materials.</p>
        </div>
        <div id="login-alert">${initialAlert}</div>
        <a href="/api/auth/google" class="btn btn-outline btn-block btn-lg" style="margin-bottom:16px;background:var(--surface-elevated);">${GOOGLE_SVG}<span>Continue with Google</span></a>
        <div class="flex items-center gap-3 mb-4 text-xs text-muted">
          <span style="flex:1;height:1px;background:var(--border);"></span>
          <span>OR SIGN IN WITH EMAIL</span>
          <span style="flex:1;height:1px;background:var(--border);"></span>
        </div>
        <form id="login-form" class="stack" style="gap:14px;">
          <div class="form-group">
            <label class="form-label" for="login-email">Email Address</label>
            <input id="login-email" type="email" class="form-control" required placeholder="student@college.edu" autocomplete="email" />
          </div>
          <div class="form-group">
            <div class="flex justify-between items-center">
              <label class="form-label" for="login-password">Password</label>
              <a href="#/forgot-password" class="text-xs" style="color:var(--accent);font-weight:600;">Forgot password?</a>
            </div>
            <input id="login-password" type="password" class="form-control" required placeholder="Enter your password" autocomplete="current-password" />
          </div>
          <button type="submit" class="btn btn-primary btn-block btn-lg" id="login-submit">Sign In</button>
        </form>
        <p class="text-sm text-muted mt-4" style="text-align:center;">
          New to STUMAT? <a href="#/register" style="color:var(--accent);font-weight:600;">Create an account</a>
        </p>
      </div>
    </div>
  `;

  const form = main.querySelector('#login-form');
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = main.querySelector('#login-submit');
    const alertBox = main.querySelector('#login-alert');
    const emailVal = main.querySelector('#login-email').value.trim();
    alertBox.innerHTML = '';
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Signing in...';
    try {
      const res = await API.login({
        email: emailVal,
        password: main.querySelector('#login-password').value,
      });
      APP.user = res.user;
      APP.renderChrome();
      UI.toast(res.message, 'success');
      window.location.hash = '#/dashboard';
    } catch (err) {
      const isUnconfirmed = /email not confirmed/i.test(err.message || '');
      alertBox.innerHTML = `
        <div class="alert alert-danger" style="flex-direction:column;">
          <div class="flex items-center gap-2">${icon('alert', 16)}<span>${UI.esc(err.message)}</span></div>
          ${isUnconfirmed ? `<button type="button" class="btn btn-sm btn-outline mt-2" id="resend-confirm-btn">Resend Confirmation Email</button>` : ''}
        </div>
      `;
      const resendBtn = alertBox.querySelector('#resend-confirm-btn');
      if (resendBtn) {
        resendBtn.addEventListener('click', async () => {
          resendBtn.disabled = true;
          try {
            const rr = await API.resendVerification(emailVal);
            UI.toast(rr.message, 'success');
          } catch (re) {
            UI.toast(re.message, 'error');
          } finally { resendBtn.disabled = false; }
        });
      }
      btn.disabled = false;
      btn.textContent = 'Sign In';
    }
  });
};

Pages.register = async function (main) {
  if (APP.user) {
    window.location.hash = '#/dashboard';
    return;
  }
  const branches = window.ODB_CONFIG.branches;
  const years = window.ODB_CONFIG.years;
  let collegesList = [];
  try {
    const cat = await API.getCatalog();
    collegesList = (cat.colleges || []).map((c) => c.name);
  } catch (e) {}

  main.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card">
        <div class="auth-head">
          <div class="brand-mark" style="margin:0 auto;">${icon('graduation', 22)}</div>
          <h1>Create Student Account</h1>
          <p>Join students from colleges everywhere sharing verified study materials.</p>
        </div>
        <div id="reg-alert"></div>
        <a href="/api/auth/google" class="btn btn-outline btn-block btn-lg" style="margin-bottom:16px;background:var(--surface-elevated);">${GOOGLE_SVG}<span>Sign up with Google</span></a>
        <div class="flex items-center gap-3 mb-4 text-xs text-muted">
          <span style="flex:1;height:1px;background:var(--border);"></span>
          <span>OR REGISTER WITH EMAIL</span>
          <span style="flex:1;height:1px;background:var(--border);"></span>
        </div>
        <form id="reg-form" class="form-grid">
          <div class="form-group full">
            <label class="form-label" for="reg-name">Full Name <span class="req">*</span></label>
            <input id="reg-name" class="form-control" required placeholder="e.g. Aarav Sharma" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="reg-email">Email Address <span class="req">*</span></label>
            <input id="reg-email" type="email" class="form-control" required placeholder="student@college.edu" autocomplete="email" />
          </div>
          <div class="form-group">
            <label class="form-label" for="reg-pass">Password <span class="req">*</span></label>
            <input id="reg-pass" type="password" class="form-control" required minlength="8" placeholder="Min. 8 characters" autocomplete="new-password" />
          </div>
          <div class="form-group">
            <label class="form-label" for="reg-confirm">Confirm Password <span class="req">*</span></label>
            <input id="reg-confirm" type="password" class="form-control" required minlength="8" placeholder="Repeat password" autocomplete="new-password" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="reg-college">College / University Name <span class="req">*</span></label>
            <input id="reg-college" class="form-control" list="colleges-datalist" required placeholder="Enter or pick your college" />
            <datalist id="colleges-datalist">${collegesList.map((c) => `<option value="${UI.esc(c)}"></option>`).join('')}</datalist>
          </div>
          <div class="form-group">
            <label class="form-label" for="reg-branch">Branch / Department <span class="req">*</span></label>
            <select id="reg-branch" class="form-control" required>
              ${branches.map((b) => `<option value="${UI.esc(b)}">${UI.esc(b)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label" for="reg-year">Year of Study <span class="req">*</span></label>
            <select id="reg-year" class="form-control" required>
              ${years.map((y) => `<option value="${UI.esc(y)}">${UI.esc(y)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group full">
            <button type="submit" class="btn btn-primary btn-block btn-lg" id="reg-submit">Create Account</button>
          </div>
        </form>
        <p class="text-sm text-muted mt-4" style="text-align:center;">
          Already registered? <a href="#/login" style="color:var(--accent);font-weight:600;">Sign in here</a>
        </p>
      </div>
    </div>
  `;

  main.querySelector('#reg-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = main.querySelector('#reg-submit');
    const alertBox = main.querySelector('#reg-alert');
    alertBox.innerHTML = '';

    const payload = {
      full_name: main.querySelector('#reg-name').value.trim(),
      email: main.querySelector('#reg-email').value.trim(),
      password: main.querySelector('#reg-pass').value,
      confirm_password: main.querySelector('#reg-confirm').value,
      college_name: main.querySelector('#reg-college').value.trim(),
      branch: main.querySelector('#reg-branch').value,
      year_of_study: main.querySelector('#reg-year').value,
    };
    if (payload.password !== payload.confirm_password) {
      alertBox.innerHTML = `<div class="alert alert-danger">${icon('alert', 16)}<span>Passwords do not match.</span></div>`;
      return;
    }
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Creating account...';
    try {
      const res = await API.register(payload);
      APP.user = res.user;
      APP.renderChrome();
      UI.toast('Account created successfully!', 'success');
      if (res.dev_verification_link) {
        UI.openModal({
          title: 'Verify Your Email Address',
          bodyHtml: `
            <div class="alert alert-info">
              ${icon('mail', 18)}
              <div>
                <strong>Local Development Mode:</strong> SMTP is not configured in <code>.env</code>, so we displayed your verification link here directly.
              </div>
            </div>
            <p class="text-sm text-muted">Click below to verify your account email right away, or continue to your dashboard.</p>
          `,
          footerHtml: `
            <a href="#/dashboard" class="btn btn-outline" data-close-modal>Go to Dashboard</a>
            <a href="${UI.esc(res.dev_verification_link)}" class="btn btn-primary" data-close-modal>${icon('checkCircle', 16)} Verify Email Now</a>
          `,
        });
      } else {
        window.location.hash = '#/dashboard';
      }
    } catch (err) {
      alertBox.innerHTML = `<div class="alert alert-danger">${icon('alert', 16)}<span>${UI.esc(err.message)}</span></div>`;
      btn.disabled = false;
      btn.textContent = 'Create Account';
    }
  });
};

Pages.verifyEmail = async function (main, params) {
  const token = params.get('token') || '';
  main.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card narrow" style="text-align:center;">
        <div class="empty-icon">${icon('mail', 28)}</div>
        <h1>Email Verification</h1>
        <div id="verify-status" class="mt-4"><span class="text-muted">Verifying your email address...</span></div>
      </div>
    </div>
  `;
  const box = main.querySelector('#verify-status');
  if (!token) {
    box.innerHTML = `<div class="alert alert-warning">Missing verification token.</div><a href="#/profile" class="btn btn-primary mt-2">Go to Profile</a>`;
    return;
  }
  try {
    const res = await API.verifyEmail(token);
    if (res.user) {
      APP.user = res.user;
      APP.renderChrome();
    }
    box.innerHTML = `
      <div class="alert alert-success" style="justify-content:center;">${icon('checkCircle', 18)}<span>${UI.esc(res.message)}</span></div>
      <a href="#/dashboard" class="btn btn-primary mt-2">Go to Dashboard</a>
    `;
  } catch (err) {
    box.innerHTML = `
      <div class="alert alert-danger" style="justify-content:center;">${icon('xCircle', 18)}<span>${UI.esc(err.message)}</span></div>
      <a href="#/profile" class="btn btn-outline mt-2">Go to Profile</a>
    `;
  }
};

Pages.forgotPassword = function (main) {
  main.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card narrow">
        <div class="auth-head">
          <div class="brand-mark" style="margin:0 auto;">${icon('lock', 22)}</div>
          <h1>Forgot Password</h1>
          <p>Enter your registered email and we will generate a password reset link.</p>
        </div>
        <div id="fp-alert"></div>
        <form id="fp-form" class="stack">
          <div class="form-group">
            <label class="form-label" for="fp-email">Email Address</label>
            <input id="fp-email" type="email" class="form-control" required placeholder="student@college.edu" />
          </div>
          <button type="submit" class="btn btn-primary btn-block btn-lg" id="fp-btn">Send Reset Link</button>
        </form>
        <p class="text-sm text-muted mt-4" style="text-align:center;">
          Remembered your password? <a href="#/login" style="color:var(--accent);font-weight:600;">Back to Login</a>
        </p>
      </div>
    </div>
  `;
  main.querySelector('#fp-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = main.querySelector('#fp-btn');
    const alertBox = main.querySelector('#fp-alert');
    btn.disabled = true;
    try {
      const res = await API.forgotPassword(main.querySelector('#fp-email').value.trim());
      alertBox.innerHTML = `
        <div class="alert alert-success">
          ${icon('checkCircle', 18)}
          <div>
            ${UI.esc(res.message)}
            ${res.dev_reset_link ? `<div class="mt-2"><a class="btn btn-sm btn-primary" href="${UI.esc(res.dev_reset_link)}">Open Dev Reset Link</a></div>` : ''}
          </div>
        </div>
      `;
    } catch (err) {
      alertBox.innerHTML = `<div class="alert alert-danger">${icon('alert', 16)}<span>${UI.esc(err.message)}</span></div>`;
    } finally {
      btn.disabled = false;
    }
  });
};

Pages.resetPassword = function (main, params) {
  const token = params.get('token') || '';
  main.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card narrow">
        <div class="auth-head">
          <div class="brand-mark" style="margin:0 auto;">${icon('lock', 22)}</div>
          <h1>Set New Password</h1>
          <p>Choose a strong password of at least 8 characters.</p>
        </div>
        <div id="rp-alert"></div>
        <form id="rp-form" class="stack">
          <div class="form-group">
            <label class="form-label" for="rp-pass">New Password</label>
            <input id="rp-pass" type="password" class="form-control" required minlength="8" />
          </div>
          <div class="form-group">
            <label class="form-label" for="rp-confirm">Confirm New Password</label>
            <input id="rp-confirm" type="password" class="form-control" required minlength="8" />
          </div>
          <button type="submit" class="btn btn-primary btn-block btn-lg">Update Password</button>
        </form>
      </div>
    </div>
  `;
  main.querySelector('#rp-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const alertBox = main.querySelector('#rp-alert');
    try {
      const res = await API.resetPassword({
        token,
        password: main.querySelector('#rp-pass').value,
        confirm_password: main.querySelector('#rp-confirm').value,
      });
      UI.toast(res.message, 'success');
      window.location.hash = '#/login';
    } catch (err) {
      alertBox.innerHTML = `<div class="alert alert-danger">${icon('alert', 16)}<span>${UI.esc(err.message)}</span></div>`;
    }
  });
};
