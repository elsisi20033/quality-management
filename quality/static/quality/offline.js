/* Offline support, on every page:
   - drafts: the evaluation being filled in, saved on the phone as you go (entry.js uses QAOffline.*Draft)
   - outbox: evaluations, customer complaints and «اتنفذ فعلاً؟» answers saved with no connection; uploaded here as soon as the connection
     is back (each item says where it goes: `url`, the evaluation form by default)
   - a bar under the header that says what is waiting, and the service worker registration.
   Everything is kept per logged-in user (another person logging in on the same phone never uploads it). */
(function () {
  const DB_NAME = 'quality-offline', DB_VERSION = 1;
  const body = document.body;
  const USER = body.dataset.user || '';
  let dbp = null;
  let waitingCount = 0;   // kept up to date by render(), read synchronously when logging out

  function db() {
    if (!('indexedDB' in window)) return Promise.reject(new Error('no indexedDB'));
    if (!dbp) dbp = new Promise((resolve, reject) => {
      const r = indexedDB.open(DB_NAME, DB_VERSION);
      r.onupgradeneeded = () => {
        const d = r.result;
        if (!d.objectStoreNames.contains('drafts')) d.createObjectStore('drafts', { keyPath: 'key' });
        if (!d.objectStoreNames.contains('outbox')) d.createObjectStore('outbox', { keyPath: 'id', autoIncrement: true });
      };
      r.onsuccess = () => resolve(r.result);
      r.onerror = () => reject(r.error);
    });
    return dbp;
  }
  function tx(store, mode, fn) {
    return db().then((d) => new Promise((resolve, reject) => {
      const t = d.transaction(store, mode);
      const s = t.objectStore(store);
      let out;
      Promise.resolve(fn(s)).then((v) => { out = v; });
      t.oncomplete = () => resolve(out);
      t.onerror = () => reject(t.error);
      t.onabort = () => reject(t.error);
    }));
  }
  const req = (r) => new Promise((resolve, reject) => { r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });

  function uid() {   // works on plain http too (crypto.randomUUID needs https)
    const a = new Uint8Array(16);
    crypto.getRandomValues(a);
    return [...a].map((b) => b.toString(16).padStart(2, '0')).join('');
  }
  const userKey = (key) => USER + '|' + key;

  /* ---------- drafts ---------- */
  function saveDraft(key, draft) {
    return tx('drafts', 'readwrite', (s) => s.put({ ...draft, key: userKey(key), user: USER, savedAt: Date.now() }));
  }
  function getDraft(key) {
    return tx('drafts', 'readonly', (s) => req(s.get(userKey(key)))).catch(() => null);
  }
  function deleteDraft(key) {
    return tx('drafts', 'readwrite', (s) => s.delete(userKey(key))).catch(() => {});
  }
  function allMine(store) {
    return tx(store, 'readonly', (s) => req(s.getAll()))
      .then((all) => (all || []).filter((x) => x.user === USER))
      .catch(() => []);
  }

  // drafts nobody came back to go after some days («الإعدادات العامة»), whoever wrote them; what waits to upload stays
  function dropDrafts(old) {
    return tx('drafts', 'readwrite', async (s) => {
      (await req(s.getAll())).filter(old).forEach((d) => s.delete(d.key));
    }).catch(() => {});
  }
  const KEEP_DAYS = Number(body.dataset.keepDays || 14);
  dropDrafts((d) => Date.now() - (d.savedAt || 0) > KEEP_DAYS * 864e5);

  /* ---------- outbox ---------- */
  function enqueue(item) {
    return tx('outbox', 'readwrite', (s) => s.add({ ...item, user: USER, status: 'waiting', queuedAt: Date.now() }))
      .then(() => render());
  }

  // this person's saved answers for that address that didn't upload yet, oldest first
  function waitingFor(url) {
    return allMine('outbox').then((all) => all.filter((x) => x.url === url).sort((a, b) => a.id - b.id));
  }

  function cookie(name) {
    const m = document.cookie.match('(?:^|; )' + name + '=([^;]*)');
    return m ? decodeURIComponent(m[1]) : '';
  }

  // one upload; returns {ok, data} | {invalid, errors} | {login} | {retry}
  async function send(entries, { offline, url } = {}) {
    const fd = new FormData();
    const token = cookie('csrftoken');
    entries.forEach(([k, v]) => {
      if (k === 'csrfmiddlewaretoken') return;
      if (v instanceof Blob) fd.append(k, v, v.name || 'photo.jpg'); else fd.append(k, v);
    });
    fd.append('csrfmiddlewaretoken', token);
    if (offline) fd.append('offline', '1');
    let res;
    try {
      res = await fetch(url || '/evaluate/', {
        method: 'POST', body: fd, credentials: 'same-origin',
        // whose it is: the server refuses it (409) when somebody else has signed in since this page opened
        headers: { 'X-Entry-Sync': '1', 'X-CSRFToken': token, 'X-Saved-By': USER },
      });
    } catch (e) {
      return { retry: true, network: true };
    }
    const path = new URL(res.url, location.origin).pathname;
    if (res.redirected && (path.startsWith('/login') || path.startsWith('/password'))) return { login: true };
    if (res.status === 403 || res.status === 409) return { login: true };   // session or security token expired, or another account
    if (res.status === 422) {
      const data = await res.json().catch(() => ({}));
      return { invalid: true, errors: data.errors || [], fields: data.fields || [], missing: data.missing || [] };
    }
    if (res.ok && (res.headers.get('Content-Type') || '').includes('json')) return { ok: true, data: await res.json() };
    return { retry: true };
  }

  let syncing = false;
  async function sync() {
    if (syncing || !USER || !navigator.onLine) return render();
    syncing = true;
    try {
      const items = (await allMine('outbox')).sort((a, b) => a.id - b.id);
      for (const it of items) {
        const r = await send(it.entries, { offline: true, url: it.url });
        if (r.ok) {
          await tx('outbox', 'readwrite', (s) => s.delete(it.id));
          if (it.kind === 'verify' && window.QAVisits) window.QAVisits.changed(r.data.url);
          note(it.kind === 'verify' ? '✓ اترفع تأكيد إجراءات «' + (it.branchName || '') + '» زيارة ' + it.date
            : it.kind === 'complaint' ? '✓ اترفعت شكوى «' + (it.branchName || '') + '» رقم ' + r.data.id
            : '✓ اترفع تقييم «' + (it.branchName || '') + '» يوم ' + it.date, 'success');
        } else if (r.invalid) {
          // the server refused it (e.g. a photo it can't read): back to a draft the user can open and fix
          await saveDraft(it.draftKey, { ...it, errors: r.errors, missing: r.missing });
          await tx('outbox', 'readwrite', (s) => s.delete(it.id));
        } else if (r.login) {
          await tx('outbox', 'readwrite', (s) => s.put({ ...it, status: 'login' }));
          break;
        } else {
          break;   // no connection / server busy: try again later
        }
      }
    } finally {
      syncing = false;
    }
    return render();
  }

  /* ---------- status bar under the header ---------- */
  async function render() {
    const bar = document.getElementById('syncBar');
    if (!bar || !USER) return;
    const out = await allMine('outbox');
    waitingCount = out.length;
    const review = (await allMine('drafts')).filter((d) => d.errors && d.errors.length);
    const login = out.filter((x) => x.status === 'login').length;
    const waiting = out.length - login;
    let html = '';
    const what = (list) => {   // «3 تقييم و 1 شكوى»
      const c = list.filter((x) => x.kind === 'complaint').length;
      const v = list.filter((x) => x.kind === 'verify').length, e = list.length - c - v;
      return [e ? '<b>' + e + '</b> تقييم' : '', c ? '<b>' + c + '</b> شكوى' : '',
        v ? '<b>' + v + '</b> تأكيد إجراءات' : ''].filter(Boolean).join(' و ');
    };
    if (login) {
      html = '<span>🔒 ادخل تاني علشان ' + what(out) + ' محفوظين على الموبايل يترفعوا.</span>'
        + '<a class="btn sm" href="/login/?next=' + encodeURIComponent(location.pathname) + '">دخول</a>';
    } else if (waiting) {
      const she = out.every((x) => x.kind === 'complaint');   // «شكوى محفوظة … هتترفع»
      html = '<span>📤 ' + what(out) + (she ? ' محفوظة على الموبايل' : ' محفوظ على الموبايل')
        + (navigator.onLine ? (she ? '، بتترفع دلوقتي…' : '، بيترفع دلوقتي…') : (she ? '، هتترفع لوحدها لما النت يرجع.' : '، هيترفع لوحده لما النت يرجع.')) + '</span>'
        + (navigator.onLine ? '' : '<button type="button" class="btn ghost sm" data-sync-now>جرّب دلوقتي</button>');
    }
    review.forEach((d) => {
      if (d.kind === 'verify') {   // nothing to fix and resend: say what wasn't saved, until it's hidden
        html += '<span class="sync-review">⚠️ تأكيد إجراءات «' + esc(d.branchName || '') + '» زيارة ' + esc(d.date || '') + ': ' + esc(d.errors.join(' ')) + '</span>'
          + '<button type="button" class="btn ghost sm" data-drop-draft="' + esc(d.draftKey) + '">تمام</button>';
        return;
      }
      if (d.kind === 'complaint') {
        html += '<span class="sync-review">⚠️ شكوى «' + esc(d.branchName || '') + '» محتاجة مراجعة</span>'
          + '<a class="btn ghost sm" href="/complaints/new/?draft=' + encodeURIComponent(d.draftKey || '') + '">افتحها</a>';
        return;
      }
      html += '<span class="sync-review">⚠️ تقييم «' + esc(d.branchName || '') + '» يوم ' + esc(d.date || '') + ' محتاج مراجعة</span>'
        + '<a class="btn ghost sm" href="/evaluate/?' + (d.report && d.report !== 'quality' ? 'report=' + encodeURIComponent(d.report) + '&' : '') + 'branch=' + encodeURIComponent(d.branchId) + '&date=' + encodeURIComponent(d.date) + (d.night ? '&night=1' : '') + '">افتحه</a>';
    });
    bar.innerHTML = html;
    bar.hidden = !html;
    bar.classList.toggle('warn', !!(login || review.length));
    const btn = bar.querySelector('[data-sync-now]');
    if (btn) btn.addEventListener('click', () => { btn.disabled = true; sync(); });
    bar.querySelectorAll('[data-drop-draft]').forEach((b) => b.addEventListener('click', () => {
      deleteDraft(b.dataset.dropDraft).then(render);
    }));
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const note = window.QAToast;   // toasts.js

  /* ---------- service worker (https only: the public link; plain-http LAN still gets drafts + outbox) ---------- */
  if ('serviceWorker' in navigator && window.isSecureContext && USER) {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    keepForms();
    // a new version of the app starts with no copies: fill them now, not at the next page (which may have no connection)
    if (navigator.serviceWorker.controller) navigator.serviceWorker.addEventListener('controllerchange', keepForms);
    // ask the browser not to clear what is kept here when the phone runs low on space
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
  }

  // empty forms of every report this person fills in, for each of their branches (and the new-complaint form for
  // whoever records complaints), kept on the phone. The service worker fetches only what is missing or older than
  // some hours («الإعدادات العامة»); all of them when the reports or the branches change.
  async function keepForms() {
    const ids = (body.dataset.forms || '').split(',').filter(Boolean);
    const reports = (body.dataset.reports || '').split(',').filter(Boolean);
    const complaints = body.dataset.complaintForm === '1';
    if ((!ids.length && !complaints) || !navigator.onLine) return;
    const reg = await navigator.serviceWorker.ready;
    if (!reg.active) return;
    // the first report is the one the server opens when the address names none
    const urls = ids.length ? reports.flatMap((r, i) => ['', ...ids].map((id) =>
      '/evaluate/?blank=1' + (i ? '&report=' + encodeURIComponent(r) : '') + (id ? '&branch=' + id : ''))) : [];
    if (complaints) urls.push('/complaints/new/');
    const stamp = USER + '|' + ids.join(',') + '|' + reports.join(',') + (complaints ? '|c' : '');
    let last = '';
    try { last = JSON.parse(localStorage.getItem('qa-forms') || '{}').stamp || ''; } catch (e) { /* ignore */ }
    reg.active.postMessage({ type: 'cache-forms', urls, wipe: !last.startsWith(USER + '|'),   // another person's copies
      hours: last === stamp ? Number(body.dataset.keepHours || 6) : 0, limit: Number(body.dataset.pagesMin || 120) });
    try { localStorage.setItem('qa-forms', JSON.stringify({ stamp })); } catch (e) { /* ignore */ }
  }

  // leaving: forget this user's empty forms and unfinished complaints (they hold a customer's phone and photos);
  // warn if something is still waiting to upload
  document.querySelectorAll('form[action$="/logout/"]').forEach((f) => f.addEventListener('submit', (e) => {
    if (waitingCount && !confirm('فيه ' + waitingCount + ' تقييم أو شكوى أو تأكيد إجراءات لسه ماترفعوش. لو خرجت مش هيترفعوا غير لما تدخل بنفس الحساب تاني. تخرج؟')) {
      e.preventDefault();
      return;
    }
    if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage({ type: 'clear-forms' });
    try { localStorage.removeItem('qa-forms'); } catch (err) { /* ignore */ }
    e.preventDefault();   // the page waits for the delete, but never for long
    const gone = dropDrafts((d) => d.user === USER && d.kind === 'complaint');
    Promise.race([gone, new Promise((done) => setTimeout(done, 1500))]).then(() => f.submit());
  }));

  window.addEventListener('online', () => sync());
  window.addEventListener('offline', () => render());
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') sync(); });
  setInterval(() => { if (navigator.onLine) sync(); }, 60000);

  window.QAOffline = { uid, saveDraft, getDraft, deleteDraft, enqueue, waitingFor, send, sync, render, note, user: USER };
  if (USER) sync();
})();
