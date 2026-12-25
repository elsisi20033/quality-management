/* The movement of the interface, the part CSS can't do alone (motion.css has the rest). Loaded in the <head> by
   _motion.html while «حركة الواجهة» is on:
   1. a row or card grows into the page it opens, and back; the menu's mark slides to the open page
   2. the button of a form on its way turns, and the rating just chosen pops
   3. the main numbers count up: window.QACount(element, text) */
(function () {
  const still = matchMedia('(prefers-reduced-motion:reduce)');

  /* ---------- 1. from page to page ---------- */
  const ROWS = 'a.ev, a.cmp-row, a.sup-row, a.q-row';
  let clicked = null;   // the row that was just opened
  const note = (key, value) => { try { sessionStorage.setItem(key, value); } catch (e) { /* private mode */ } };
  const noted = (key) => { try { return sessionStorage.getItem(key); } catch (e) { return null; } };

  // the top card of a page that was opened from a row
  const hero = () => (noted('qa-opened') === location.pathname
    ? document.querySelector('main .detail-hero') || document.querySelector('main > .card, main > .grid > .card') : null);

  // the same name on both pages makes the browser move one into the other; only while the pages change
  function name(moving, transition) {
    const mark = [...document.querySelectorAll('.nav a.on, .nav-more.on')].find((el) => el.offsetWidth);
    const named = [[moving, 'opened'], [mark, 'here']].filter(([el]) => el);
    named.forEach(([el, text]) => { el.style.viewTransitionName = text; });
    const clear = () => named.forEach(([el]) => { el.style.viewTransitionName = ''; });
    transition.ready.catch(() => {});   // skipped by the browser: the page just opens
    transition.updateCallbackDone.catch(() => {});
    transition.finished.then(clear, clear);
  }

  document.addEventListener('click', (e) => {
    clicked = e.ctrlKey || e.metaKey || e.shiftKey ? null : e.target.closest(ROWS);
  });
  addEventListener('pageswap', (e) => {
    if (clicked) note('qa-opened', clicked.pathname);
    note('qa-from', location.pathname);
    if (e.viewTransition) name(clicked || hero(), e.viewTransition);
  });
  addEventListener('pagereveal', (e) => {
    clicked = null;
    if (!e.viewTransition) return;
    const row = [...document.querySelectorAll(ROWS)].find((a) => a.pathname === noted('qa-from'));
    name(row || hero(), e.viewTransition);
  });

  /* ---------- 2. buttons and ratings ---------- */
  document.addEventListener('touchstart', () => {}, { passive: true });   // an iPhone shows :active only with this

  // on window: after every other listener, so a form one of them stopped (a question, a check) isn't marked
  addEventListener('submit', (e) => {
    const button = e.submitter;
    if (e.defaultPrevented || !button || (button.formTarget || e.target.target) === '_blank') return;
    button.classList.add('busy');
    setTimeout(() => button.classList.remove('busy'), 15000);   // a file was downloaded: the page is still here
  });
  addEventListener('pageshow', (e) => {   // «back» shows the page as it was left
    if (e.persisted) document.querySelectorAll('.btn.busy').forEach((b) => b.classList.remove('busy'));
  });

  document.addEventListener('change', (e) => {
    if (!e.target.matches('.seg input') || !e.target.checked) return;
    const label = e.target.nextElementSibling;
    if (!label) return;
    label.classList.add('pop');
    label.addEventListener('animationend', () => label.classList.remove('pop'), { once: true });
    if (navigator.vibrate) navigator.vibrate(10);
  });

  /* ---------- 3. numbers ---------- */
  const PLAIN = /^\d+(\.\d+)?%?$/;   // 87, 87.5, 87%: anything else is shown as it is
  const running = new WeakMap();

  // shows `text` in the element, climbing from the number it shows now (or from `start`)
  function count(el, text, start) {
    cancelAnimationFrame(running.get(el));
    const from = start === undefined ? parseFloat(el.textContent) || 0 : start;
    const to = parseFloat(text);
    if (still.matches || document.hidden || !PLAIN.test(text) || from === to) { el.textContent = text; return; }
    const decimals = (text.split('.')[1] || '').replace('%', '').length;
    const sign = text.endsWith('%') ? '%' : '';
    let began;
    function step(now) {
      began = began || now;
      const part = Math.min(1, (now - began) / 600);
      if (part === 1) { el.textContent = text; return; }
      el.textContent = (from + (to - from) * (1 - (1 - part) ** 3)).toFixed(decimals) + sign;
      running.set(el, requestAnimationFrame(step));
    }
    running.set(el, requestAnimationFrame(step));
  }
  window.QACount = count;

  // the main figures of a page: called when it opens, and by live-filter.js for a new result
  window.QACountAll = function () {
    document.querySelectorAll('main .stat .val, main .ring b').forEach((el) => {
      if (!el.children.length && !el.id) count(el, el.textContent.trim(), 0);   // with an id: a script writes it
    });
  };
  document.addEventListener('DOMContentLoaded', window.QACountAll);
})();
