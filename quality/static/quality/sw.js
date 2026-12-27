/* Service worker (served at /sw.js by quality/pwa.py — placeholders are filled in there).
   - App files (CSS/JS/icons/fonts): from the phone first, refreshed in the background.
   - Pages: always from the network; with no connection the evaluation form opens from an empty copy
     per branch kept on the phone (asked for by offline.js), and so does the new-complaint form; a visit's page opens
     from its copy (sw-visits.js), a corrective action's page too, with its small photos (sw-capa.js), and everything else
     shows the list of what is kept on the phone.
   Saved evaluations and complaints are never stored here: drafts and the upload queue are in IndexedDB (offline.js). */
const VERSION = '__VERSION__';
const STATIC_CACHE = 'qa-static-' + VERSION;
const FORMS_CACHE = 'qa-forms-' + VERSION;   // forms point at this version's CSS/JS, so they go together
const PRECACHE = __PRECACHE__;

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(STATIC_CACHE)
    .then((c) => Promise.allSettled(PRECACHE.map((u) => c.add(u))))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith('qa-') && ![STATIC_CACHE, FORMS_CACHE, VISITS_CACHE, CAPA_CACHE].includes(k))
      .map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// one empty copy per branch and report, whatever the reports are. With no `report` in the address it is the
// person's first report, as the server answers (views/entry_page.py).
const COMPLAINT_FORM = '/complaints/new/';
const evaluateKey = (branch, report) => '/evaluate/?branch=' + (branch || '') + (report ? '&report=' + encodeURIComponent(report) : '');
function formKey(url) {
  const u = new URL(url, self.location.origin);
  if (u.pathname === COMPLAINT_FORM) return COMPLAINT_FORM;
  return evaluateKey(u.searchParams.get('branch'), u.searchParams.get('report'));
}

// keeps the forms that are missing or older than `hours`, so a job that was cut off goes on where it stopped.
// `limit`: the server makes a person wait after this many pages a minute («الحماية وسجل الدخول»): a third of it at once,
// then a third of it a minute.
async function cacheForms({ urls, wipe, hours, limit }) {
  if (wipe) await caches.delete(FORMS_CACHE);
  const cache = await caches.open(FORMS_CACHE);
  const wanted = new Set(urls.map(formKey));
  for (const req of await cache.keys()) {   // a report or a branch that is no longer this person's
    const u = new URL(req.url);
    if (!wanted.has(u.pathname + u.search)) await cache.delete(req);
  }
  let asked = 0;
  for (const url of urls) {
    const old = await cache.match(formKey(url));
    if (old && Date.now() - Date.parse(old.headers.get('Date')) < hours * 3600 * 1000) continue;
    asked += 1;
    if (asked > limit / 3) await new Promise((next) => setTimeout(next, 180000 / limit));
    const res = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });   // no connection: stops here
    if (res.redirected || res.status === 429) return;   // signed out, or asked to wait: the next page goes on
    if (res.ok) await cache.put(formKey(url), res);
  }
}

// the kept form for this address; never another report's form in its place
async function keptForm(url) {
  const forms = await caches.open(FORMS_CACHE);
  if (url.pathname === COMPLAINT_FORM) return forms.match(COMPLAINT_FORM);
  const report = url.searchParams.get('report');
  for (const branch of [url.searchParams.get('branch'), '']) {   // the branch isn't kept: the form to pick one
    const hit = await forms.match(evaluateKey(branch, report));
    if (hit) return hit;
    const first = report && await forms.match(evaluateKey(branch, ''));   // the first report is kept without its name
    if (first && (await first.clone().text()).includes('data-report="' + report + '"')) return first;
  }
  return undefined;
}

let formJobs = Promise.resolve();   // one job at a time
self.addEventListener('message', (event) => {
  const msg = event.data || {};
  if (msg.type === 'cache-forms' && Array.isArray(msg.urls)) {
    formJobs = formJobs.then(() => cacheForms(msg)).catch(() => {});
    event.waitUntil(formJobs);
  } else if (msg.type === 'clear-forms') {
    event.waitUntil(caches.delete(FORMS_CACHE));
  }
});

const OFFLINE_PAGE = `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>مفيش نت | إدارة الجودة</title>
<style>body{font-family:system-ui,sans-serif;background:#f3f5f9;color:#0f1b2d;display:grid;place-items:center;min-height:100vh;margin:0}
.c{background:#fff;border-radius:18px;padding:28px;max-width:340px;text-align:center;box-shadow:0 4px 16px rgba(16,24,40,.08)}
a{display:inline-block;margin-top:14px;background:#0d7f63;color:#fff;padding:10px 18px;border-radius:12px;text-decoration:none;font-weight:700}</style>
</head><body><div class="c"><div style="font-size:40px">📶</div><h2>مفيش نت دلوقتي</h2>
<p>الصفحة دي محتاجة نت. تقدر تعمل تقييم جديد عادي، وهيتحفظ على الموبايل ويترفع لوحده لما النت يرجع.</p>
<a href="/evaluate/">تقييم جديد</a></div></body></html>`;

function offlinePage() {
  return new Response(OFFLINE_PAGE, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

async function fromCacheThenRefresh(event, cacheName) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(event.request);
  const refresh = fetch(event.request).then((res) => {
    if (res && (res.ok || res.type === 'opaque')) cache.put(event.request, res.clone());
    return res;
  }).catch(() => hit);
  if (hit) { event.waitUntil(refresh.catch(() => {})); return hit; }
  return refresh;
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== 'GET') {
    if (url.pathname !== '/presence/') ahead.clear();   // something was sent: pages asked for before it are old (sw-ahead.js)
    return;
  }

  if (url.origin === self.location.origin && url.pathname.startsWith('/static/')) {
    event.respondWith(fromCacheThenRefresh(event, STATIC_CACHE));
    return;
  }
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    event.respondWith(fromCacheThenRefresh(event, STATIC_CACHE));
    return;
  }
  if (url.origin === self.location.origin && url.pathname.startsWith('/media/') && url.searchParams.has('small')) {
    event.respondWith(fetch(req).catch(async () => (await keptPhoto(url)) || Response.error()));
    return;
  }
  if (req.mode !== 'navigate' || url.origin !== self.location.origin) return;

  const kept = takeAhead(req);
  event.respondWith((kept ? kept.then((page) => page || fetch(req)) : fetch(req)).then((res) => {
    // the sign-in page: whoever was here is signed out (also from another device, or stopped), so their pages and
    // empty forms go
    if (res.ok && url.pathname === '/login/') event.waitUntil(Promise.all([forgetPages(), caches.delete(FORMS_CACHE)]));
    return res;
  }).catch(async () => {
    if ([COMPLAINT_FORM, '/evaluate/', '/'].includes(url.pathname)) {
      const hit = await keptForm(url);
      if (hit) return hit;
    }
    return (await keptCapaPage(url.pathname)) || (await keptPage(url.pathname)) || (await keptCapaList()) || offlinePage();
  }));
});

// ---------- phone notifications (Web Push, sent by quality/push.py) ----------
self.addEventListener('push', (event) => {
  let msg = {};
  try { msg = event.data ? event.data.json() : {}; } catch (e) { msg = { body: event.data ? event.data.text() : '' }; }
  const jobs = [self.registration.showNotification(msg.title || 'إدارة الجودة', {
    body: msg.body || 'عندك تنبيه جديد',
    tag: msg.tag || undefined,
    data: { url: msg.url || '/notifications/' },
    icon: '/brand/icon-192.png',
    badge: '/brand/icon-192.png',
    lang: 'ar',
    dir: 'rtl',
  })];
  // the number on the app's icon (Android/iPhone home screen app), same as the bell
  if (typeof msg.unread === 'number' && self.navigator && 'setAppBadge' in self.navigator) {
    jobs.push((msg.unread ? self.navigator.setAppBadge(msg.unread) : self.navigator.clearAppBadge()).catch(() => {}));
  }
  jobs.push(capaNews().catch(() => {}));
  // an open page asks what is new now, not at the next minute (live.js)
  jobs.push(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((open) => open.forEach((page) => page.postMessage({ type: 'news' }))));
  event.waitUntil(Promise.all(jobs));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || '/notifications/', self.location.origin).href;
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    const win = wins.find((w) => new URL(w.url).origin === self.location.origin);
    if (win) return win.focus().then((w) => (w || win).navigate(target)).catch(() => self.clients.openWindow(target));
    return self.clients.openWindow(target);
  }));
});

// the browser replaced this phone's subscription: tell the app the new one
self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil(fetch('/push/key/', { credentials: 'same-origin' }).then((r) => r.json()).then((d) => {
    const key = Uint8Array.from(atob(d.key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - d.key.length % 4) % 4)), (c) => c.charCodeAt(0));
    return self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  }).then(() => {}).catch(() => {}));
});
