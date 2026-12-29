/* «البحث من أي صفحة»: the icon in the top bar opens the box, and the results change while the person types. What is
   found, and for whom, is decided by the server (quality/quick_search.py). */
(function () {
  const box = document.getElementById('searchBox');
  if (!box || !box.showModal) return;   // an old browser: the icon opens the search page
  const form = box.querySelector('form');
  const input = form.querySelector('input');
  const out = box.querySelector('.srch-out');
  let timer = 0;
  let asking = null;   // the request on its way: a newer letter stops it

  function hint(text) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = text;
    out.replaceChildren(p);
  }

  async function ask() {
    if (asking) asking.abort();
    const mine = asking = new AbortController();
    const text = input.value.trim();
    if (!text) { hint(out.dataset.hint); return; }
    out.setAttribute('aria-busy', 'true');
    // the first search has no old result to keep in sight: grey lines until it comes
    if (window.QASkeleton && !out.querySelector('.q-row')) window.QASkeleton.rows(out);
    try {
      const res = await fetch(form.action + '?' + new URLSearchParams({ q: text }), {
        credentials: 'same-origin', signal: mine.signal, headers: { 'X-Requested-With': 'fetch' } });
      if (!res.ok || res.redirected) throw new Error('no results');   // signed out, or the search was switched off
      const html = await res.text();
      if (mine === asking) out.innerHTML = html;   // the server's own template, with the text escaped
    } catch (e) {
      if (mine === asking) hint(navigator.onLine ? 'البحث مردّش. جرّب تاني.' : 'مفيش نت دلوقتي. البحث محتاج نت.');
    }
    if (mine === asking) out.removeAttribute('aria-busy');
  }

  document.addEventListener('click', (e) => {
    const icon = e.target.closest('[data-search]');
    if (!icon || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    if (!out.children.length) hint(out.dataset.hint);
    box.showModal();
    input.focus();
    input.select();
  });
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(ask, 250); });
  form.addEventListener('submit', (e) => { e.preventDefault(); clearTimeout(timer); ask(); });
  box.querySelector('[data-close]').addEventListener('click', () => box.close());
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });   // a tap outside it
})();
