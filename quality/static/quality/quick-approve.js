/* «الاعتماد من القايمة»: «قبول» beside a waiting report, or a swipe to the right, shows «أكّد القبول»; only that sends
   it (approval/decide.py). A tap anywhere else puts it back. */
(function () {
  const rows = [...document.querySelectorAll('[data-approve]')];
  const show = (row, on) => {
    row.classList.toggle('asking', on);
    row.querySelector('[data-ask]').setAttribute('aria-expanded', String(on));
  };
  function ask(row) {
    rows.forEach((other) => show(other, other === row));
    row.querySelector('.ok-form button').focus({ preventScroll: true });
  }

  rows.forEach((row) => {
    const link = row.querySelector('.q-row');
    row.querySelector('[data-ask]').addEventListener('click', () => ask(row));
    let start = null, dx = 0, swiping = false;
    link.addEventListener('pointerdown', (e) => {
      swiping = false;
      if (e.pointerType === 'mouse') return;
      start = { x: e.clientX, y: e.clientY };
      dx = 0;
    });
    link.addEventListener('pointermove', (e) => {
      if (!start) return;
      dx = e.clientX - start.x;
      const dy = Math.abs(e.clientY - start.y);
      if (!swiping && dy > 12 && dy > Math.abs(dx)) { start = null; return; }   // scrolling the page
      if (!swiping && dx < 12) return;
      swiping = true;
      link.style.transform = 'translateX(' + Math.max(0, Math.min(dx, 110)) + 'px)';
    });
    const end = (e) => {
      if (!start) return;
      start = null;
      link.style.transform = '';
      if (swiping && e.type === 'pointerup' && dx > 70) ask(row);
    };
    link.addEventListener('pointerup', end);
    link.addEventListener('pointercancel', end);
    // a swipe is not a tap: don't open the report
    link.addEventListener('click', (e) => { if (swiping) { e.preventDefault(); swiping = false; } }, true);
  });

  document.addEventListener('click', (e) => {
    rows.forEach((row) => { if (!row.contains(e.target)) show(row, false); });
  });
})();
