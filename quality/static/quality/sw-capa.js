/* Service worker, part 4 (quality/pwa.py puts it after sw-visits.js in /sw.js): the corrective actions this person has to
   write now, kept on the phone with the small photos in them, so their pages open with no connection. The pages ask for it
   (offline-visits.js); the server says which ones (quality/offline_visits.py). They go when the visits' copies go: when
   someone else signs in, on signing out, and when the sign-in page opens.
   What is written in a page is not here: capa-offline.js keeps it. */
const CAPA_CACHE = 'qa-capa-' + VERSION;
const CAPA_KEPT = '/offline/capa.json';   // {owner, limit, hours, days, at, known: [addresses], pages: [{url, branch, stage, …, savedAt, photos}]}
const SMALL_PHOTO = /src="(\/media\/[^"]+\?small=1)"/g;
const HOUR = 3600 * 1000, DAY = 24 * HOUR;
const isCapa = (path) => /^\/evaluations\/\d+\/capa\/$/.test(path);
const forgetCapa = () => caches.delete(CAPA_CACHE);

async function readCapa() {
  const hit = await (await caches.open(CAPA_CACHE)).match(CAPA_KEPT);
  return hit ? hit.json() : null;
}

// writes the list, and drops the pages and photos that aren't on it
async function saveCapa(kept) {
  const cache = await caches.open(CAPA_CACHE);
  await cache.put(CAPA_KEPT, new Response(JSON.stringify(kept), { headers: { 'Content-Type': 'application/json' } }));
  const keep = new Set([CAPA_KEPT, OFFLINE_LIST, ...kept.pages.flatMap((page) => [page.url, ...page.photos])]);
  for (const req of await cache.keys()) {
    const url = new URL(req.url);
    if (!keep.has(url.pathname + url.search)) await cache.delete(req);
  }
}

// one page kept again with its photos: their addresses, 'gone' (this person doesn't write it any more) or 'later'
async function keepCapaPage(url) {
  const result = await keepPage(url, CAPA_CACHE);
  if (result !== 'kept') return result;
  const cache = await caches.open(CAPA_CACHE);
  const text = await (await cache.match(url)).text();
  if (!text.includes('id="capaInfo"')) return 'gone';   // sent already: only to be read now
  const photos = [...new Set([...text.matchAll(SMALL_PHOTO)].map((found) => found[1]))];
  for (const photo of photos) {
    if (await cache.match(photo)) continue;   // the photo at an address never changes
    await fetch(photo, { credentials: 'same-origin' }).then((res) => (res.ok && !res.redirected ? cache.put(photo, res) : null)).catch(() => {});
  }
  return photos;
}

// every page asks for this. It does something when the copies are old, the number to keep changed, or there is an action
// the phone hasn't heard of (`wanted`: the addresses in «مطلوب منك»). `now`: ask the server anyway
async function renewCapa({ owner, limit, hours, days, wanted = [], now }) {
  if (!limit) { await forgetCapa(); return; }
  let kept = await readCapa();
  if (!kept || kept.owner !== owner) { await forgetCapa(); kept = { at: 0, known: [], pages: [] }; }
  const isOld = Date.now() - kept.at > hours * HOUR;
  if (!now && !isOld && kept.limit === limit && wanted.every((url) => kept.known.includes(url))) return;
  let list;
  try {
    const res = await fetch('/offline/capa/', { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Offline-Copy': '1' } });
    if (!res.ok || res.redirected) return;
    list = (await res.json()).pages;
  } catch (e) {
    return;
  }
  const pages = [];
  let all = true;
  for (const page of list) {   // one after the other: easy on the server and on a weak connection
    const old = kept.pages.find((one) => one.url === page.url);
    if (old && old.stage === page.stage && Date.now() - old.savedAt < hours * HOUR) { pages.push(old); continue; }
    const photos = await keepCapaPage(page.url);
    if (Array.isArray(photos)) pages.push({ ...page, photos, savedAt: Date.now() });
    else if (photos === 'later') { all = false; if (old) pages.push(old); }
  }
  // the page that lists them: the visits' part has it only while it keeps visits
  if (isOld || !await (await caches.open(CAPA_CACHE)).match(OFFLINE_LIST)) await keepPage(OFFLINE_LIST, CAPA_CACHE);
  // cut off half way: `at` stays old, so the next page tries again
  await saveCapa({ owner, limit, hours, days, at: all ? Date.now() : 0, known: list.map((page) => page.url), pages });
}

// it was opened, or something in it was saved: keep it as it is now, in place of the oldest one when there are enough
async function capaOpened({ owner, limit, hours, days, page }) {
  if (!limit || !isCapa(page.url)) return;
  let kept = await readCapa();
  if (!kept || kept.owner !== owner) { await forgetCapa(); kept = { owner, limit, hours, days, at: 0, known: [], pages: [] }; }
  const photos = await keepCapaPage(page.url);
  if (photos === 'later') return;
  const others = kept.pages.filter((one) => one.url !== page.url);
  const now = Array.isArray(photos) ? [{ ...page, photos, savedAt: Date.now() }] : [];
  await saveCapa({ ...kept, pages: [...now, ...others].slice(0, limit) });
}

async function capaChanged({ owner, url }) {
  const kept = await readCapa(), page = kept && kept.owner === owner && kept.pages.find((one) => one.url === url);
  if (page) await capaOpened({ ...kept, page });
}

// a notification came: a new action may be asked for, and the phone may have no connection when its page is opened
async function capaNews() {
  const kept = await readCapa();
  if (kept) await renewCapa({ ...kept, now: true });
}

Object.assign(PAGE_JOBS, { 'renew-capa': renewCapa, 'capa-opened': capaOpened, 'capa-changed': capaChanged });

// with no connection (called by sw.js): the page's copy, and for another address the page that lists them; or undefined.
// Not those that are too old («الإعدادات العامة»): this phone may have been away since the person lost the permission
async function keptCapaPage(path) {
  const pages = await capaToOpen();
  return pages.some((page) => page.url === path) ? (await caches.open(CAPA_CACHE)).match(path) : undefined;
}
async function keptCapaList() {
  return (await capaToOpen()).length ? (await caches.open(CAPA_CACHE)).match(OFFLINE_LIST) : undefined;
}
async function capaToOpen() {
  const kept = await readCapa();
  return kept ? kept.pages.filter((page) => Date.now() - page.savedAt < (kept.days || 14) * DAY) : [];
}

const keptPhoto = async (url) => (await caches.open(CAPA_CACHE)).match(url.pathname + url.search);
