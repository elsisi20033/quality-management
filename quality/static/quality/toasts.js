/* The short messages at the top of the page (a «toast»), one way for every page: window.QAToast(text, kind).
   Good news goes away by itself. A mistake or a warning stays until the person closes it, so there is time to read it.
   `role` makes a screen reader say it. */
(function () {
  const STAYS = ['error', 'warning'];
  const stays = (el) => STAYS.some((kind) => el.classList.contains(kind));

  // goes away after `ms`, but not under a finger, a mouse or the keyboard: the count starts again when they leave
  function waitFor(el, ms) {
    let timer = 0;
    const start = () => { clearTimeout(timer); timer = setTimeout(() => el.remove(), ms); };
    ['pointerenter', 'focusin'].forEach((name) => el.addEventListener(name, () => clearTimeout(timer)));
    ['pointerleave', 'focusout'].forEach((name) => el.addEventListener(name, start));
    start();
  }

  function prepare(el) {
    el.setAttribute('role', stays(el) ? 'alert' : 'status');
    if (el.dataset.seconds) { waitFor(el, Number(el.dataset.seconds) * 1000); return; }   // «تراجع» (quality/undo.py)
    if (!stays(el)) { setTimeout(() => el.remove(), 5200); return; }
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'toast-x';
    close.textContent = '×';
    close.setAttribute('aria-label', 'اقفل الرسالة');
    close.addEventListener('click', () => el.remove());
    el.appendChild(close);
  }

  window.QAToast = function (text, kind) {
    let box = document.querySelector('.toasts');
    if (!box) { box = document.createElement('div'); box.className = 'toasts'; document.body.appendChild(box); }
    const el = document.createElement('div');
    el.className = 'toast ' + (kind || 'info');
    const words = document.createElement('span');
    words.textContent = text;
    el.appendChild(words);
    prepare(el);
    box.appendChild(el);
    if (kind === 'error' && window.QAHaptic) window.QAHaptic('wrong');
  };

  document.querySelectorAll('.toasts .toast').forEach(prepare);   // the ones the server wrote in the page
})();
