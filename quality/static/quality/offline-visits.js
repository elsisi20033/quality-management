/* Visits that open with no connection, the pages' side (sw-visits.js in the service worker keeps the copies):
   - every page: asks for the copies to be renewed; a visit's page asks to be kept as it is now
   - a page opened from its copy (body[data-copy]): says when it was kept, and stops the buttons that need a connection
   - the page «زيارات محفوظة على الموبايل» (offline.html): lists what is kept on this phone. */
(function () {
  const body = document.body, isCopy = body.dataset.copy === '1';
  const owner = body.dataset.user || '', limit = Number(body.dataset.keepVisits || 0);
  if (!owner || !('serviceWorker' in navigator) || !window.isSecureContext || !('caches' in window)) return;

  function ask(message) {
    navigator.serviceWorker.ready.then((reg) => { if (reg.active) reg.active.postMessage({ owner, limit, ...message }); });
  }
  window.QAVisits = { changed: (url) => ask({ type: 'visit-changed', url }) };

  if (!isCopy && navigator.onLine) {
    const info = document.getElementById('visitInfo');
    if (info) ask({ type: 'visit-opened', visit: JSON.parse(info.textContent) });
    const renew = () => ask({ type: 'renew-visits', hours: Number(body.dataset.keepHours || 6), days: Number(body.dataset.keepDays || 14) });
    renew();
    // a new version of the app starts with no copies
    if (navigator.serviceWorker.controller) navigator.serviceWorker.addEventListener('controllerchange', renew);
  }

  // what is kept on this phone for this person
  async function readKept() {
    const name = (await caches.keys()).find((k) => k.startsWith('qa-visits-'));
    const hit = name && await (await caches.open(name)).match('/offline/kept.json');
    const kept = hit ? await hit.json() : null;
    return kept && kept.owner === owner ? kept.visits : [];
  }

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

  /* ---------- the list ---------- */
  function card(v) {
    const a = el('a', 'card ev');
    a.href = v.url;
    const top = el('div', 'top'), who = el('div', 'who'), day = el('span', 'muted');
    day.append(v.what ? v.what + ' · ' : '', el('bdi', 'num', v.date), v.night ? ' · 🌙 ليلية' : '');
    who.append(el('b', '', v.branch), day);
    top.append(who, el('div', 'big num', v.percent + '%'));
    const bar = el('div', 'bar ' + (v.grade || '')), fill = el('span');
    fill.style.setProperty('--w', v.percent + '%');
    bar.append(fill);
    const foot = el('div', 'foot kept-foot'), saved = el('span');
    saved.append('📱 اتحفظت ', when(v.savedAt));
    foot.append(saved);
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
    box.replaceChildren(...visits.map(card));
    document.getElementById('keptNone').hidden = visits.length > 0;
    // the address is still the one that was asked for
    if (/^\/evaluations\/\d+\/$/.test(location.pathname)) {
      document.getElementById('keptHint').textContent = 'الزيارة اللي طلبتها مش محفوظة على الموبايل، ومحتاجة نت.';
    } else if (isCopy && location.pathname !== '/evaluations/') {
      document.getElementById('keptHint').textContent = 'الصفحة اللي طلبتها محتاجة نت. الزيارات دي بتفتح من غيره.';
    }
  }
  const list = document.getElementById('keptVisits');
  if (list) showList(list);
  if (!isCopy) return;

  /* ---------- a page opened from its copy ---------- */
  const bar = document.getElementById('copyBar');
  bar.querySelector('[data-copy-reload]').addEventListener('click', () => location.reload());
  if (list) {
    bar.querySelector('span').textContent = '📴 مفيش نت دلوقتي. تقدر تفتح الزيارات المحفوظة على الموبايل.';
    return;
  }
  readKept().then((visits) => {
    const me = visits.find((v) => v.url === location.pathname);
    if (me) bar.querySelector('[data-copy-time]').append(when(me.savedAt));
  });
  if (!document.getElementById('visitInfo')) return;

  // «اتنفذ فعلاً؟» saves on the phone; every other button of the visit needs the server
  document.querySelectorAll('main .acts a.btn, main .st-acts a.btn, main form:not(#verifyForm) button, main #dateBtn, main #rejectBtn')
    .forEach((b) => {
      b.classList.add('needs-net');
      if (b.tagName === 'BUTTON') b.disabled = true;
      else { b.removeAttribute('href'); b.setAttribute('aria-disabled', 'true'); }
    });
  const hero = document.querySelector('.detail-hero');
  if (hero) hero.append(el('p', 'muted needs-net-note', 'الأزرار الباهتة محتاجة نت.'));

  function noPhoto(img) {
    const box = img.closest('.ph-wrap');
    if (box) box.replaceWith(el('span', 'photo-later', 'الصورة هتظهر لما النت يرجع'));
  }
  document.querySelectorAll('main .thumbs img').forEach((img) => {
    img.addEventListener('error', () => noPhoto(img));
    if (img.complete && !img.naturalWidth && img.currentSrc) noPhoto(img);
  });
})();
