/* «هزة خفيفة مع اللمس»: the phone shakes very lightly for what the person just did. Loaded while its setting is on.
   Android only: an iPhone's browser has no navigator.vibrate, and nothing happens there.
   A page's own script calls window.QAHaptic('tap' | 'done' | 'wrong'). */
(function () {
  if (!navigator.vibrate) return;
  const SHAKES = { tap: 10, done: 20, wrong: [30, 50, 30] };   // milliseconds: shake, rest, shake
  window.QAHaptic = (kind) => navigator.vibrate(SHAKES[kind]);

  // a rating was chosen
  document.addEventListener('change', (e) => {
    if (e.target.matches('.seg input') && e.target.checked) window.QAHaptic('tap');
  });
  // saved, approved, sent. On window: after the other listeners, so a form one of them stopped doesn't shake
  addEventListener('submit', (e) => {
    if (!e.defaultPrevented && e.target.method === 'post') window.QAHaptic('done');
  });
})();
