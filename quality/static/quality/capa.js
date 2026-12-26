/* The corrective action page (capa.html). Two parts:
   1. What every visitor of the page uses: the reviewer's boxes (the ready answers under a box are in tips.js).
   2. «بند بند» (the form has data-steps, a setting in «إعدادات الاعتماد»): a list of the items with what each still
      needs; a tap opens one item alone. Leaving an item saves it, a photo is uploaded as soon as it is picked, and
      «المسؤول والموعد لكل البنود» fills every item. The whole form still works without this script.
   What can't be sent, with no connection, is handed to capa-offline.js: it keeps it on the phone. */

/* ---------- 1. the page's boxes ---------- */
(function(){
  document.querySelectorAll('[data-bad]').forEach(c=>c.addEventListener('change',()=>{
    const t=c.closest('.capa-review').querySelector('textarea'); t.hidden=!c.checked; if(c.checked) t.focus();
  }));
  document.querySelectorAll('[data-dreview]').forEach(box=>box.querySelectorAll('input[type=radio]').forEach(r=>r.addEventListener('change',()=>{
    const t=box.querySelector('textarea'), no=box.querySelector('input[value="0"]').checked; t.hidden=!no; if(no) t.focus();
  })));
  const acc=document.getElementById('acceptCapa');
  if(acc) acc.addEventListener('click',e=>{
    if(document.querySelector('[data-bad]:checked') && !confirm('فيه بنود معلّمة مرفوضة. تقبل الإجراء كله برضه؟')) e.preventDefault();
  });
})();

/* ---------- 2. «بند بند» ---------- */
(function () {
  const form = document.getElementById('capaForm');
  const csrf = form && form.querySelector('[name=csrfmiddlewaretoken]').value;
  const left = document.getElementById('capaLeft');
  const STATUS = { done: 'تمام', disp: 'معترض · مستني الرد', todo: 'لسه', closed: 'اتقفل' };
  // capa-offline.js, once it is loaded; undefined while its setting is off: then what fails is only said to have failed
  const phone = () => window.QACapaPhone;
  const SECONDS = 15;   // a connection slower than this counts as none: the phone keeps it

  // the server's answer, or a refusal: {errors: […]} when the server said why
  function post(url, body, seconds) {
    body.append('csrfmiddlewaretoken', csrf);
    const stop = new AbortController();
    const timer = phone() && seconds && setTimeout(() => stop.abort(), seconds * 1000);
    return fetch(url, { method: 'POST', body, credentials: 'same-origin', signal: stop.signal })
      .then((r) => r.json().then((data) => (r.ok ? data : Promise.reject(data))))
      .finally(() => clearTimeout(timer));
  }

  function savedNote(text) {
    document.querySelectorAll('[data-saved]').forEach((s) => { s.textContent = text; });
  }

  // the item's row in the list, and its «ناقص» line, follow what the server says it still needs
  function showState(item) {
    const card = document.getElementById('item-' + item.id);
    const row = document.querySelector('.capa-row[data-open="' + item.id + '"]');
    if (card) {
      card.dataset.state = item.state;
      if (item.sent) card.dataset.sent = '1'; else delete card.dataset.sent;
      const miss = card.querySelector('[data-miss]');
      if (miss) {
        miss.hidden = !item.missing.length;
        miss.querySelector('[data-miss-list]').textContent = item.missing.join('، ');
      }
    }
    if (row) {
      row.className = 'capa-row st-' + item.state;
      row.querySelector('[data-row-status]').textContent = item.sent ? 'اتبعت ✓' : STATUS[item.state] || ('فاضل: ' + item.missing.join('، '));
      row.querySelector('.capa-ring').textContent = item.state === 'done' ? '✓' : row.dataset.n;
    }
    refreshCounts();
  }

  // the numbers on top (done / partly / not started), the bar and «فاضل» on «إرسال» follow the items' states
  function refreshCounts() {
    const states = [...document.querySelectorAll('.capa-item')].map((c) => c.dataset.state).filter((s) => s !== 'closed');
    const count = (k) => states.filter((s) => s === k).length;
    const n = { done: count('done'), part: count('part'), todo: count('todo'), disp: count('disp') };
    // finished and not sent yet: what «إرسال الجاهز» sends
    n.ready = [...document.querySelectorAll('.capa-item')].filter((c) => ['done', 'disp'].includes(c.dataset.state) && !c.dataset.sent).length;
    n.left = states.length - n.done - n.disp;
    Object.keys(n).forEach((k) => document.querySelectorAll('[data-count="' + k + '"]').forEach((el) => { el.textContent = n[k]; }));
    const pct = (k) => (states.length ? Math.round(100 * n[k] / states.length) : 0) + '%';
    document.querySelectorAll('[data-meter]').forEach((el) => { el.style.width = pct(el.dataset.meter); });
    const disp = document.querySelector('[data-count="disp"]');
    if (disp) disp.parentElement.hidden = !n.disp;
    // «جاهز ولسه مااتبعتش»: when every item must be finished first ("all"), only once nothing is left
    document.querySelectorAll('[data-unsent]').forEach((el) => { el.hidden = !n.ready || (el.dataset.unsent === 'all' && n.left > 0); });
    document.querySelectorAll('[data-left-label]').forEach((el) => { el.hidden = !n.left; });
  }

  // one item's fields (not its photo boxes) are sent alone
  function saveItem(card) {
    // nothing typed or ticked since the last save: nothing to send (a save marks the item as changed)
    if (!card || !card.dataset.save || !card.dataset.dirty) return Promise.resolve();
    delete card.dataset.dirty;
    if (phone() && phone().needed(card)) return phone().keep(card);
    const body = new FormData();
    card.querySelectorAll('input, textarea, select').forEach((f) => {
      if (!f.name || f.type === 'file') return;
      if ((f.type === 'checkbox' || f.type === 'radio') && !f.checked) return;
      body.append(f.name, f.value);
    });
    savedNote('بيتحفظ…');
    return post(card.dataset.save, body, SECONDS).then((item) => {
      showState(item);
      card.querySelectorAll('input[name^="del_"]:checked').forEach((c) => c.closest('.thumb').remove());
      savedNote('اتحفظ ✓');
      if (phone()) phone().saved(card, [...body]);
    }).catch(() => {
      if (phone()) return phone().keep(card, { failed: true });
      card.dataset.dirty = '1';
      savedNote('مااتحفظش، دوس «حفظ» تحت');
      return undefined;
    });
  }

  // a photo goes up as soon as it is picked; if it can't, it stays in the form and goes with «حفظ». Resolves to what went
  // wrong, or ''
  function uploadPhotos(card, sent) {
    const files = [...sent.files];
    if (!files.length || !card.dataset.photo) return Promise.resolve('');
    savedNote('الصورة بترفع…');
    const keep = [];
    let problem = '';
    let chain = Promise.resolve();
    files.forEach((f) => {
      chain = chain.then(() => shrinkPhoto(f)).then((small) => sendPhoto(card, sent, small)).catch((err) => {
        keep.push(f);
        problem = err && err.errors ? err.errors.join(' ') : 'الصورة مارفعتش، هتترفع مع «حفظ»';
      });
    });
    return chain.then(() => {
      const dt = new DataTransfer();
      keep.forEach((f) => dt.items.add(f));
      sent.files = dt.files;
      sent.dataset.uploading = '1';   // the «change» below only refreshes the picker's previews
      sent.dispatchEvent(new Event('change', { bubbles: true }));
      delete sent.dataset.uploading;
      if (problem) savedNote(problem);
      return problem;
    });
  }

  function sendPhoto(card, sent, file) {
    const parts = [['photo', file]];
    if (sent.name.startsWith('dphoto_')) parts.push(['kind', 'dispute']);   // a photo with the objection
    // on the phone first, and up from there: a photo takes a while, and the page may be closed before it has gone up
    if (phone()) return phone().keepPhoto(card, parts);
    const body = new FormData();
    parts.forEach(([name, value]) => body.append(name, value));
    return post(card.dataset.photo, body).then((data) => {
      addSavedThumb(sent, data.photo);
      showState(data);
      savedNote('الصورة اترفعت ✓');
    });
  }

  function addSavedThumb(sent, photo) {
    const picker = sent.closest('[data-picker]');
    const thumb = document.createElement('label');
    thumb.className = 'thumb';
    thumb.innerHTML = '<img alt=""><input type="checkbox" value=""><span class="x">شيل</span>';
    const saved = thumb.querySelector('img');
    saved.src = photo.url + '?small=1';
    saved.alt = 'صورة جديدة';
    const box = thumb.querySelector('input');
    box.name = 'del_' + sent.name;
    box.value = photo.id;
    picker.before(thumb);
  }

  // a phone photo is made small before it goes up (as on the «new report» page)
  function shrinkPhoto(file) {
    const MAX_SIDE = 1600;
    if (!file.type.startsWith('image/') || !window.createImageBitmap) return Promise.resolve(file);
    return createImageBitmap(file, { imageOrientation: 'from-image' }).then((bmp) => {
      const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
      const c = document.createElement('canvas');
      c.width = Math.round(bmp.width * scale);
      c.height = Math.round(bmp.height * scale);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      return new Promise((done) => c.toBlob(done, 'image/jpeg', 0.82));
    }).then((blob) => (blob && blob.size < file.size
      ? new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' }) : file))
      .catch(() => file);
  }

  // «لسه فاضل»: shown after «إرسال» with something missing
  if (left) {
    if (left.hasAttribute('data-show') && left.showModal) left.showModal();
    left.querySelector('[data-close]').addEventListener('click', () => left.close());
    left.querySelectorAll('[data-open]').forEach((a) => a.addEventListener('click', () => left.close()));
  }

  // «لكل البنود»: one owner and date for every item, then the page shows them
  const shared = document.querySelector('[data-shared]');
  if (shared) {
    shared.querySelector('[data-shared-save]').addEventListener('click', () => {
      const body = new FormData();
      const owner = shared.querySelector('[data-shared-owner]'), due = shared.querySelector('[data-shared-due]');
      body.append('owner', owner.value);
      body.append('due', due.value);
      body.append('old_owner', owner.defaultValue);   // what the box showed when the page opened
      body.append('old_due', due.defaultValue);
      savedNote('بيتحفظ…');
      const open = document.querySelector('.capa-item.open');
      (open ? saveItem(open) : Promise.resolve())
        .then(() => post(shared.dataset.shared, body, SECONDS))
        .then(() => location.replace(location.pathname))
        .catch(() => { if (phone()) phone().share(owner, due); else savedNote('مااتحفظش، جرّب تاني'); });
    });
  }

  window.QACapa = { saveItem, uploadPhotos, showState, savedNote, addSavedThumb };   // for capa-offline.js
  if (!form || !form.hasAttribute('data-steps')) return;
  const page = document.querySelector('main') || document.body;
  const cards = [...form.querySelectorAll('.capa-item')];
  page.classList.add('capa-steps');

  function openItem(id, push) {
    const card = document.getElementById('item-' + id);
    if (!card) return;
    if (left && left.open) left.close();
    cards.forEach((c) => c.classList.toggle('open', c === card));
    page.classList.add('capa-one');
    // from the list a new step in the history (the phone's back button returns to the list); from one item to
    // the next the step is replaced, so «back» still goes to the list
    if (push === 'replace') history.replaceState({ item: id }, '', '#item-' + id);
    else if (push) history.pushState({ item: id }, '', '#item-' + id);
    window.scrollTo(0, 0);
  }

  function showList(push) {
    const open = cards.find((c) => c.classList.contains('open'));
    saveItem(open);
    cards.forEach((c) => c.classList.remove('open'));
    page.classList.remove('capa-one');
    if (push) history.pushState({}, '', location.pathname);
  }

  document.querySelectorAll('[data-open]').forEach((a) => a.addEventListener('click', (ev) => {
    ev.preventDefault();
    openItem(a.dataset.open, true);
  }));
  form.querySelectorAll('[data-back]').forEach((b) => b.addEventListener('click', backToList));
  function backToList() {
    if (history.state && history.state.item) history.back(); else showList(true);
  }
  // «البند اللي بعده»: saves this one and opens the next that still needs something (or the list)
  form.querySelectorAll('[data-next]').forEach((b) => b.addEventListener('click', () => {
    const card = b.closest('.capa-item'), saving = saveItem(card);
    // the phone keeps what can't be saved, so there is nothing to wait for
    (phone() ? Promise.resolve() : saving).then(() => {
      const after = cards.slice(cards.indexOf(card) + 1).concat(cards.slice(0, cards.indexOf(card)));
      const next = after.find((c) => c.dataset.save && !['done', 'disp'].includes(c.dataset.state));
      if (next) openItem(next.dataset.item, 'replace'); else backToList();
    });
  }));
  // the phone's back button goes back to the list
  window.addEventListener('popstate', () => {
    const m = location.hash.match(/^#item-(\d+)$/);
    if (m) openItem(m[1], false); else showList(false);
  });

  cards.forEach((card) => {
    let timer;
    card.addEventListener('input', (ev) => {
      if (ev.target.type === 'file') return;   // photos go up on their own
      card.dataset.dirty = '1';
      clearTimeout(timer);
      timer = setTimeout(() => saveItem(card), 1500);
    });
    card.querySelectorAll('[data-picked]').forEach((sent) => {   // after the fix, and with the objection
      sent.addEventListener('change', () => { if (!sent.dataset.uploading) uploadPhotos(card, sent); });
    });
  });

  const start = location.hash.match(/^#item-(\d+)$/);
  if (start) openItem(start[1], false);
})();
