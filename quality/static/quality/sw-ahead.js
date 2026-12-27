/* Service worker, part 3 (quality/pwa.py puts it after the others in /sw.js): the few pages asked for before the tap
   (ahead.js). They are kept in memory only; each is shown once, within a minute. Anything that is sent (approved,
   saved, signed out …) drops them all, as what they show may have changed. */
const AHEAD_LASTS = 60 * 1000;
const AHEAD_MOST = 10;
const ahead = new Map();   // address -> { at, page: the answer once it comes, or null when it is no use }

function askAhead(urls) {
  return Promise.all(urls.map((url) => {
    const old = ahead.get(url);
    if (old && Date.now() - old.at < AHEAD_LASTS) return old.page;
    const page = fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Page-Ahead': '1' } })
      .then((res) => (res.ok && !res.redirected ? res : null)).catch(() => null);
    ahead.set(url, { at: Date.now(), page });
    if (ahead.size > AHEAD_MOST) ahead.delete(ahead.keys().next().value);
    return page;
  }));
}

// the page kept for this request (a promise, null when it turned out to be no use), or undefined
function takeAhead(req) {
  const url = req.url.split('#')[0];
  const kept = ahead.get(url);
  ahead.delete(url);
  const again = req.cache === 'reload' || req.cache === 'no-cache';   // the person asked for a refresh
  return kept && !again && Date.now() - kept.at < AHEAD_LASTS ? kept.page : undefined;
}

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'ahead' && Array.isArray(event.data.urls)) event.waitUntil(askAhead(event.data.urls));
});
