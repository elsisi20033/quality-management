/* «لاست المنتجات» (quality/stockouts/):
   - the timers: every [data-since] (seconds since 1970) shows how long ago that was, going up every second
   - each bar on top of the page ([data-bar] in _top_bars.html: this one and the one of «توقف العمل») is asked for again every data-seconds, and at once when the person comes back
     to the page or a phone notification arrives. Unlike the other lists of live.js it shows by itself: who is on the
     phone with a customer has to see it without pressing anything
   - «إخفاء» makes the bar one thin line for this person. The cookie (its name is in data-bar) says what they hid, so the server
     (stockouts/bar.py) draws the next page the same way, and shows the bar again when something new comes
   - in the form, «لآخر اليوم» says when the chosen branch closes, and hides for a branch that works 24 hours
   - the search over the products in each form
   - the form of what was out before: the page opens on what is wrong in it */
(function () {
  const lost = document.querySelector('[data-out-lost]');
  const two = (number) => String(number).padStart(2, '0');

  function tick() {
    document.querySelectorAll('[data-since]').forEach((timer) => {
      const seconds = Math.max(0, Math.floor(Date.now() / 1000) - Number(timer.dataset.since));
      timer.textContent = Math.floor(seconds / 3600) + ':' + two(Math.floor(seconds / 60) % 60) + ':' + two(seconds % 60);
    });
  }

  const WEEK = 7 * 24 * 3600;
  function startBar(bar) {
    let shown = null;    // the bar's HTML as the server last sent it
    let asking = false;
    let pressed = 0;     // times «إخفاء» / «إظهار» was pressed: an answer asked for before the press is old
    async function refresh() {
      if (asking || document.visibilityState !== 'visible') return;
      asking = true;
      const before = pressed;
      try {
        const res = await fetch(bar.dataset.url, { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Requested-With': 'fetch' } });
        if (!res.ok || res.redirected) throw new Error('no bar');
        const now = (await res.text()).trim();
        if (now !== shown && before === pressed) { bar.innerHTML = now; shown = now; tick(); }
        lost.hidden = true;
      } catch (e) {
        lost.hidden = false;   // what the bar says may be old: the person must know
      }
      asking = false;
    }

    function hide(section, hidden) {
      pressed += 1;
      document.cookie = bar.dataset.bar + '=' + (hidden ? section.dataset.outKey : '') + ';path=/;SameSite=Lax;max-age=' + (hidden ? WEEK : 0);
      section.classList.toggle('is-hidden', hidden);
      section.querySelector(hidden ? '[data-out-show]' : '[data-out-hide]').focus();
    }

    bar.addEventListener('click', (e) => {
      const button = e.target.closest('[data-out-hide],[data-out-show]');
      if (button) hide(button.closest('.out-bar'), 'outHide' in button.dataset);
    });
    setInterval(refresh, Number(bar.dataset.seconds) * 1000);
    refresh();   // the page may have been kept for a while before it was opened
    document.addEventListener('visibilitychange', refresh);
    addEventListener('pageshow', (e) => { if (e.persisted) refresh(); });
    addEventListener('online', refresh);
    if (navigator.serviceWorker) navigator.serviceWorker.addEventListener('message', (e) => { if (e.data && e.data.type === 'news') refresh(); });
  }
  document.querySelectorAll('[data-bar]').forEach(startBar);
  tick();
  setInterval(tick, 1000);

  const branch = document.getElementById('outBranch');
  const closes = document.querySelector('[data-out-closes]');
  function showClosing() {
    const time = branch.selectedOptions[0].dataset.closes || '';
    const chip = closes.closest('.chip-chk');
    closes.textContent = time;
    // before a branch is chosen it stays, so the person knows it is there
    chip.hidden = Boolean(branch.value) && !time;
    if (chip.hidden && chip.querySelector('input').checked) document.querySelector('[name=ends]').checked = true;
  }
  if (branch && closes) { branch.addEventListener('change', showClosing); showClosing(); }

  document.querySelectorAll('[data-out-products]').forEach((pick) => {
    const search = pick.querySelector('[data-out-search]');
    search.addEventListener('input', () => {
      const words = search.value.trim().split(/\s+/);
      pick.querySelectorAll('.chip-chk').forEach((chip) => {
        chip.hidden = !chip.querySelector('input').checked && !words.every((word) => chip.textContent.includes(word));
      });
      // a group with nothing found goes with its name
      pick.querySelectorAll('.out-group').forEach((group) => { group.hidden = !group.querySelector('.chip-chk:not([hidden])'); });
    });
  });

  // «سجّل لاست حصل قبل كده» came back with something wrong: it is far down the page, so open the page on it
  const wrong = document.querySelector('.out-past .field-err');
  if (wrong) wrong.scrollIntoView({ block: 'center', behavior: 'instant' });   // a smooth one may be cut short by the page's loading
})();
