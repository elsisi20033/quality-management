// PDF and Excel reports made in the background (quality/exports/).
// A button or link with data-export="pdf" / "xlsx" (and data-source, «list» when left out) asks the server for the report instead of waiting for it:
// the person keeps working, a small box says it's being made, and when it's ready the box turns into a link
// (the bell and the phone get a notification too). Requests still being made are remembered in this browser,
// so the box comes back on the next page until the report is ready.
(function () {
  const script = document.currentScript;
  const START = script && script.dataset.start;
  const KEY = 'qa-exports';          // localStorage: [{check, title}] of requests still being made
  const EVERY = 3000;                // ask the server every 3 seconds
  if (!START) return;

  function csrf() {
    const t = document.querySelector('[name=csrfmiddlewaretoken]');
    if (t) return t.value;
    const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch (e) { return []; } }
  function keep(list) { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* private mode */ } }
  function forget(check) { keep(load().filter(j => j.check !== check)); }
  // requests whose box the person closed: no box for them again (the bell and the phone still say when it's ready)
  const closed = new Set();

  // the box at the top of the page (same look as the page's messages)
  function box(id) {
    let wrap = document.querySelector('.toasts');
    if (!wrap) { wrap = document.createElement('div'); wrap.className = 'toasts'; document.body.appendChild(wrap); }
    let el = document.getElementById(id);
    if (!el) { el = document.createElement('div'); el.id = id; wrap.appendChild(el); }
    return el;
  }
  function show(job) {
    if (closed.has(job.check)) return;
    const el = box('exp-' + job.id);
    el.className = 'toast stay exp-toast ' + (job.status === 'done' ? 'success' : job.status === 'failed' ? 'error' : 'info');
    el.replaceChildren();
    const text = document.createElement('span');
    if (job.status === 'done') text.textContent = '✅ التقرير جاهز (' + job.fmt + ')';
    else if (job.status === 'failed') text.textContent = '⚠️ التقرير محصلش، جرّب تطلبه تاني';
    else text.textContent = '⏳ بنجهّز التقرير (' + job.fmt + ')… كمّل شغلك، وهيوصلك تنبيه أول ما يجهز';
    el.appendChild(text);
    const a = document.createElement('a');
    a.href = job.status === 'done' ? job.file : job.page;
    a.textContent = job.status === 'done' ? 'افتحه' : 'تقاريري';
    if (job.status === 'done' && job.fmt === 'PDF') a.target = '_blank';
    el.appendChild(a);
    el.setAttribute('role', 'status');
    const x = document.createElement('button');
    x.type = 'button'; x.textContent = '×'; x.setAttribute('aria-label', 'اقفل');
    x.addEventListener('click', () => { el.remove(); closed.add(job.check); forget(job.check); });
    el.appendChild(x);
  }

  function follow(check) {
    if (closed.has(check)) return;   // closed by the person: stop following it
    fetch(check, { credentials: 'same-origin' }).then(r => r.ok ? r.json() : Promise.reject(r.status)).then(job => {
      show(job);
      if (job.status === 'done' || job.status === 'failed') forget(check);
      else setTimeout(() => follow(check), EVERY);
    }).catch(status => {
      if (status === 404) forget(check);              // deleted or not this person's
      else setTimeout(() => follow(check), EVERY * 3);  // offline for a moment: try again later
    });
  }

  function ask(source, fmt, params) {
    const body = new FormData();
    body.append('source', source); body.append('fmt', fmt);
    params.forEach((v, k) => { if (k !== 'csrfmiddlewaretoken') body.append(k, v); });
    return fetch(START, { method: 'POST', body, credentials: 'same-origin',
                          headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch' } })
      .then(r => r.ok || r.status === 429 ? r.json() : Promise.reject(r.status)).then(job => {
        if (!job.check) { alert(job.error); return; }   // too many of this person's reports are waiting
        keep(load().concat([{ check: job.check }]));
        show(job);
        setTimeout(() => follow(job.check), EVERY);
      });
  }

  document.addEventListener('click', e => {
    const el = e.target.closest('[data-export]');
    if (!el) return;
    let params;
    if (el.form) params = new FormData(el.form);
    else if (el.href) params = new URL(el.href, location.href).searchParams;
    else return;
    e.preventDefault();
    el.disabled = true;
    // when asking fails (offline, an old page), fall back to making it while the person waits, as before
    ask(el.dataset.source || 'list', el.dataset.export, params).catch(() => { if (el.form) el.form.requestSubmit(el); else location.href = el.href; })
      .finally(() => { el.disabled = false; });
  });

  // requests from an earlier page that aren't ready yet
  load().forEach(j => follow(j.check));

  // «تقاريري»: look again in a few seconds while a report isn't ready
  const page = document.getElementById('exportsPage');
  if (page && page.dataset.busy) setTimeout(() => location.reload(), EVERY * 2);
})();
