/* The explainer videos (quality/guides/). A button with data-guide opens its video in the page's one player, from where
   the person stopped. The video is asked for only then, so nobody's data is used before the tap. While it plays, and when
   it stops, the server is told where the person is: far enough counts as watched. The card's ✕ is here too. */
(function () {
  if (window.QAGuides) return;   // the filters (live-filter.js) run a page's scripts again
  window.QAGuides = true;
  const EVERY = 15;   // seconds of watching between two notes to the server
  let now = null;     // the button whose video is open
  let told = 0;       // the second the server knows

  const dialog = () => document.getElementById('guideDlg');
  const film = () => dialog().querySelector('video');

  function post(url, fields) {
    const token = document.querySelector('[name=csrfmiddlewaretoken]');
    // keepalive: it arrives even if the person leaves the page at once
    return fetch(url, { method: 'POST', body: new URLSearchParams(fields), credentials: 'same-origin', keepalive: true,
                        headers: { 'X-CSRFToken': token ? token.value : '', 'X-Requested-With': 'fetch' } });
  }

  function watched(url) {
    const card = document.getElementById('guideCard');
    if (card && card.querySelector('[data-seen="' + url + '"]')) card.remove();
    document.querySelectorAll('[data-seen="' + url + '"]').forEach((button) => {
      const box = button.closest('.guide-hero') || button, state = box.querySelector('[data-guide-state]');
      if (state) state.innerHTML = '<span class="badge g-good">✓ اتفرجت</span>';
    });
  }

  async function tell() {
    const at = Math.floor(film().currentTime);
    if (!now || !at || at === told) return;
    told = at;
    const button = now;
    // opened again on this page, from any of its buttons: from here
    document.querySelectorAll('[data-seen="' + button.dataset.seen + '"]').forEach((b) => { b.dataset.at = at; });
    try {
      const res = await post(button.dataset.seen, { at });
      if (res.ok && !res.redirected && (await res.json()).done) watched(button.dataset.seen);
    } catch (e) { /* no connection: the next note tells it */ }
  }

  function play(button) {
    const video = film(), from = Number(button.dataset.at) || 0;
    now = button;
    told = from;
    document.getElementById('guideTitle').textContent = button.dataset.title;
    video.src = button.dataset.guide;
    // almost at its end: from the start
    video.addEventListener('loadedmetadata', () => { if (from < video.duration - 3) video.currentTime = from; }, { once: true });
    dialog().showModal();
    video.play().catch(() => {});   // the browser wants a tap on ▶ itself
  }

  document.addEventListener('click', (e) => {
    const button = e.target.closest('[data-guide], [data-guide-close], [data-guide-hide]');
    if (e.target.id === 'guideDlg' || (button && 'guideClose' in button.dataset)) dialog().close();
    else if (button && button.dataset.guide) play(button);
    else if (button) {
      document.getElementById('guideCard').remove();
      post(button.dataset.guideHide, {}).catch(() => {});
      window.QAToast('هتلاقيه في أي وقت: اضغط على اسمك، وبعدين «فيديوهات الشرح».', 'success');
    }
  });

  // these don't bubble, so they are caught on their way down
  document.addEventListener('timeupdate', (e) => { if (now && e.target === film() && Math.abs(e.target.currentTime - told) >= EVERY) tell(); }, true);
  ['pause', 'ended'].forEach((name) => document.addEventListener(name, (e) => { if (now && e.target === film()) tell(); }, true));
  document.addEventListener('close', (e) => {
    if (e.target.id !== 'guideDlg' || !now) return;
    tell();
    now = null;
    film().pause();
    film().removeAttribute('src');   // stops the download
    film().load();
  }, true);
  addEventListener('pagehide', () => { if (now) tell(); });
})();
