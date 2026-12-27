/* Service worker, part 2 (quality/pwa.py puts it after sw.js in /sw.js): visits kept on the phone, so a visit's page
   opens with no connection. The pages ask for it (offline-visits.js); the server says which visits
   (quality/offline_visits.py). Copies belong to one person: they go when someone else signs in, on signing out, and
   when the sign-in page opens. */
const VISITS_CACHE = 'qa-visits-' + VERSION;   // copies point at this version's CSS/JS, so they go together
const KEPT = '/offline/kept.json';             // what is kept: {owner, limit, days, at, visits: [{url, branch, …, savedAt}]}
const OFFLINE_LIST = '/offline/';
const isVisit = (path) => /^\/evaluations\/\d+\/$/.test(path);

async function readKept() {
  const hit = await (await caches.open(VISITS_CACHE)).match(KEPT);
  return hit ? hit.json() : null;
}
async function writeKept(kept) {
  const body = new Response(JSON.stringify(kept), { headers: { 'Content-Type': 'application/json' } });
  await (await caches.open(VISITS_CACHE)).put(KEPT, body);
}
const forgetVisits = () => caches.delete(VISITS_CACHE);

// one page kept again: 'kept', 'gone' (may not be opened any more) or 'later' (no connection, signed out …)
async function keepPage(url, cacheName = VISITS_CACHE) {
  let res;
  try {
    res = await fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Offline-Copy': '1' } });
  } catch (e) {
    return 'later';
  }
  if (res.status === 404 || res.status === 403) return 'gone';
  if (!res.ok || res.redirected) return 'later';
  await (await caches.open(cacheName)).put(url, res);
  return 'kept';
}

// what is kept for this person, after forgetting anybody else's
async function keptFor(owner) {
  const kept = await readKept();
  if (kept && kept.owner === owner) return kept;
  await forgetVisits();
  return { owner, limit: 0, at: 0, visits: [] };
}

// the visits opened on this phone, last opened first
const openedFirst = (visits) => visits.filter((v) => v.openedAt).sort((a, b) => b.openedAt - a.openedAt);

// every page asks for this; it does something only when the copies are old, or the number to keep changed
async function renewVisits({ owner, limit, hours, days }) {
  if (!limit) { await forgetVisits(); return; }
  const kept = await keptFor(owner);
  if (kept.limit === limit && kept.days === days && Date.now() - kept.at < hours * 3600 * 1000) return;
  const opened = openedFirst(kept.visits);
  let list;
  try {
    const res = await fetch('/offline/visits/?opened=' + opened.map((v) => v.id).join(','),
      { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Offline-Copy': '1' } });
    if (!res.ok || res.redirected) return;
    list = (await res.json()).visits;
  } catch (e) {
    return;
  }
  if (await keepPage(OFFLINE_LIST) !== 'kept') return;
  const before = new Map(kept.visits.map((v) => [v.id, v]));
  const now = [];
  let all = true;
  for (const visit of list) {   // one after the other: easy on the server and on a weak connection
    const old = before.get(visit.id);
    const result = await keepPage(visit.url);
    if (result === 'kept') now.push({ ...visit, savedAt: Date.now(), openedAt: old && old.openedAt });
    else if (result === 'later') { all = false; if (old) now.push(old); }
  }
  // cut off half way: `at` stays old, so the next page tries again
  await saveVisits({ owner, limit, days, at: all ? Date.now() : 0, visits: now });
}

// writes the list and drops the pages that aren't on it
async function saveVisits(kept) {
  await writeKept(kept);
  const keep = new Set([KEPT, OFFLINE_LIST, ...kept.visits.map((v) => v.url)]);
  const cache = await caches.open(VISITS_CACHE);
  for (const req of await cache.keys()) {
    if (!keep.has(new URL(req.url).pathname)) await cache.delete(req);
  }
}

// a visit was opened with a connection: keep it as it is now, in place of the oldest one when there are enough
async function visitOpened({ owner, limit, visit }) {
  if (!limit || !isVisit(visit.url)) return;
  const kept = await keptFor(owner);
  if (await keepPage(visit.url) !== 'kept') return;
  const now = { ...visit, savedAt: Date.now(), openedAt: Date.now() };
  const rest = kept.visits.filter((v) => v.id !== visit.id);
  const others = rest.filter((v) => !v.openedAt).sort((a, b) => (a.date < b.date ? 1 : -1));
  await saveVisits({ ...kept, visits: [now, ...openedFirst(rest), ...others].slice(0, limit) });
}

// answers saved with no connection were uploaded: the copy from before them is old
async function visitChanged({ url }) {
  const kept = await readKept();
  const visit = kept && kept.visits.find((v) => v.url === url);
  if (visit && await keepPage(url) === 'kept') {
    visit.savedAt = Date.now();
    visit.to_verify = 0;   // counted again at the next renewal
    kept.at = 0;
    await writeKept(kept);
  }
}

// someone signed out: the visits, the corrective actions (sw-capa.js) and the pages asked for ahead (sw-ahead.js)
function forgetPages() {
  ahead.clear();
  return Promise.all([forgetVisits(), forgetCapa()]);
}
const PAGE_JOBS = { 'renew-visits': renewVisits, 'visit-opened': visitOpened, 'visit-changed': visitChanged,
  'clear-forms': forgetPages };   // signing out
let pageJobs = Promise.resolve();   // one job at a time: they write the same lists
self.addEventListener('message', (event) => {
  const msg = event.data || {};
  if (!Object.hasOwn(PAGE_JOBS, msg.type)) return;
  pageJobs = pageJobs.then(() => PAGE_JOBS[msg.type](msg)).catch(() => {});
  event.waitUntil(pageJobs);
});

// with no connection (called by sw.js): the visit's copy, else the list of what is kept; undefined when nothing is
async function keptPage(path) {
  const kept = await readKept();
  if (!kept) return undefined;
  // too old («الإعدادات العامة»): this phone may have been away since the person lost the permission
  const old = (at) => Date.now() - (at || 0) > (kept.days || 14) * 864e5;
  if (kept.visits.every((v) => old(v.savedAt)) && old(kept.at)) { await forgetVisits(); return undefined; }
  const cache = await caches.open(VISITS_CACHE);
  const visit = isVisit(path) && kept.visits.find((v) => v.url === path);
  return (visit && !old(visit.savedAt) && await cache.match(path)) || cache.match(OFFLINE_LIST);
}
