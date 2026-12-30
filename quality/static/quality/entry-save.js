/* The «new report» form, part 3 of 3: drafts kept on the phone as you go, the night visit box, the phone's
   location, and saving with or without a connection. Part 1 is entry.js, part 2 entry-photos.js. */
(function () {
  const E = window.QAEntry;
  const { $, fold, items, needsNote, openNote, syncFoldAll, toast, update, photoApi } = E;

  /* ---------- drafts on the phone + saving with or without a connection ---------- */
  const Q = window.QAOffline;
  const form = $('f');
  const params = new URLSearchParams(location.search);
  // opened from the phone's empty copy with no connection: take the date from the address
  if (params.get('date') && $('date').value !== params.get('date')) $('date').value = params.get('date');

  // a new quality visit: the «night visit» box follows the phone's clock (the night hours of «الإعدادات العامة»), also on the offline copy
  const nightBox = $('night');
  if (nightBox && nightBox.hasAttribute('data-auto')) {
    const h = new Date().getHours();
    const from = Number(nightBox.dataset.from), to = Number(nightBox.dataset.to);
    nightBox.checked = from <= to ? h >= from && h < to : h >= from || h < to;   // may go past midnight: 20 to 3
  }

  let clientId = Q ? Q.uid() : '';
  const branchName = () => { const o = $('branch').selectedOptions[0]; return o ? o.textContent.trim() : ''; };
  const report = form.dataset.report || 'quality';
  // each report's drafts are kept apart from the other reports of the same branch and day,
  // and a night quality visit from the day's visit of the same branch
  const isNight = () => !!(nightBox && nightBox.checked);
  const DRAFT_PREFIX = { quality: '', maintenance: 'm|', visit: 'v|' };   // any other report: its key
  const plainKey = () => $('branch').value + '|' + $('date').value;
  const draftKey = (night = isNight()) => (DRAFT_PREFIX[report] ?? report + '|') + plainKey()
    + (report === 'quality' && night ? '|n' : '');

  // a branch has one quality visit by day and one at night. On a saved visit the box switches to the day's other
  // visit (a new one, or the one saved); its own mark is changed from its page. On a new visit it sets the mark,
  // unless the other visit is already saved with it: then it offers to open that one.
  const opened = form.querySelector('[name="evaluation"]');
  const editing = () => !!(opened && opened.value);
  const goTo = (night) => {
    location.href = '?branch=' + encodeURIComponent($('branch').value) + '&date=' + encodeURIComponent($('date').value)
      + '&night=' + (night ? '1' : '0');
  };
  if (nightBox) nightBox.addEventListener('change', () => {
    if (editing()) { goTo(nightBox.checked); return; }
    const taken = nightBox.dataset.otherNight;
    if (taken !== undefined && (taken === '1') === nightBox.checked) {
      const name = nightBox.checked ? 'زيارة ليلية' : 'زيارة نهارية';
      if (confirm('فيه ' + name + ' محفوظة للفرع ده في اليوم ده. تفتحها تعدّلها؟')) { goTo(nightBox.checked); return; }
      nightBox.checked = !nightBox.checked;
      return;
    }
    // the draft follows the box: drop the one kept under the other mark
    if (Q && $('branch').value && $('date').value) Q.deleteDraft(draftKey(!nightBox.checked)).catch(() => {});
  });

  function entries() {
    const fd = new FormData(form);
    fd.set('client_id', clientId);
    return [...fd.entries()].filter(([k, v]) => k !== 'csrfmiddlewaretoken' && !(v instanceof File && !v.size));
  }
  function anyInput() {
    return items.some((el) => el.querySelector('input:checked'))
      || [...form.querySelectorAll('textarea')].some((t) => t.value.trim())
      || Object.keys(photoApi).length && [...form.querySelectorAll('input[type=file]')].some((i) => i.files && i.files.length);
  }
  let draftTimer = null;
  function saveDraftSoon() {
    if (!Q || !$('branch').value || !$('date').value) return;
    clearTimeout(draftTimer);
    draftTimer = setTimeout(() => {
      if (!anyInput()) { Q.deleteDraft(draftKey()).catch(() => {}); return; }
      Q.saveDraft(draftKey(), { branchId: $('branch').value, branchName: branchName(), date: $('date').value,
                                report, night: isNight(), clientId, entries: entries() }).catch(() => {});
    }, 500);
  }
  form.addEventListener('change', (e) => {
    if (e.target.id === 'branch' || e.target.id === 'date' || (e.target.id === 'night' && editing())) return;
    saveDraftSoon();
  });
  form.addEventListener('input', (e) => { if (e.target.tagName === 'TEXTAREA' || e.target.type === 'number') saveDraftSoon(); });

  async function restoreDraft() {
    if (!Q || !$('branch').value || !$('date').value) return;
    let d = await Q.getDraft(draftKey());
    if (!d && isNight()) {   // kept before night visits had their own drafts
      const old = await Q.getDraft(draftKey(false));
      if (old && old.entries && old.entries.some(([k, v]) => k === 'night' && v === '1')) d = old;
    }
    const isMine = (x) => !!(x && x.entries) && (x.entries.find(([k]) => k === 'report') || [])[1] === report;
    if (!d && !(report in DRAFT_PREFIX)) {   // kept before each report had its own drafts: under the quality visit's key
      const old = await Q.getDraft(plainKey());
      if (isMine(old)) {
        d = old;
        await Q.saveDraft(draftKey(), old);
        await Q.deleteDraft(plainKey());
      }
    }
    if (!isMine(d)) return;
    clientId = d.clientId || clientId;
    // the draft is a full snapshot: a rating missing from it was cleared, so clear it here too
    form.querySelectorAll('.item input[type="radio"]:checked').forEach((r) => { r.checked = false; });
    if (nightBox && d.entries.some(([k]) => k === 'night_set')) {
      const n = d.entries.some(([k, v]) => k === 'night' && v === '1');
      if (nightBox.dataset.otherNight !== (n ? '1' : '0')) nightBox.checked = n;   // not onto the day's other visit
    }
    const files = {};
    d.entries.forEach(([k, v]) => {
      if (v instanceof Blob) { (files[k] = files[k] || []).push(v); return; }
      const el = form.querySelector('[name="' + CSS.escape(k) + '"]');
      if (!el) return;
      if (el.type === 'radio' || el.type === 'checkbox') {
        const opt = form.querySelector('[name="' + CSS.escape(k) + '"][value="' + CSS.escape(v) + '"]');
        if (opt) opt.checked = true;
      } else if (el.tagName === 'TEXTAREA' || el.type === 'number' || (el.type === 'hidden' && /^(geo_start|typed)_/.test(k))) {
        el.value = v;
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }
    });
    Object.entries(files).forEach(([k, list]) => {
      const add = photoApi[k.replace('photo_', '')];
      if (add) add(list.map((b) => (b instanceof File ? b : new File([b], 'photo.jpg', { type: 'image/jpeg' }))));
    });
    (d.missing || []).forEach((id) => {
      const r = form.querySelector('[name="item_' + id + '"]');
      if (r) { r.closest('.item').classList.add('missing'); fold(r.closest('[data-section]'), false); }
    });
    const when = new Date(d.savedAt).toLocaleTimeString('ar-EG', { hour: 'numeric', minute: '2-digit' });
    const box = document.createElement('div');
    box.className = 'draft-box' + (d.errors && d.errors.length ? ' warn' : '');
    box.innerHTML = '<div><b>' + (d.errors && d.errors.length ? '⚠️ التقييم ده ماتحفظش، صلّحه واحفظ تاني' : '📝 رجّعنا اللي كنت كاتبه')
      + '</b><span class="muted">، محفوظ على الموبايل الساعة ' + when + '</span>'
      + (d.errors && d.errors.length ? '<ul>' + d.errors.map((x) => '<li></li>').join('') + '</ul>' : '')
      + '</div><button type="button" class="btn ghost sm">تجاهل المسودة</button>';
    (d.errors || []).forEach((x, i) => { box.querySelectorAll('li')[i].textContent = x; });
    box.querySelector('button').addEventListener('click', async () => {
      if (!confirm('تمسح اللي كنت كاتبه وتبدأ من الأول؟')) return;
      await Q.deleteDraft(draftKey());
      await Q.render();
      location.reload();
    });
    form.querySelector('.hero > div').appendChild(box);
    update();
  }

  const submitBtn = document.querySelector('button[form="f"]');
  // where the phone is: taken when the form opens (kept as the start of the visit) and again on saving
  // (kept with an offline upload too). No location: say how to turn it on, and let them try again.
  const G = window.QAGeo;
  const geoHelp = $('geoHelp');
  function showGeo(g) {
    if (!geoHelp) return;
    geoHelp.hidden = !g.error;
    if (!g.error) return;
    const h = G.help(g.error);
    geoHelp.querySelector('[data-title]').textContent = '📍 ' + h.title;
    geoHelp.querySelector('[data-steps]').innerHTML = h.steps.map((s) => '<li>' + s + '</li>').join('');
  }
  async function locate() {
    const g = await G.get({ timeout: 15000, maxAge: 120000 });
    G.put(form, g);
    G.put(form, g, 'geo_start_', true);
    if (!g.error && $('branch').value) saveDraftSoon();   // the draft keeps when the visit started
    showGeo(g);
    return g;
  }
  if (G && $('branch').value) locate();
  if (geoHelp) geoHelp.querySelector('[data-retry]').addEventListener('click', async (e) => {
    e.target.disabled = true;
    e.target.textContent = '📍 بندوّر…';
    const g = await locate();
    e.target.disabled = false;
    e.target.textContent = 'جرّب تاني';
    if (!g.error) toast('تمام، الموقع اتاخد ✓', 'info');
  });
  async function save() {
    if (!Q) { form.submit(); return; }   // very old browser: plain form post
    if (G) {
      submitBtn.disabled = true;
      const g = await G.fill(form, { timeout: 8000, maxAge: 60000 });
      if (!g.error) G.put(form, g, 'geo_start_', true);
      showGeo(g);
      submitBtn.disabled = false;
    }
    const key = draftKey();
    const payload = entries();
    const item = { draftKey: key, branchId: $('branch').value, branchName: branchName(), date: $('date').value,
                   report, night: isNight(), clientId, entries: payload };
    submitBtn.disabled = true;
    const label = submitBtn.innerHTML;
    submitBtn.textContent = 'بيتحفظ…';
    submitBtn.classList.add('busy');   // motion.css turns a ring in it
    let saved = false;
    try {
      const r = navigator.onLine ? await Q.send(payload) : { retry: true, network: true };
      if (r.ok) {
        await Q.deleteDraft(key);
        saved = true;   // the button says so until the report opens
        if (window.QAHaptic) window.QAHaptic('done');
        location.href = r.data.url;
        return;
      }
      if (r.invalid) {
        r.missing.forEach((id) => {
          const el = form.querySelector('[name="item_' + id + '"]');
          const it = el && el.closest('.item');
          if (it) { it.classList.add('missing'); fold(it.closest('[data-section]'), false); if (needsNote(it)) openNote(it, false); }
        });
        r.errors.forEach((x) => toast(x, 'error'));
        const first = form.querySelector('.item.missing');
        if (first) first.scrollIntoView({ block: 'center' });
        return;
      }
      // no connection (or the session ended): keep it on the phone and upload later
      await Q.enqueue(item);
      await Q.deleteDraft(key);
      if (r.login) Q.sync();
      showQueued(item);
    } finally {
      submitBtn.classList.remove('busy');
      submitBtn.disabled = saved;
      submitBtn.innerHTML = label;
      submitBtn.classList.toggle('saved', saved);
      if (saved) {
        submitBtn.lastChild.textContent = 'اتحفظ';
        addEventListener('pageshow', () => {   // «back» can show the page as it was left: it can be saved again
          submitBtn.disabled = false;
          submitBtn.innerHTML = label;
          submitBtn.classList.remove('saved');
        }, { once: true });
      }
    }
  }

  function showQueued(item) {
    form.querySelectorAll('.stack, .fold-bar').forEach((el) => el.remove());
    document.querySelector('.dock') && document.querySelector('.dock').remove();
    const card = document.createElement('div');
    card.className = 'card empty queued';
    card.innerHTML = '<div class="ico">📤</div><h2>التقييم اتحفظ على الموبايل</h2>'
      + '<p class="muted">مفيش نت دلوقتي. التقييم هيترفع لوحده أول ما النت يرجع وتفتح التطبيق، وهتلاقيه في شريط فوق لحد ما يترفع.</p>'
      + '<a class="btn" href="/evaluate/">تقييم فرع تاني</a>';
    form.appendChild(card);
    card.scrollIntoView({ block: 'center' });
  }

  E.save = save;                       // entry.js calls it when the checks pass
  E.saveDraftSoon = saveDraftSoon;     // entry-photos.js calls it when a photo is added

  syncFoldAll();
  update();
  restoreDraft();
})();
