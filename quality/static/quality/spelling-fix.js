/* «تصحيح الكتابة»: when the person leaves a field, its text goes to the app (quality/spelling/), and the corrected text
   shows under the field with every change marked. Nothing changes until they accept; a tap on a word puts it back.
   «حفظ» waits a little for a correction on its way, and asks once about one nobody answered. Pressing it again saves the
   text as it is. With no connection, or no answer, saving goes on as if this file wasn't there. */
(function () {
  const PATIENCE = 45000;   // an answer later than this isn't waited for
  const fields = [...document.querySelectorAll('[data-spelling]')].map(setUp).filter(Boolean);

  // ---- small helpers
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }
  function button(cls, text, act) {
    const b = el('button', cls, text);
    b.type = 'button';
    b.addEventListener('click', act);
    return b;
  }
  function count(n) {
    if (n === 1) return 'كلمة واحدة';
    if (n === 2) return 'كلمتين';
    return '\u2068' + n + '\u2069 ' + (n < 11 ? 'كلمات' : 'كلمة');
  }

  function setUp(box) {
    const area = document.getElementById(box.dataset.for);
    if (!area || !area.form) return null;
    // phase: write, checking, offer (changes to accept), ask (only a question is left), done, left (kept as typed),
    // clean (nothing wrong), down (no answer)
    const f = { box, area, panel: box.querySelector('[data-panel]'), typed: box.querySelector('input'),
                phase: 'write', checked: area.value.trim(), parts: [], changes: [], ask: [], stop: null };
    area.addEventListener('input', () => {
      if (f.writing) return;
      if (f.stop) f.stop.abort();
      Object.assign(f, { phase: 'write', parts: [], changes: [], ask: [] });
      if (!area.value.trim()) f.typed.value = '';
      draw(f);
    });
    area.addEventListener('change', () => { if (!f.writing) check(f); });
    return f;
  }

  // ---- asking the app
  let places = 2;
  const queue = [];
  const turn = () => (places > 0 ? (places--, Promise.resolve()) : new Promise((go) => queue.push(go)));
  const free = () => { const next = queue.shift(); if (next) next(); else places++; };
  async function check(f) {
    const text = f.area.value;
    if (!text.trim() || text.trim() === f.checked || !navigator.onLine || f.phase === 'checking') return;
    const form = f.area.form, body = new FormData();
    body.set('place', f.box.dataset.spelling);
    body.set('text', text);
    // the names typed in the form's own boxes are taken out before the text leaves the app
    ['customer', 'driver'].forEach((n) => { if (form.elements[n] && form.elements[n].value) body.append('name', form.elements[n].value); });
    const stop = f.stop = new AbortController(), late = setTimeout(() => stop.abort(), PATIENCE);
    f.phase = 'checking';
    draw(f);
    let answer = { ok: false };
    try {
      await turn();   // a report brought back from the phone can have many notes: they go two by two
      if (stop.signal.aborted) return;
      const r = await fetch(f.box.dataset.url, { method: 'POST', body, credentials: 'same-origin', signal: stop.signal,
                                                 headers: { 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value } });
      if (r.ok) answer = await r.json();
    } catch (e) { /* no answer: the text stays as it is */ } finally {
      clearTimeout(late);
      free();
    }
    if (f.stop !== stop || f.phase !== 'checking') return;   // the person went on typing
    if (!answer.ok) f.phase = 'down';
    else {
      f.checked = text.trim();
      f.parts = answer.parts;
      f.changes = answer.changes.map((c) => ({ ...c, on: true }));
      f.ask = answer.ask;
      f.phase = f.changes.length ? 'offer' : f.ask.length ? 'ask' : 'clean';
    }
    draw(f);
    goOn();
  }

  // ---- what the person chose
  function write(f, text) {
    if (text === f.area.value) return;
    if (!f.typed.value) f.typed.value = f.area.value;
    f.area.value = text;
    f.checked = text.trim();
    f.writing = true;   // our own change: the draft on the phone hears of it, this file doesn't
    f.area.dispatchEvent(new Event('input', { bubbles: true }));
    f.writing = false;
  }
  // the text with `list` applied; what is done stays in `parts`, so the places of the others don't move
  function apply(f, list) {
    list.forEach((c) => { f.parts[c.at] = c.to; for (let i = 1; i < c.n; i++) f.parts[c.at + i] = ''; });
    write(f, f.parts.join(''));
  }
  function accept(f) {
    apply(f, f.changes.filter((c) => c.on));
    f.changes = [];
    f.phase = f.ask.length ? 'ask' : 'done';
    draw(f);
    goOn();
  }
  function answered(f, question, yes) {
    if (yes) apply(f, [question]);
    f.ask = f.ask.filter((q) => q !== question);
    if (f.phase === 'ask' && !f.ask.length) f.phase = 'done';
    draw(f);
    goOn();
  }
  function leave(f) {
    f.ask = [];
    f.phase = 'left';
    draw(f);
    goOn();
  }
  function putBack(f) {
    const before = f.typed.value;
    write(f, before);
    f.typed.value = '';
    leave(f);
  }

  // ---- drawing
  const waits = (f) => f.phase === 'offer' || f.phase === 'ask';
  function draw(f) {
    const line = (text, cls) => { const p = el('p', 'fx-line ' + (cls || ''), text); f.panel.append(p); return p; };
    const fixed = () => {
      if (f.typed.value) line('الكتابة اتصلّحت.', 'ok').append(button('fx-link', 'رجّع كلامي', () => putBack(f)));
      else if (f.phase === 'done') line('كلامك زي ما كتبته.');
    };
    f.panel.replaceChildren();
    if (f.phase === 'checking') line(saving ? 'بنراجع الكتابة قبل الحفظ…' : 'بنراجع الكتابة…', 'busy');
    if (f.phase === 'clean') line('مفيش كلمات محتاجة تصليح.', 'ok');
    if (f.phase === 'down') line('التصحيح مش متاح دلوقتي. احفظ عادي.');
    if (f.phase === 'left') line('كلامك زي ما كتبته.');
    if (f.phase === 'done' || f.phase === 'ask') fixed();
    if (f.phase === 'offer') f.panel.append(offer(f));
    if (waits(f)) f.ask.forEach((q) => f.panel.append(asking(f, q)));
    if (waits(f) && saving) line('اختار وهنحفظ على طول، أو دوس حفظ تاني يتحفظ زي ما هو.', 'nudge');
  }
  const old = (f, c) => f.parts.slice(c.at, c.at + c.n).join('');
  function offer(f) {
    const card = el('div', 'fx-card'), p = el('p', 'fx-text'), acts = el('div', 'fx-acts');
    const left = f.changes.filter((c) => c.on).length;
    card.append(el('h3', '', left ? 'هنصلّح ' + count(left) : 'مش هنصلّح حاجة'));
    for (let i = 0; i < f.parts.length; i++) {
      const c = f.changes.find((x) => x.at === i);
      if (!c) { p.append(f.parts[i]); continue; }
      const was = old(f, c), b = button('fx-word' + (c.on ? '' : ' kept'), '', () => {
        c.on = !c.on;
        draw(f);
        f.panel.querySelector('[data-at="' + c.at + '"]').focus();
      });
      b.dataset.at = c.at;
      b.setAttribute('aria-pressed', c.on);
      b.setAttribute('aria-label', c.on ? was + ' هتبقى ' + c.to : was + '، من غير تصليح');
      if (c.on) b.append(el('del', '', was), ' ', el('ins', '', c.to)); else b.append(was);
      p.append(b);
      i += c.n - 1;
    }
    if (left) acts.append(button('btn', 'اعتمد التصحيح', () => accept(f)));
    acts.append(button('btn ghost', 'سيب كلامي زي ما هو', () => leave(f)));
    card.append(p, el('p', 'fx-hint', 'دوس على كلمة عشان ترجّعها زي ما كتبتها.'), acts);
    return card;
  }
  function asking(f, q) {
    const card = el('div', 'fx-card fx-ask'), acts = el('div', 'fx-acts');
    // the word after it too, so the question makes sense: «بعدم استلامه»
    const next = f.parts[q.at + q.n + 1] || '', was = old(f, q);
    card.append(el('h3', '', 'تقصد «' + (q.to + ' ' + next).trim() + '»؟'),
                el('p', 'fx-why', 'المكتوب «' + (was + ' ' + next).trim() + '»، والمعنى بيختلف.'));
    acts.append(button('btn ghost', 'أيوه، «' + q.to + '»', () => answered(f, q, true)),
                button('btn ghost', 'لأ، «' + was + '» صح', () => answered(f, q, false)));
    card.append(acts);
    return card;
  }

  // ---- saving
  let saving = null;    // the form whose «حفظ» waits for a correction or an answer
  let through = false;  // this submit is ours, or the person insisted: let it go
  // shows a field that waits for an answer; on a report its group or its note may be closed (entry.js)
  function bringUp(f) {
    const E = window.QAEntry, item = f.area.closest('.item');
    if (E && item) { E.openNote(item, false); E.fold(item.closest('[data-section]'), false); }
    f.box.scrollIntoView({ block: 'nearest' });
  }
  function goOn() {
    if (!saving) return;
    if (fields.some((f) => f.phase === 'checking')) return;
    const open = fields.find(waits);
    if (open) { draw(open); bringUp(open); return; }
    const form = saving;
    saving = null;
    through = true;
    form.requestSubmit();
    through = false;
  }
  // first of all the listeners of «حفظ», so the page's own saving doesn't start
  document.addEventListener('submit', (e) => {
    const mine = fields.filter((f) => f.area.form === e.target);
    if (through || !mine.length) return;
    if (saving === e.target) {   // pressed again: saved as it is
      saving = null;
      mine.forEach((f) => { if (f.stop) f.stop.abort(); f.phase = 'left'; f.ask = []; draw(f); });
      return;
    }
    const wait = Math.max(...mine.map((f) => +f.box.dataset.saveWait)) * 1000;
    if (wait) mine.filter((f) => f.phase !== 'down').forEach(check);   // no answer a moment ago: don't wait again
    if (!mine.some((f) => waits(f) || (wait && f.phase === 'checking'))) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    saving = e.target;
    mine.forEach(draw);
    if (window.QAToast && mine.some((f) => f.phase === 'checking')) window.QAToast('بنراجع الكتابة قبل الحفظ…', 'info');
    setTimeout(() => {   // too long: saved with no correction
      if (saving !== e.target) return;
      mine.forEach((f) => { if (f.phase === 'checking') { f.phase = 'down'; f.stop.abort(); draw(f); } });
      goOn();
    }, wait);
    goOn();
  }, true);
})();
