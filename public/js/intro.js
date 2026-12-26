/**
 * STUMAT — Creative Red & Black Title Launch (Visual-Only, Auto-Plays Immediately)
 * Plays smoothly when the website opens and fades out automatically into the app.
 */
(function () {
  const LAUNCH_DURATION_MS = 2900;
  let closeTimer = null;

  function buildTitleChars() {
    const first = 'STU';
    const second = 'MAT';
    let idx = 0;
    const renderWord = (word, isRed) =>
      word.split('').map((ch) => {
        const i = idx++;
        return `<span class="intro-char ${isRed ? 'is-red' : ''}" style="--i:${i};">${UI.esc(ch)}</span>`;
      }).join('');
    return renderWord(first, false) + renderWord(second, true);
  }

  function buildEmbers(count = 24) {
    let html = '';
    for (let i = 0; i < count; i++) {
      const left = (Math.random() * 100).toFixed(1);
      const delay = (Math.random() * 1.1).toFixed(2);
      const dur = (2.0 + Math.random() * 1.6).toFixed(2);
      const drift = (Math.random() * 80 - 40).toFixed(0);
      const size = (2 + Math.random() * 4).toFixed(1);
      html += `<span class="intro-ember" style="left:${left}%;width:${size}px;height:${size}px;--delay:${delay}s;--dur:${dur}s;--drift:${drift}px;"></span>`;
    }
    return html;
  }

  function dismiss(overlay) {
    if (!overlay || overlay.classList.contains('is-exiting')) return;
    clearTimeout(closeTimer);
    overlay.classList.add('is-exiting');
    document.body.classList.remove('intro-locked');
    setTimeout(() => {
      overlay.classList.add('is-hidden');
      overlay.classList.remove('is-playing', 'is-exiting');
      overlay.innerHTML = '';
    }, 680);
  }

  function launch(force = false) {
    const overlay = document.getElementById('intro-overlay');
    if (!overlay) return;
    if (!force && window.__ODB_INTRO_DONE) return;
    window.__ODB_INTRO_DONE = true;

    document.body.classList.add('intro-locked');
    overlay.style.setProperty('--intro-ms', `${LAUNCH_DURATION_MS}ms`);

    overlay.innerHTML = `
      <div class="intro-grid-bg"></div>
      <div class="intro-vignette"></div>
      <div class="intro-embers">${buildEmbers(26)}</div>
      <div class="intro-slash top"></div>
      <div class="intro-slash bottom"></div>

      <div class="intro-stage">
        <div class="intro-emblem">${icon('graduation', 40)}</div>
        <div class="intro-kicker">Learn Together · Share Knowledge · Grow Together</div>
        <div class="intro-title" aria-label="STUMAT" style="letter-spacing:0.12em;">${buildTitleChars()}</div>
        <div class="intro-tagline">One Student Shares. Thousands of Students Learn.</div>
        <div class="intro-progress-track"><div class="intro-progress-fill"></div></div>
      </div>

      <button type="button" class="intro-skip-btn" id="intro-skip-btn">Skip Intro &rarr;</button>
    `;

    overlay.classList.remove('is-hidden', 'is-exiting', 'is-ready');
    // Force reflow so animations restart cleanly on replay
    void overlay.offsetWidth;
    overlay.classList.add('is-playing');

    overlay.querySelector('#intro-skip-btn').addEventListener('click', () => dismiss(overlay));
    clearTimeout(closeTimer);
    closeTimer = setTimeout(() => dismiss(overlay), LAUNCH_DURATION_MS);
  }

  window.IntroLaunch = {
    start: () => launch(false),
    replay: () => launch(true),
  };
})();
