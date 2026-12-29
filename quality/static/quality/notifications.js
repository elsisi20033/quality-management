/* The notifications page: mark as read / unread and delete, with the buttons, or by a swipe on a phone (right = read,
   left = delete). While «النتيجة تظهر على طول» is on (data-instant) the row changes at once and the server is told
   behind it; if it couldn't be told, the row goes back as it was and the person is told. While it is off the row changes
   after the server's answer. */
(function () {
  const list = document.getElementById('notifList');
  const csrf = document.querySelector('input[name=csrfmiddlewaretoken]').value;
  const readAll = document.getElementById('readAll'), bulk = document.querySelector('.notif-bulk');
  const instant = 'instant' in list.dataset;
  let last = Promise.resolve();   // the requests go one after the other, so the last press is what the server keeps
  let waiting = 0;                // how many didn't come back yet
  const bellNumber = () => parseInt((document.querySelector('[data-bell] b') || {}).textContent, 10) || 0;
  let unread = bellNumber();      // the bell's number as the server last said it

  /* ---------- telling the server ---------- */
  async function post(url) {
    // keepalive: it arrives even if the person leaves the page at once
    const res = await fetch(url, { method: 'POST', headers: { 'X-CSRFToken': csrf, 'X-Requested-With': 'fetch' }, credentials: 'same-origin', keepalive: true });
    if (!res.ok || res.redirected) throw new Error('not saved');
    unread = (await res.json()).unread;
  }

  // `show` makes the change on the page, `back` undoes it
  function change(url, show, back, problem) {
    if (instant) show();
    waiting += 1;
    const mine = last.then(() => post(url));
    last = mine.then(() => { if (!instant) show(); }, () => {
      if (instant) back();
      window.QAToast(problem, 'error');
    }).then(() => {
      waiting -= 1;
      if (!waiting) window.QALive.bell(unread);   // the server's own number, once nothing is on its way
      sync();
    });
    return last;
  }

  /* ---------- what the page shows ---------- */
  // «علّم الكل مقروء» is only clickable while something on the page is unread, and follows every change made here
  function sync() {
    const any = !!list.querySelector('.notif-row:not(.gone)');
    readAll.querySelector('button').disabled = !list.querySelector('.notif-row:not(.gone) .notif.new');
    list.hidden = bulk.hidden = !any;
    document.getElementById('notifEmpty').hidden = any;
  }

  const isRead = (row) => !row.querySelector('.notif').classList.contains('new');

  // the bell's number, before the server says it
  function bellBy(difference) {
    if (instant) window.QALive.bell(Math.max(0, bellNumber() + difference));
  }

  function setRead(row, read) {
    if (isRead(row) !== read) bellBy(read ? -1 : 1);
    const button = row.querySelector('[data-act=toggle]'), form = button.form;
    row.querySelector('.notif').classList.toggle('new', !read);
    form.action = form.action.replace(/\/(un)?read\/$/, read ? '/unread/' : '/read/');
    button.textContent = read ? '↺' : '✓';
    button.title = read ? 'علّمه مش مقروء' : 'علّمه مقروء';
    button.setAttribute('aria-label', button.title);
    row.querySelector('.nr-read').textContent = '✓ ' + (read ? 'مش مقروء' : 'مقروء');
    sync();
  }

  /* ---------- the three changes ---------- */
  function toggle(row) {
    const read = !isRead(row);
    change(row.querySelector('[data-act=toggle]').form.action, () => setRead(row, read), () => setRead(row, !read),
      'مقدرناش نحفظ، جرّب تاني.');
  }

  function remove(row) {
    if (row.classList.contains('gone')) return;   // a second press while it goes
    const wasNew = !isRead(row);
    change(row.querySelector('[data-act=delete]').form.action, () => {
      row.classList.add('gone');
      if (wasNew) bellBy(-1);
      setTimeout(sync, 220);   // after it closed
    }, () => {
      row.classList.remove('gone');
      row.querySelector('.notif').style.transform = '';
      if (wasNew) bellBy(1);
    }, 'مقدرناش نمسح التنبيه، جرّب تاني.').then(() => {
      if (row.classList.contains('gone')) setTimeout(() => { row.remove(); sync(); }, 220);
      else row.querySelector('.notif').style.transform = '';
    });
  }

  readAll.addEventListener('submit', (e) => {
    e.preventDefault();
    const rows = [...list.querySelectorAll('.notif-row')].filter((row) => !isRead(row));
    if (!rows.length) return;
    readAll.querySelector('button').disabled = true;
    change(readAll.action, () => rows.forEach((row) => setRead(row, true)), () => rows.forEach((row) => setRead(row, false)),
      'مقدرناش نحفظ، جرّب تاني.');
  });

  list.addEventListener('submit', (e) => {
    const button = e.target.querySelector('[data-act]');
    if (!button) return;
    e.preventDefault();
    const row = e.target.closest('.notif-row');
    if (button.dataset.act === 'delete') remove(row); else toggle(row);
  });
  document.addEventListener('fresh', sync);   // new ones were just shown (live.js)

  /* ---------- swipe ---------- */
  let row = null, box = null, x0 = 0, y0 = 0, dx = 0, swiping = false;
  list.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'mouse' || e.target.closest('.nr-acts')) return;
    row = e.target.closest('.notif-row');
    if (!row) return;
    box = row.querySelector('.notif'); x0 = e.clientX; y0 = e.clientY; dx = 0; swiping = false;
  });
  list.addEventListener('pointermove', (e) => {
    if (!row) return;
    dx = e.clientX - x0;
    if (!swiping) {
      const dy = Math.abs(e.clientY - y0);
      if (dy > 12 && dy > Math.abs(dx)) { row = null; return; }   // scrolling the page
      if (Math.abs(dx) < 12) return;
      swiping = true; box.style.transition = 'none';
    }
    row.classList.toggle('to-del', dx < 0); row.classList.toggle('to-read', dx > 0);
    box.style.transform = 'translateX(' + dx + 'px)';
  });
  function end(e) {
    if (!row) return;
    const swiped = row, limit = Math.min(110, row.offsetWidth * 0.3);
    row = null; box.style.transition = '';
    if (!swiping) return;
    const far = e.type === 'pointerup' && Math.abs(dx) > limit;
    if (far && window.QAHaptic) window.QAHaptic('tap');
    if (far && dx < 0) { box.style.transform = 'translateX(-110%)'; remove(swiped); }
    else { box.style.transform = ''; if (far) toggle(swiped); }
    setTimeout(() => swiped.classList.remove('to-del', 'to-read'), 220);
  }
  list.addEventListener('pointerup', end);
  list.addEventListener('pointercancel', end);
  // a swipe is not a tap: don't follow the link
  list.addEventListener('click', (e) => { if (swiping && e.target.closest('.nr-text')) { e.preventDefault(); swiping = false; } }, true);
})();
