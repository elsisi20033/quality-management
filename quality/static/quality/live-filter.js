/* A filter changes the result without loading the page again: for the search forms marked data-live, and the links
   inside an element marked data-live. The page is asked for in the background, and its <main> takes the place of the
   old one; the address changes too, so «back», a refresh and a shared link work as before.
   If anything goes wrong the browser opens the page the ordinary way. */
(function () {
  if (document.body.dataset.copy) return;   // a copy kept on the phone: no connection to ask
  const main = document.querySelector('main');
  if (!main || !main.querySelector('[data-live]')) return;
  let asking = null;   // the request on its way: a newer choice stops it

  // a <script> that came as text doesn't run by itself: put a new one in its place
  function runScripts() {
    main.querySelectorAll('script').forEach((old) => {
      const script = document.createElement('script');
      [...old.attributes].forEach((a) => script.setAttribute(a.name, a.value));
      script.textContent = old.textContent;
      old.replaceWith(script);
    });
  }

  function show(page) {
    const focused = document.activeElement && document.activeElement.id;
    const folds = [...main.querySelectorAll('details.phone-fold')].map((d) => d.open);
    main.replaceChildren(...page.querySelector('main').childNodes);
    runScripts();
    main.querySelectorAll('details.phone-fold').forEach((d, i) => { if (i in folds) d.open = folds[i]; });
    document.title = page.title;
    const again = focused && document.getElementById(focused);
    if (again) again.focus({ preventScroll: true });
    if (window.QACountAll) window.QACountAll();
    if (window.QASkeleton) window.QASkeleton.photos();
  }

  async function open(url, back) {
    if (asking) asking.abort();
    const mine = asking = new AbortController();
    main.setAttribute('aria-busy', 'true');
    try {
      const res = await fetch(url, { credentials: 'same-origin', signal: mine.signal });
      // signed out, no permission, an error: let the browser show it
      if (!res.ok || new URL(res.url).pathname !== new URL(url).pathname) throw new Error('not the page');
      const page = new DOMParser().parseFromString(await res.text(), 'text/html');
      if (mine !== asking) return;
      if (!back) history.pushState({ live: true }, '', url);
      show(page);
      main.removeAttribute('aria-busy');
    } catch (e) {
      if (mine === asking) location.assign(url);
    }
  }

  document.addEventListener('submit', (e) => {
    const form = e.target;
    const button = e.submitter;
    if (e.defaultPrevented || !form.matches('form[data-live]') || (button && button.hasAttribute('formaction'))) return;
    e.preventDefault();
    const url = new URL(form.action);
    url.search = new URLSearchParams(new FormData(form));
    open(url.href);
  });

  document.addEventListener('click', (e) => {
    const a = e.target.closest('main [data-live] a[href^="?"]');
    if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    open(a.href);
  });

  history.replaceState({ ...history.state, live: true }, '');
  addEventListener('popstate', (e) => { if (e.state && e.state.live) open(location.href, true); });
})();
