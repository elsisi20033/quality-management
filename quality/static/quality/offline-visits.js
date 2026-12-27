/* Visits, and corrective actions to write, that open with no connection: the pages' side (sw-visits.js and sw-capa.js in
   the service worker keep the copies):
   - every page: asks for the copies to be renewed; a visit's or an action's page asks to be kept as it is now
   - a page opened from its copy (body[data-copy]): says when it was kept, and stops the buttons that need a connection
   - the page «محفوظ على الموبايل» (offline.html): lists what is kept on this phone. */
(function () {
  const body = document.body, isCopy = body.dataset.copy === '1';
  const owner = body.dataset.user || '', limit = Number(body.dataset.keepVisits || 0), capaLimit = Number(body.dataset.keepCapa || 0);
  if (!owner || !('serviceWorker' in navigator) || !window.isSecureContext || !('caches' in window)) return;

  function ask(message) {
    navigator.serviceWorker.ready.then((reg) => { if (reg.active) reg.active.postMessage({ owner, limit, ...message }); });
  }
  window.QAVisits = { changed: (url) => ask({ type: 'visit-changed', url }), capaChanged: (url) => ask({ type: 'capa-changed', url }) };

  if (!isCopy && navigator.onLine) {
    const lasts = { hours: Number(body.dataset.keepHours || 6), days: Number(body.dataset.keepDays || 14) };
    const visit = document.getElementById('visitInfo'), capa = document.getElementById('capaInfo');
    if (visit) ask({ type: 'visit-opened', visit: JSON.parse(visit.textContent) });
    if (capa) ask({ type: 'capa-opened', limit: capaLimit, ...lasts, page: JSON.parse(capa.textContent) });
    // the actions in «مطلوب منك»: a new one is kept before it is opened, the connection may be gone by then
    const wanted = [...document.querySelectorAll('[data-fresh="todo"] a.todo-item')].map((a) => a.pathname).slice(0, capaLimit);
    const renew = () => {
      ask({ type: 'renew-visits', ...lasts });
      ask({ type: 'renew-capa', limit: capaLimit, ...lasts, wanted });
    };
    renew();
    // a new version of the app starts with no copies
    if (navigator.serviceWorker.controller) navigator.serviceWorker.addEventListener('controllerchange', renew);
  }

  // a list of what is kept on this phone, when it is this person's
  async function readList(cache, file) {
    const name = (await caches.keys()).find((k) => k.startsWith(cache));
    const hit = name && await (await caches.open(name)).match(file);
    const kept = hit ? await hit.json() : null;
    return kept && kept.owner === owner ? kept : null;
  }
  const readKept = () => readList('qa-visits-', '/offline/kept.json').then((kept) => (kept ? kept.visits : []));
  const readCapa = () => readList('qa-capa-', '/offline/capa.json').then((kept) => (kept ? kept.pages : []));

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  // «النهارده 10:40 ص», or the day and the time
  function when(ms) {
    const at = new Date(ms), box = document.createElement('span');
    const today = at.toDateString() === new Date().toDateString();
    const day = at.getFullYear() + '-' + String(at.getMonth() + 1).padStart(2, '0') + '-' + String(at.getDate()).padStart(2, '0');
    const time = (at.getHours() % 12 || 12) + ':' + String(at.getMinutes()).padStart(2, '0');
    if (today) box.append('النهارده '); else box.append(el('bdi', 'num', day), ' ');
    box.append(el('bdi', 'num', time), at.getHours() < 12 ? ' ص' : ' م');
    return box;
  }

  /* ---------- the lists ---------- */
  function who(kept) {
    const box = el('div', 'who'), day = el('span', 'muted');
    day.append(kept.what ? kept.what + ' · ' : '', el('bdi', 'num', kept.date), kept.night ? ' · 🌙 ليلية' : '');
    box.append(el('b', '', kept.branch), day);
    return box;
  }

  function savedAt(kept) {
    const saved = el('span');
    saved.append('📱 اتحفظت ', when(kept.savedAt));
    return saved;
  }

  // a corrective action to write, and how much of it waits to be uploaded (capa-offline.js)
  function capaCard(page, waiting) {
    const a = el('a', 'card ev'), top = el('div', 'top'), foot = el('div', 'foot kept-foot');
    a.href = page.url;
    top.append(who(page));
    foot.append(savedAt(page));
    if (waiting) foot.append(el('span', 'badge g-mid', 'مكتوب ومستني النت'));
    a.append(top, foot);
    return a;
  }

  function card(v) {
    const a = el('a', 'card ev');
    a.href = v.url;
    const top = el('div', 'top');
    top.append(who(v), el('div', 'big num', v.percent + '%'));
    const bar = el('div', 'bar ' + (v.grade || '')), fill = el('span');
    fill.style.setProperty('--w', v.percent + '%');
    bar.append(fill);
    const foot = el('div', 'foot kept-foot');
    foot.append(savedAt(v));
    if (v.to_verify) {
      const left = el('span', 'badge g-mid', 'إجراءات محتاجة تأكيد: ');
      left.append(el('bdi', 'num', v.to_verify));
      foot.append(left);
    } else if (v.status_label) {
      foot.append(el('span', 'badge st-' + v.status, v.status_label));
    }
    a.append(top, bar, foot);
    return a;
  }

  async function showList(box) {
    const visits = (await readKept()).sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : b.id - a.id));
    const pages = await readCapa();
    const waiting = new Set((await window.QAOffline.waiting((record) => record.kind === 'capa')).map((record) => record.page));
    box.replaceChildren(...visits.map(card));
    document.getElementById('keptCapa').replaceChildren(...pages.map((page) => capaCard(page, waiting.has(page.url))));
    document.getElementById('keptVisitsBox').hidden = !visits.length;
    document.getElementById('keptCapaBox').hidden = !pages.length;
    document.getElementById('keptNone').hidden = visits.length + pages.length > 0;
    // the address is still the one that was asked for
    if (/^\/evaluations\/\d+\/(capa\/)?$/.test(location.pathname)) {
      document.getElementById('keptHint').textContent = 'الصفحة اللي طلبتها مش محفوظة على الموبايل، ومحتاجة نت.';
    } else if (isCopy && location.pathname !== '/evaluations/') {
      document.getElementById('keptHint').textContent = 'الصفحة اللي طلبتها محتاجة نت. دي بتفتح من غيره.';
    }
  }
  const list = document.getElementById('keptVisits');
  if (list) showList(list);
  if (!isCopy) return;

  /* ---------- a page opened from its copy ---------- */
  const bar = document.getElementById('copyBar');   // not on a corrective action's page: it has its own (capa/_phone.html)
  if (bar) bar.querySelector('[data-copy-reload]').addEventListener('click', () => location.reload());
  if (list) {
    bar.querySelector('span').textContent = '📴 مفيش نت دلوقتي. تقدر تفتح المحفوظ على الموبايل.';
    return;
  }
  Promise.all([readKept(), readCapa()]).then(([visits, pages]) => {
    const me = [...visits, ...pages].find((kept) => kept.url === location.pathname);
    if (me) document.querySelectorAll('[data-copy-time]').forEach((box) => box.append(when(me.savedAt)));
    if (document.getElementById('visitInfo')) stopButtons(pages.map((page) => page.url));
  });

  // «اتنفذ فعلاً؟» and the corrective action, when its page is kept too, work with no connection; the visit's other buttons
  // need the server
  function stopButtons(open) {
    document.querySelectorAll('main .acts a.btn, main .st-acts a.btn, main form:not(#verifyForm) button, main #dateBtn, main #rejectBtn')
      .forEach((b) => {
        if (b.tagName === 'A' && open.includes(b.pathname)) return;
        b.classList.add('needs-net');
        if (b.tagName === 'BUTTON') b.disabled = true;
        else { b.removeAttribute('href'); b.setAttribute('aria-disabled', 'true'); }
      });
    const hero = document.querySelector('.detail-hero');
    if (hero) hero.append(el('p', 'muted needs-net-note', 'الأزرار الباهتة محتاجة نت.'));
  }

  // a photo that isn't on the phone: words in its place (an action's page keeps its small photos)
  function noPhoto(img) {
    const box = img.closest('.ph-wrap, .capa-item .thumbs > a, .capa-item .thumbs > label');
    if (box) box.replaceWith(el('span', 'photo-later', 'الصورة هتظهر لما النت يرجع'));
  }
  document.querySelectorAll('main .thumbs img').forEach((img) => {
    img.addEventListener('error', () => noPhoto(img));
    if (img.complete && !img.naturalWidth && img.currentSrc) noPhoto(img);
  });
})();
