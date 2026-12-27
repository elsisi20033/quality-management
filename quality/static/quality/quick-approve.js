/* «الاعتماد من القايمة»: «قبول» beside a waiting report, or a swipe to the right, shows «أكّد القبول»; only that sends
   it (approval/decide.py). A tap anywhere else puts it back. It listens on the page, not on each row, so a report that
   comes while the page is open (live.js) works like the others. */
(function () {
  const rowOf = (el) => el.closest('[data-approve]');
  function show(row, on) {
    row.classList.toggle('asking', on);
    row.querySelector('[data-ask]').setAttribute('aria-expanded', String(on));
  }
  function ask(row) {
    document.querySelectorAll('[data-approve]').forEach((other) => show(other, other === row));
    row.querySelector('.ok-form button').focus({ preventScroll: true });
  }

  let link = null, start = null, dx = 0, swiping = false;   // the row under the finger
  document.addEventListener('pointerdown', (e) => {
    swiping = false;
    link = e.target.closest('[data-approve] .q-row');
    start = link && e.pointerType !== 'mouse' ? { x: e.clientX, y: e.clientY } : null;
    dx = 0;
  });
  document.addEventListener('pointermove', (e) => {
    if (!start) return;
    dx = e.clientX - start.x;
    const dy = Math.abs(e.clientY - start.y);
    if (!swiping && dy > 12 && dy > Math.abs(dx)) { start = null; return; }   // scrolling the page
    if (!swiping && dx < 12) return;
    swiping = true;
    link.style.transform = 'translateX(' + Math.max(0, Math.min(dx, 110)) + 'px)';
  });
  function end(e) {
    if (!start) return;
    start = null;
    link.style.transform = '';
    if (swiping && e.type === 'pointerup' && dx > 70) ask(rowOf(link));
  }
  document.addEventListener('pointerup', end);
  document.addEventListener('pointercancel', end);

  // a swipe is not a tap: don't open the report
  document.addEventListener('click', (e) => {
    if (swiping && e.target.closest('[data-approve] .q-row')) { e.preventDefault(); swiping = false; }
  }, true);
  document.addEventListener('click', (e) => {
    const button = e.target.closest('[data-ask]');
    if (button) { ask(rowOf(button)); return; }
    document.querySelectorAll('[data-approve].asking').forEach((row) => { if (!row.contains(e.target)) show(row, false); });
  });
})();
