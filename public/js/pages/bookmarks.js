window.Pages = window.Pages || {};

Pages.bookmarks = async function (main) {
  if (!APP.requireLogin()) return;

  async function render() {
    main.innerHTML = UI.workspaceShell('bookmarks', UI.skeletonCards(3));
    try {
      const data = await API.getBookmarks();
      const content = `
        <div class="page-header">
          <div>
            <h1>Saved Bookmarks</h1>
            <p>Quickly revisit and download the study materials you saved for exams.</p>
          </div>
          <a href="#/explore" class="btn btn-outline">${icon('search', 16)} Explore More</a>
        </div>
        ${data.items.length ? `
          <div class="grid-3">
            ${data.items.map((m) => `
              <div>
                ${UI.renderMaterialCard(m, { showBookmark: false })}
                <div class="flex gap-2 mt-2">
                  <a href="${UI.esc(m.download_url)}" class="btn btn-sm btn-primary" style="flex:1;">${icon('download', 14)} Download</a>
                </div>
              </div>
            `).join('')}
          </div>
        ` : UI.emptyState({
          iconName: 'bookmark',
          title: 'No bookmarked materials yet',
          message: 'Tap the bookmark icon on any material card to keep it handy here.',
          actionHtml: '<a href="#/explore" class="btn btn-primary">Browse Study Materials</a>',
        })}
      `;
      main.innerHTML = UI.workspaceShell('bookmarks', content);
      main.querySelectorAll('[data-rm-bm]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            const res = await API.removeBookmark(btn.dataset.rmBm);
            UI.toast(res.message, 'success');
            render();
          } catch (err) { UI.toast(err.message, 'error'); }
        });
      });
    } catch (err) {
      main.innerHTML = UI.workspaceShell('bookmarks', UI.emptyState({ iconName: 'alert', title: 'Could not load bookmarks', message: err.message }));
    }
  }

  await render();
};
