/* «فيه تعديلات ماتحفظتش»: asks before leaving a settings, job or user page with something changed and not saved.
   Watches the forms inside an element marked data-warn-unsaved (base.html marks every settings page). */
(function () {
  const forms = [...document.querySelectorAll('[data-warn-unsaved] form, form[data-warn-unsaved]')]
    .filter((f) => f.method === 'post');
  if (!forms.length) return;
  const QUESTION = 'فيه تعديلات ماتحفظتش. تخرج من غير ما تحفظ؟';

  // what the form would send now, as text (a file by its name and size)
  const now = (form) => JSON.stringify([...new FormData(form)].map(([k, v]) => [k, v instanceof File ? v.name + v.size : v]));
  const saved = new Map();
  addEventListener('load', () => forms.forEach((f) => saved.set(f, now(f))));   // after the page's own scripts

  let leaving = false;   // the person already said yes
  const changed = () => !leaving && forms.some((f) => f.isConnected && saved.has(f) && saved.get(f) !== now(f));

  // a form being saved is no longer «not saved»; a change in another form still is
  document.addEventListener('submit', (e) => { if (!e.defaultPrevented) saved.delete(e.target); });

  // a link inside the app: our own question (an iPhone never shows the browser's one)
  document.addEventListener('click', (e) => {
    const a = e.target.closest('a[href]');
    if (!a || e.defaultPrevented || a.target === '_blank' || a.hasAttribute('download') || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const to = new URL(a.href, location.href);
    const samePage = to.pathname === location.pathname && to.search === location.search && to.hash;
    if (samePage || !to.protocol.startsWith('http') || !changed()) return;
    if (confirm(QUESTION)) leaving = true; else e.preventDefault();
  });
  // closing the tab, reloading, the back button: the browser asks in its own words
  addEventListener('beforeunload', (e) => { if (changed()) e.preventDefault(); });
  addEventListener('pageshow', () => { leaving = false; });
})();
