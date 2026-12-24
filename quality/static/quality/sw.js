/* Service worker (served at /sw.js by quality/pwa.py — placeholders are filled in there).
   - App files (CSS/JS/icons/fonts): from the phone first, refreshed in the background.
   - Pages: always from the network; with no connection the evaluation form opens from an empty copy
     per branch kept on the phone (asked for by offline.js), and so does the new-complaint form; a visit's page opens
     from its copy, and everything else shows the list of visits kept on the phone (sw-visits.js).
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
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith('qa-') && k !== STATIC_CACHE && k !== FORMS_CACHE && k !== VISITS_CACHE)
      .map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// one empty copy per branch and report (quality evaluation / weekly maintenance report)
const COMPLAINT_FORM = '/complaints/new/';
function formKey(url) {
  const u = new URL(url, self.location.origin);
  if (u.pathname === COMPLAINT_FORM) return COMPLAINT_FORM;
  const r = u.searchParams.get('report');
  const kind = r === 'maintenance' || r === 'visit' ? '&report=' + r : '';
  return '/evaluate/?branch=' + (u.searchParams.get('branch') || '') + kind;
}

self.addEventListener('message', (event) => {
  const msg = event.data || {};
  if (msg.type === 'cache-forms' && Array.isArray(msg.urls)) {
    const start = msg.fresh ? caches.delete(FORMS_CACHE) : Promise.resolve();
    event.waitUntil(start.then(() => caches.open(FORMS_CACHE)).then((cache) => Promise.allSettled(msg.urls.map(async (url) => {
      const res = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
      // only a real form page (not the login page after a lost session)
      const path = new URL(res.url).pathname;
      if (res.ok && !res.redirected && (path === '/evaluate/' || path === COMPLAINT_FORM)) await cache.put(formKey(url), res);
    }))));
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
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.origin === self.location.origin && url.pathname.startsWith('/static/')) {
    event.respondWith(fromCacheThenRefresh(event, STATIC_CACHE));
    return;
  }
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    event.respondWith(fromCacheThenRefresh(event, STATIC_CACHE));
    return;
  }
  if (req.mode !== 'navigate' || url.origin !== self.location.origin) return;

  event.respondWith(fetch(req).then((res) => {
    // the sign-in page: whoever was here is signed out (also from another device, or stopped), so their visits
    // and empty forms go
    if (res.ok && url.pathname === '/login/') event.waitUntil(Promise.all([forgetVisits(), caches.delete(FORMS_CACHE)]));
    return res;
  }).catch(async () => {
    const forms = await caches.open(FORMS_CACHE);
    if (url.pathname === COMPLAINT_FORM) {
      const hit = await forms.match(COMPLAINT_FORM);
      if (hit) return hit;
    }
    if (url.pathname === '/evaluate/' || url.pathname === '/') {
      const blank = url.pathname === '/evaluate/' ? formKey(new URL('/evaluate/?report=' + (url.searchParams.get('report') || ''), url)) : '/evaluate/?branch=';
      const hit = (url.pathname === '/evaluate/' && await forms.match(formKey(url))) || await forms.match(blank)
        || (url.searchParams.get('report') !== 'visit' && await forms.match('/evaluate/?branch='));
      if (hit) return hit;
    }
    return (await keptPage(url.pathname)) || offlinePage();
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
