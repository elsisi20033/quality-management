/* Offline support, on every page:
   - drafts: the evaluation being filled in, saved on the phone as you go (entry.js uses QAOffline.*Draft)
   - outbox: evaluations, customer complaints, «اتنفذ فعلاً؟» answers and corrective actions saved with no connection;
     uploaded here as soon as the connection is back (each item says where it goes: `url`, the evaluation form by default)
   - a bar under the header that says what is waiting, and the service worker registration.
   A page that shows its own waiting things (capa-offline.js) follows the uploads with the document's event «outbox»:
   {item, data} = uploaded, {item, errors} = refused, {} = the run has ended.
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
  // resolves to the item's number. `instead`: the number of an earlier one that still waits, which it takes the place of.
  // `hurry`: the page is being closed, or may be, before the database is done, so it is also put in localStorage, which is
  // written at once: the next page finds it there. (Only words, and only what may be uploaded twice.)
  function enqueue(item, { instead, hurry } = {}) {
    const whole = { ...item, user: USER, status: 'waiting', queuedAt: Date.now() };
    if (hurry) setHurried([...hurried().filter((x) => x.key !== whole.key), whole]);
    return tx('outbox', 'readwrite', (s) => {
      if (instead) s.delete(instead);
      return req(s.add(whole));
    }).then((id) => {
      if (hurry) forgetHurried(whole);
      render();
      return id;
    });
  }

  const HURRIED = 'qa-hurried';
  function hurried() {
    try { return JSON.parse(localStorage.getItem(HURRIED) || '[]'); } catch (e) { return []; }
  }
  function setHurried(list) {
    try {
      if (list.length) localStorage.setItem(HURRIED, JSON.stringify(list)); else localStorage.removeItem(HURRIED);
    } catch (e) { /* no room: the database has the time in most cases */ }
  }
  // that one alone: others may have been put there at the same moment, and still wait for the database
  const forgetHurried = (item) => setHurried(hurried().filter((x) => x.key !== item.key || x.queuedAt !== item.queuedAt));

  // what the page before this one was writing when it was closed. The database may have had the time for it too, or hold an
  // older text of the same thing (`key`): the newest one stays
  async function takeHurried() {
    const mine = hurried().filter((x) => x.user === USER);
    if (!mine.length) return;
    const kept = await allMine('outbox');
    for (const item of mine) {
      const last = kept.filter((x) => x.key === item.key).pop();
      if (!last || last.queuedAt < item.queuedAt) await enqueue(item, { instead: last && last.id }).catch(() => {});
      forgetHurried(item);   // only now: this page may be closed at once too
    }
  }

  const drop = (id) => tx('outbox', 'readwrite', (s) => s.delete(id));
  const takeBack = (id) => drop(id).then(() => render());

  // in the order they were saved; `last`: after everything else (sending a corrective action goes after what is written in it)
  const inOrder = (a, b) => (a.last ? 1 : 0) - (b.last ? 1 : 0) || a.id - b.id;

  // this person's saved things that didn't upload yet: those that `test` picks
  let started = Promise.resolve();   // what the last page left is in the outbox
  function waiting(test) {
    return started.then(() => allMine('outbox')).then((all) => all.filter(test).sort(inOrder));
  }
  const waitingFor = (url) => waiting((x) => x.url === url);

  function cookie(name) {
    const m = document.cookie.match('(?:^|; )' + name + '=([^;]*)');
    return m ? decodeURIComponent(m[1]) : '';
  }

  // one upload; returns {ok, data} | {invalid, errors} | {login} | {retry}. `seconds`: given up after that long (a connection
  // too weak to finish), to be tried again later
  async function send(entries, { offline, url, seconds } = {}) {
    const fd = new FormData();
    const token = cookie('csrftoken');
    entries.forEach(([k, v]) => {
      if (k === 'csrfmiddlewaretoken') return;
      if (v instanceof Blob) fd.append(k, v, v.name || 'photo.jpg'); else fd.append(k, v);
    });
    fd.append('csrfmiddlewaretoken', token);
    if (offline) fd.append('offline', '1');
    const stop = new AbortController();
    const timer = seconds && setTimeout(() => stop.abort(), seconds * 1000);
    try {
      return await answerOf(await fetch(url || '/evaluate/', {
        method: 'POST', body: fd, credentials: 'same-origin', signal: stop.signal,
        // whose it is: the server refuses it (409) when somebody else has signed in since this page opened
        headers: { 'X-Entry-Sync': '1', 'X-CSRFToken': token, 'X-Saved-By': USER },
      }));
    } catch (e) {
      return { retry: true, network: true };
    } finally {
      clearTimeout(timer);
    }
  }

  // what the server's answer means
  async function answerOf(res) {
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

  const tell = (detail) => document.dispatchEvent(new CustomEvent('outbox', { detail }));

  // one waiting item: 'done', 'stuck' (the server can't take it now) or 'stop' (nothing else can go either)
  async function upload(it) {
    const r = await send(it.entries, { offline: true, url: it.url, seconds: it.seconds });
    if (r.ok) {
      await drop(it.id);
      tell({ item: it, data: r.data });
      return 'done';
    }
    if (r.invalid) {
      // the server refused it (e.g. a photo it can't read): back to a draft the user can open and fix
      await saveDraft(it.draftKey, { ...it, errors: r.errors, missing: r.missing });
      await drop(it.id);
      tell({ item: it, errors: r.errors });
      return 'done';
    }
    if (r.login) {
      await tx('outbox', 'readwrite', async (s) => {   // not if it was taken back meanwhile
        if (await req(s.get(it.id))) s.put({ ...it, status: 'login' });
      });
    }
    return r.login || r.network ? 'stop' : 'stuck';
  }

  // uploads what waits, one by one; resolves when the run has ended
  let run = null, again = false;   // `again`: asked for while a run was on, which may have been at its end already
  function sync() {
    if (run) { again = true; return run; }
    if (!USER || !navigator.onLine) return render();
    run = uploadAll().then(() => { run = null; tell({}); return again ? sync() : render(); });
    return run;
  }

  async function uploadAll() {
    again = false;
    const stuck = [];   // left for the next run, with the rest of the same corrective action; the others don't wait for it
    const mayGo = (x) => !stuck.some((old) => old.id === x.id || (old.page && old.page === x.page));
    try {
      // the list is read again before each one: meanwhile an item may have been written again, or taken back
      for (let [it] = await waiting(mayGo); it; [it] = await waiting(mayGo)) {
        const how = await upload(it);
        if (how === 'stop') return;
        if (how === 'stuck') stuck.push(it);
      }
    } catch (e) { /* the phone's own store failed: the next run tries again */ }
  }

  /* ---------- what is said after an upload ---------- */
  let actions = new Map();   // the corrective actions uploaded in this run: their page -> what to say, once for all its parts
  document.addEventListener('outbox', ({ detail: { item, data } }) => {
    if (!item) {
      actions.forEach((words, page) => {
        if (window.QAVisits) window.QAVisits.capaChanged(page);
        if (page !== location.pathname) note(words, 'success');   // the action's own page says it itself
      });
      actions = new Map();
      return;
    }
    if (!data) return;   // refused: the bar says it
    const branch = '«' + (item.branchName || '') + '»', date = '\u2066' + item.date + '\u2069';   // left to right inside the Arabic
    if (item.kind === 'capa') {
      const what = '✓ اترفع الإجراء التصحيحي ' + branch + ' زيارة ' + date;
      actions.set(item.page, item.last && data.text ? what + ': ' + data.text : actions.get(item.page) || what);
      return;
    }
    if (item.kind === 'verify' && window.QAVisits) window.QAVisits.changed(data.url);
    note(item.kind === 'verify' ? '✓ اترفع تأكيد إجراءات ' + branch + ' زيارة ' + date
      : item.kind === 'complaint' ? '✓ اترفعت شكوى ' + branch + ' رقم ' + data.id
      : '✓ اترفع تقييم ' + branch + ' يوم ' + date, 'success');
  });

  /* ---------- status bar under the header ---------- */
  // «3 تقييم و 1 شكوى و 2 بند إجراء تصحيحي»
  function countOf(list) {
    const of = (kind) => list.filter((x) => x.kind === kind);
    const parts = of('capa');   // an item's words and each of its photos wait one by one, but it is one item
    const items = new Set(parts.filter((x) => x.item).map((x) => x.page + x.item)).size;
    const known = ['complaint', 'verify', 'capa'];
    return [[list.filter((x) => !known.includes(x.kind)).length, 'تقييم'], [of('complaint').length, 'شكوى'],
      [of('verify').length, 'تأكيد إجراءات'], [items, 'بند إجراء تصحيحي'], [items ? 0 : parts.length, 'إرسال إجراء تصحيحي']]
      .filter(([n]) => n).map(([n, name]) => '<b>' + n + '</b> ' + name).join(' و ');
  }

  // what the server refused: said until the person has seen it, or opened it and put it right
  function reviewOf(d) {
    const branch = '«' + esc(d.branchName || '') + '»';
    const warn = (text) => '<span class="sync-review">⚠️ ' + text + '</span>';
    const seen = '<button type="button" class="btn ghost sm" data-drop-draft="' + esc(d.draftKey) + '">تمام</button>';
    if (d.kind === 'verify') {   // nothing to fix and resend: say what wasn't saved, until it's hidden
      return warn('تأكيد إجراءات ' + branch + ' زيارة ' + esc(d.date || '') + ': ' + esc(d.errors.join(' '))) + seen;
    }
    if (d.kind === 'capa') {
      const what = d.name ? 'البند «' + esc(d.name) + '»' : 'الإجراء التصحيحي';
      return warn(what + ' في زيارة ' + branch + ' <bdi class="num">' + esc(d.date) + '</bdi> مااترفعش: ' + esc(d.errors.join(' '))
        + (d.typed ? '<details><summary>اللي كنت كاتبه</summary><span class="pre-line">' + esc(d.typed) + '</span></details>' : '')) + seen;
    }
    if (d.kind === 'complaint') {
      return warn('شكوى ' + branch + ' محتاجة مراجعة')
        + '<a class="btn ghost sm" href="/complaints/new/?draft=' + encodeURIComponent(d.draftKey || '') + '">افتحها</a>';
    }
    return warn('تقييم ' + branch + ' يوم ' + esc(d.date || '') + ' محتاج مراجعة')
      + '<a class="btn ghost sm" href="/evaluate/?' + (d.report && d.report !== 'quality' ? 'report=' + encodeURIComponent(d.report) + '&' : '') + 'branch=' + encodeURIComponent(d.branchId) + '&date=' + encodeURIComponent(d.date) + (d.night ? '&night=1' : '') + '">افتحه</a>';
  }

  async function render() {
    const bar = document.getElementById('syncBar');
    if (!bar || !USER) return;
    const all = await allMine('outbox');
    waitingCount = all.length;
    const review = (await allMine('drafts')).filter((d) => d.errors && d.errors.length);
    const login = all.some((x) => x.status === 'login');
    // a corrective action's page says itself what waits of it (capa-offline.js), but not that a sign-in is needed
    const out = login ? all : all.filter((x) => !(x.kind === 'capa' && x.page === location.pathname));
    let html = '';
    if (login) {
      html = '<span>🔒 ادخل تاني علشان ' + countOf(out) + ' محفوظين على الموبايل يترفعوا.</span>'
        + '<a class="btn sm" href="/login/?next=' + encodeURIComponent(location.pathname) + '">دخول</a>';
    } else if (out.length) {
      const she = out.every((x) => x.kind === 'complaint');   // «شكوى محفوظة … هتترفع»
      html = '<span>📤 ' + countOf(out) + (she ? ' محفوظة على الموبايل' : ' محفوظ على الموبايل')
        + (navigator.onLine ? (she ? '، بتترفع دلوقتي…' : '، بيترفع دلوقتي…') : (she ? '، هتترفع لوحدها لما النت يرجع.' : '، هيترفع لوحده لما النت يرجع.')) + '</span>'
        + (navigator.onLine ? '' : '<button type="button" class="btn ghost sm" data-sync-now>جرّب دلوقتي</button>');
    }
    html += review.map(reviewOf).join('');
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
    if (waitingCount && !confirm('فيه حاجات محفوظة على الموبايل لسه مااترفعتش (' + waitingCount + '). لو خرجت مش هتترفع غير لما تدخل بنفس الحساب تاني. تخرج؟')) {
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

  window.QAOffline = { uid, saveDraft, getDraft, deleteDraft, enqueue, takeBack, waiting, waitingFor, send, sync, render, note, user: USER };
  started = takeHurried();
  if (USER) sync();
})();
