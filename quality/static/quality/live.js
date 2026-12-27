/* A page while it stays open. Once a minute it tells the server the person is still here (who is online, on the users
   page), and the answer says what is new (quality/live/numbers.py). The bell's number changes in its place. New rows of a
   list on the page wait behind a button at the top, «وصل 2 جداد، اعرضهم», so nothing moves under the hand; pressing it
   puts them in their places, marked «جديد». A row that was there isn't touched: what is typed or open in it stays.

   In a template:
   - data-fresh="<name>": the list; its rows are the elements right inside it that have data-fresh-id.
     With data-fresh-from="<address>" the whole of it comes again from that address (it has no forms to keep).
   - data-fresh-copy="<any name>": a part around the list that changes with it (a count, «مفيش حاجة مستنياك» …). */
(function () {
  const { url, seconds } = document.currentScript.dataset;
  const ONE = 'وصل واحد جديد، اعرضه', MANY = 'وصل # جداد، اعرضهم', CHANGED = 'القايمة اتغيّرت، حدّثها';
  let changed = [];   // the lists that aren't as the page shows them: [{ box, fresh: [the new ids] }]
  let pill = null;    // the button, made the first time it is needed
  let asked = 0;      // when the server was last asked

  /* ---------- asking ---------- */
  async function beat() {
    const token = document.querySelector('[name=csrfmiddlewaretoken]');
    if (document.visibilityState !== 'visible' || !navigator.onLine || !token) return;
    asked = Date.now();
    const body = new FormData();
    body.append('page', location.pathname + location.search);
    document.querySelectorAll('[data-fresh]').forEach((box) => body.append('list', box.dataset.fresh));
    try {
      const res = await fetch(url, { method: 'POST', body, headers: { 'X-CSRFToken': token.value }, credentials: 'same-origin' });
      if (res.status === 200 && !res.redirected) compare(await res.json());   // 204: the setting is off
    } catch (e) { /* no connection: the next time */ }
  }

  const ids = (box) => [...box.querySelectorAll('[data-fresh-id]')].map((row) => row.dataset.freshId);

  function compare(now) {
    bell(now.unread);
    changed = [];
    document.querySelectorAll('[data-fresh]').forEach((box) => {
      const there = now.lists[box.dataset.fresh], here = ids(box);
      if (!there) return;
      const fresh = there.filter((id) => !here.includes(id));
      if (fresh.length || here.some((id) => !there.includes(id))) changed.push({ box, fresh });
    });
    offer();
  }

  // the number on the bell, and on the app's icon where the phone shows one
  function bell(unread) {
    const link = document.querySelector('[data-bell]');
    if (link) {
      const number = link.querySelector('b') || document.createElement('b');
      number.className = 'num';
      number.textContent = unread;
      if (unread) link.append(number); else number.remove();
      link.classList.toggle('has', unread > 0);
      link.setAttribute('aria-label', 'التنبيهات' + (unread ? ' (' + unread + ' جديد)' : ''));
    }
    if (navigator.setAppBadge) (unread ? navigator.setAppBadge(unread) : navigator.clearAppBadge()).catch(() => {});
  }

  /* ---------- the button ---------- */
  function offer() {
    if (!pill && !changed.length) return;
    if (!pill) {
      const place = document.createElement('div');
      place.className = 'fresh-place';
      place.setAttribute('role', 'status');   // a screen reader says it
      pill = document.createElement('button');
      pill.type = 'button';
      pill.className = 'fresh-pill';
      pill.addEventListener('click', bring);
      place.append(pill);
      document.body.append(place);
    }
    pill.hidden = !changed.length;
    if (!changed.length) return;
    const first = changed.find((c) => c.fresh.length) || changed[0];
    const count = changed.reduce((sum, c) => sum + c.fresh.length, 0);
    const [before, after] = (count > 1 ? first.box.dataset.freshMany || MANY : count ? first.box.dataset.freshOne || ONE : CHANGED).split('#');
    const text = document.createElement('span');
    text.append(before);
    if (after !== undefined) {
      const number = document.createElement('bdi');
      number.className = 'num';
      number.textContent = count;
      text.append(number, after);
    }
    pill.replaceChildren(text);
  }

  /* ---------- showing what is new ---------- */
  async function bring() {
    pill.disabled = true;
    try {
      const pages = {};
      for (const { box, fresh } of changed) {
        const from = box.dataset.freshFrom || location.href;
        pages[from] = pages[from] || await page(from);
        const now = pages[from].querySelector('[data-fresh="' + box.dataset.fresh + '"]')
          || (box.dataset.freshFrom ? pages[from].body : null);
        if (!now) throw new Error('the list is not there');
        now.querySelectorAll('[data-fresh-id]').forEach((row) => { if (fresh.includes(row.dataset.freshId)) mark(row); });
        if (box.dataset.freshFrom) box.replaceChildren(...now.childNodes); else merge(box, now);
      }
      if (pages[location.href]) copyParts(pages[location.href]);
      const first = document.querySelector('.fresh');
      if (first) first.scrollIntoView({ block: 'center' });
      changed = [];
      pill.hidden = true;
      document.dispatchEvent(new CustomEvent('fresh'));   // for a page's own script (notifications.html, ahead.js)
    } catch (e) {
      window.QAToast('مقدرناش نجيب الجديد، جرّب تاني.', 'error');
    }
    pill.disabled = false;
  }

  async function page(from) {
    const res = await fetch(from, { credentials: 'same-origin' });
    if (!res.ok || res.redirected) throw new Error('not the page');
    return new DOMParser().parseFromString(await res.text(), 'text/html');
  }

  function mark(row) {
    row.classList.add('fresh');
    const word = document.createElement('span');
    word.className = 'badge fresh-word';
    word.textContent = 'جديد';
    (row.querySelector('[data-fresh-mark]') || row).append(' ', word);
  }

  // puts the new rows in their places and takes away the ones that are gone; the others stay as they are
  function merge(box, now) {
    const rows = [...now.children].filter((row) => row.dataset.freshId);
    const here = new Map([...box.children].filter((row) => row.dataset.freshId).map((row) => [row.dataset.freshId, row]));
    const there = new Set(rows.map((row) => row.dataset.freshId));
    here.forEach((row, id) => { if (!there.has(id)) row.remove(); });
    let after = null;   // from the last row to the first, so the one that comes after is always in its place
    rows.reverse().forEach((row) => {
      const old = here.get(row.dataset.freshId);
      if (!old) box.insertBefore(row, after);
      after = old || row;
    });
  }

  function copyParts(now) {
    document.querySelectorAll('[data-fresh-copy]').forEach((old) => {
      const part = now.querySelector('[data-fresh-copy="' + old.dataset.freshCopy + '"]');
      if (!part) return;
      const open = [...old.querySelectorAll('details[open]')].map((fold) => fold.dataset.key);
      part.querySelectorAll('details[data-key]').forEach((fold) => { fold.open = open.includes(fold.dataset.key); });
      old.replaceWith(part);
    });
  }

  /* ---------- when ---------- */
  setInterval(beat, (Number(seconds) || 60) * 1000);
  document.addEventListener('visibilitychange', beat);                         // back to the app
  addEventListener('pageshow', (e) => { if (e.persisted) beat(); });           // the phone's back button: an old page
  if (document.body.dataset.ahead) beat();   // this page was asked for before the tap: say it is open now
  if (navigator.serviceWorker) {             // a phone notification came: don't wait for the minute
    navigator.serviceWorker.addEventListener('message', (e) => {
      if (e.data && e.data.type === 'news' && Date.now() - asked > 3000) beat();
    });
  }
  const link = document.querySelector('[data-bell]');
  if (link) bell(parseInt(link.textContent, 10) || 0);   // the app's icon shows the same number as the bell
  window.QALive = { beat, bell };
})();
