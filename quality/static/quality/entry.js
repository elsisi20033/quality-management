/* The «new report» form, part 1 of 3: the score as you rate, notes, readings, groups and the checks before saving.
   Part 2 (entry-photos.js) adds the photos, part 3 (entry-save.js) the drafts on the phone and the saving.
   The three parts share what they need through window.QAEntry. */
(function () {
  const E = window.QAEntry = { pendingPhotos: 0 };   // shared with entry-photos.js and entry-save.js
  const $ = (id) => document.getElementById(id);
  // each item has its own rating scale: a rating is worth value / the item's top value (data-top);
  // options marked data-problem need a note (and on a quality visit a photo)
  const topOf = (el) => parseInt(el.dataset.top || '2', 10) || 2;
  const items = [...document.querySelectorAll('.item')];
  const sections = [...document.querySelectorAll('[data-section]')];
  // where green and yellow start: from «الإعدادات العامة», written on the form
  const { gradeGood, gradeMid } = $('f').dataset;
  const grade = (p) => (p >= Number(gradeGood) ? 'good' : p >= Number(gradeMid) ? 'mid' : 'bad');
  const fmt = (n) => (Math.round(n * 100) / 100).toString();

  // the item's rating (not its answer about a reported fault, which is also a radio button)
  const ratingOf = (el) => el.querySelector('.seg input:checked');

  /* ---------- a fault the branch reported before the visit (quality/claims/) ---------- */
  const isProblem = (el) => { const c = ratingOf(el); return !!c && c.hasAttribute('data-problem'); };
  const claimAnswer = (el) => { const c = el.querySelector('[data-claim] input:checked'); return c ? c.value : ''; };
  // confirmed as the same problem: its score is maintenance's, so it leaves the branch's total
  const onMaintenance = (el) => isProblem(el) && !['', '0'].includes(claimAnswer(el));
  const needsClaim = (el) => isProblem(el) && !!el.querySelector('[data-claim][data-must]') && !claimAnswer(el);
  function showClaims() {
    items.forEach((el) => {
      const ask = el.querySelector('[data-claim]');
      if (!ask) return;
      ask.hidden = !isProblem(el);
      ask.querySelector('[data-claim-says]').hidden = !onMaintenance(el);
      if (!needsClaim(el)) el.classList.remove('need-claim');
    });
  }

  function tally(list) {
    let score = 0, max = 0, done = 0, ratedMax = 0;
    list.forEach((el) => {
      const m = parseFloat(el.dataset.max) || 0;
      const c = ratingOf(el);
      if (onMaintenance(el)) { done++; return; }
      max += m;
      if (c) { done++; ratedMax += m; score += m * (parseInt(c.value, 10) / topOf(el)); }
    });
    return { score, max, done, ratedMax, count: list.length };
  }

  // a «problem» rating (e.g. جزئي / غير مطابق, or ضعيف on a visit) needs a written note on the item
  // (a checklist: «لم يتم» needs no note)
  function needsNote(it) {
    if ($('f').hasAttribute('data-checklist') || it.hasAttribute('data-measured')) return false;   // a reading speaks for itself
    const c = it.querySelector('.seg input:checked');
    return !!c && c.hasAttribute('data-problem') && !it.querySelector('[data-panel="note"] textarea').value.trim();
  }
  // a quality problem (0 or 1) needs at least one photo, when the approval settings ask for it
  function needsPhoto(it) {
    if (!$('f').hasAttribute('data-need-photo')) return false;
    const c = it.querySelector('.seg input:checked');
    const n = it.querySelector('[data-photo-count]');
    return !!c && c.hasAttribute('data-problem') && !(n && n.textContent.trim());
  }
  function openNote(it, focus) {
    const panel = it.querySelector('[data-panel="note"]');
    panel.hidden = false;
    it.querySelector('[data-open="note"]').setAttribute('aria-expanded', 'true');
    if (focus) panel.querySelector('textarea').focus({ preventScroll: true });
  }
  function flagNotes() {
    items.forEach((it) => it.classList.toggle('need-note', needsNote(it)));
  }

  function setGrade(el, g) {
    el.classList.remove('good', 'mid', 'bad', 'g-good', 'g-mid', 'g-bad');
    if (g) el.classList.add(g);
  }

  function update() {
    flagNotes();
    showClaims();
    const t = tally(items);
    const pct = t.max ? (t.score / t.max) * 100 : 0;
    const progress = t.count ? (t.done / t.count) * 100 : 0;

    $('pct').textContent = pct.toFixed(1) + '%';
    $('score').textContent = fmt(t.score);
    $('max').textContent = fmt(t.max);
    $('done').textContent = t.done;
    $('total').textContent = t.count;
    const dockBar = $('dockBar');
    dockBar.firstElementChild.style.setProperty('--w', progress + '%');

    const ring = $('ring');
    if (ring) {
      ring.style.setProperty('--p', pct.toFixed(1));
      setGrade(ring, t.done ? grade(pct) : null);
      $('ringPct').textContent = Math.round(pct) + '%';
      $('ringDone').textContent = t.done;
      $('ringTotal').textContent = t.count;
    }

    sections.forEach((sec) => {
      const s = tally([...sec.querySelectorAll('.item')]);
      // section % is over the items rated so far, so it is meaningful while filling in
      const sp = s.ratedMax ? (s.score / s.ratedMax) * 100 : 0;
      sec.querySelector('[data-sdone]').textContent = s.done;
      const bar = sec.querySelector('[data-sbar]');
      bar.style.setProperty('--w', (s.count ? (s.done / s.count) * 100 : 0) + '%');
      setGrade(bar.parentElement, s.done ? grade(sp) : null);
      const badge = sec.querySelector('[data-spct]');
      badge.textContent = s.done ? Math.round(sp) + '%' : '—';
      setGrade(badge, s.done ? 'g-' + grade(sp) : null);
      sec.classList.toggle('complete', s.done === s.count);
    });
  }

  document.addEventListener('change', (e) => {
    if (e.target.id === 'branch' || e.target.id === 'date') return; // handled in entry.html
    const item = e.target.closest('.item');
    if (item) item.classList.remove('missing');
    if (item && e.target.matches('.seg input') && needsNote(item)) openNote(item, false);
    update();
  });

  /* ---------- readings (e.g. a fridge's temperature): the rating follows from the allowed range ---------- */
  const DIGITS = { '٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4', '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9',
                   '٫': '.', '،': '.', ',': '.', '−': '-' };
  function readingOf(input) {
    const raw = input.value.replace(/[٠-٩٫،,−]/g, (c) => DIGITS[c]).replace(/[\s\u200e\u200f]/g, '');
    return /^[-+]?(\d+\.?\d*|\.\d+)$/.test(raw) ? parseFloat(raw) : null;
  }
  function applyReading(input) {
    const it = input.closest('.item');
    const v = readingOf(input);
    const lo = input.dataset.min === '' ? null : parseFloat(input.dataset.min);
    const hi = input.dataset.maxValue === '' ? null : parseFloat(input.dataset.maxValue);
    const state = it.querySelector('[data-reading-state]');
    it.querySelectorAll('.seg input').forEach((r) => { r.checked = false; });
    if (v === null) {
      state.textContent = input.value.trim() ? 'اكتب رقم' : '';
      state.className = 'reading-state' + (input.value.trim() ? ' out' : '');
      it.classList.remove('out');
      return;
    }
    const ok = (lo === null || v >= lo - 1e-9) && (hi === null || v <= hi + 1e-9);
    const r = it.querySelector('.seg input[value="' + (ok ? input.dataset.good : input.dataset.bad) + '"]');
    if (r) r.checked = true;
    state.textContent = ok ? '✓ في المسموح' : '✗ برّه المسموح';
    state.className = 'reading-state ' + (ok ? 'ok' : 'out');
    it.classList.toggle('out', !ok);
  }
  document.querySelectorAll('[data-reading]').forEach((input) => {
    applyReading(input);
    input.addEventListener('input', () => {
      applyReading(input);
      input.closest('.item').classList.remove('missing');
      update();
    });
    const sign = input.parentElement.querySelector('[data-sign]');
    if (sign) sign.addEventListener('click', () => {   // phone number pads often have no minus key
      const v = input.value.trim();
      input.value = v.startsWith('-') ? v.slice(1) : '-' + v;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    });
  });

  // tapping the rating that is already chosen clears it, so a wrong tap can be undone
  document.addEventListener('pointerdown', (e) => {
    const lbl = e.target.closest('.seg label');
    const input = lbl ? $(lbl.htmlFor) : e.target.closest('.seg input[type="radio"]');
    if (input) input.dataset.wasChecked = input.checked ? '1' : '';
  });
  document.addEventListener('click', (e) => {
    const input = e.target;
    if (!(input instanceof HTMLInputElement) || input.type !== 'radio' || !input.closest('.seg')) return;
    if (input.dataset.wasChecked === '1') {
      input.checked = false;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
    input.dataset.wasChecked = '';
  });

  // groups start closed; open the ones that still have unrated items flagged by the server
  sections.forEach((sec) => { if (sec.querySelector('.item.missing')) sec.classList.remove('closed'); });
  items.forEach((it) => { if (it.classList.contains('missing') && needsNote(it)) openNote(it, false); });
  const foldAll = $('foldAll');
  function syncFoldAll() {
    if (!foldAll) return;
    const anyClosed = sections.some((s) => s.classList.contains('closed'));
    foldAll.textContent = anyClosed ? 'فتح الكل' : 'قفل الكل';
  }
  if (foldAll) foldAll.addEventListener('click', () => {
    const anyClosed = sections.some((s) => s.classList.contains('closed'));
    sections.forEach((s) => s.classList.toggle('closed', !anyClosed));
    syncFoldAll();
  });

  sections.forEach((sec) => {
    const head = sec.querySelector('[data-toggle]');
    head.setAttribute('role', 'button');
    head.setAttribute('aria-expanded', String(!sec.classList.contains('closed')));
    head.addEventListener('click', (e) => {
      if (e.target.closest('[data-allgood]')) return;
      sec.classList.toggle('closed');
      head.setAttribute('aria-expanded', String(!sec.classList.contains('closed')));
      syncFoldAll();
    });
    sec.querySelector('[data-allgood]').addEventListener('click', () => {
      sec.querySelectorAll('.item:not([data-measured])').forEach((it) => {   // a reading has to be typed
        const r = it.querySelector('.seg input[value="' + topOf(it) + '"]');
        r.checked = true;
        it.classList.remove('missing');
      });
      sec.classList.remove('closed');
      update();
    });
  });

  $('f').addEventListener('submit', (e) => {
    if (E.pendingPhotos > 0) { e.preventDefault(); toast('استنى ثانية، الصور لسه بتتجهز…', 'info'); return; }
    const problems = [];
    if (!$('branch').value) problems.push('اختار الفرع');
    if (!$('date').value) problems.push('اختار التاريخ');
    const unrated = items.filter((el) => !ratingOf(el));
    if (unrated.length) problems.push(unrated.length + ' بند لسه ماتقيّمش');
    const noNote = items.filter(needsNote);
    if (noNote.length) problems.push(noNote.length + ' بند تقييمه أقل من 2 ومن غير ملاحظة');
    const noPhoto = items.filter(needsPhoto);
    if (noPhoto.length) problems.push(noPhoto.length + ' بند تقييمه 0 أو 1 ومن غير صورة');
    const noClaim = items.filter(needsClaim);
    if (noClaim.length) problems.push(noClaim.length + ' بند الفرع مبلّغ عنه: حدد نفس المشكلة ولا لأ');
    noClaim.forEach((el) => el.classList.add('need-claim'));
    const missing = items.filter((el) => noClaim.includes(el) || unrated.includes(el) || noNote.includes(el) || noPhoto.includes(el));
    e.preventDefault();
    if (!problems.length) { E.save(); return; }
    noNote.forEach((el, i) => openNote(el, i === 0 && !unrated.length && $('branch').value));
    missing.forEach((el) => {
      el.classList.remove('missing'); void el.offsetWidth; el.classList.add('missing');
      el.closest('[data-section]').classList.remove('closed');
    });
    toast(problems.join(' • '), 'error');
    const target = !$('branch').value ? $('branch') : missing[0];
    if (target) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });

  function toast(text, kind) {
    let box = document.querySelector('.toasts');
    if (!box) { box = document.createElement('div'); box.className = 'toasts'; document.body.appendChild(box); }
    const t = document.createElement('div');
    t.className = 'toast ' + (kind || 'info');
    t.textContent = text;
    box.appendChild(t);
    setTimeout(() => t.remove(), 5200);
  }

  Object.assign(E, { $, items, needsNote, openNote, syncFoldAll, toast, update });
})();
