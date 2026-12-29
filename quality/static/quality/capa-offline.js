/* The corrective action while there is no connection (capa.html loads this for whoever writes it, while «صفحات الإجراء
   التصحيحي المحفوظة على الموبايل» in the settings isn't 0). What capa.js can't send is kept on the phone here: an item's
   words, each photo by itself, and «إرسال». offline.js uploads them one by one when the connection is back, whatever page
   is open then, and says so with the document's event «outbox». Opening the page again, also from its copy
   (sw-capa.js), shows everything as it was left. The server's side is approval/capa_phone.py. */
(function () {
  const form = document.getElementById('capaForm');
  const net = document.getElementById('capaNet');   // the banner (capa/_phone.html)
  const info = JSON.parse(document.getElementById('capaInfo').textContent);   // the visit's branch and date, for the messages
  const { saveItem, uploadPhotos, showState, savedNote, addSavedThumb } = window.QACapa;
  const { hasChanges, isObjection, answerOf, fill, onServer, entriesOf, wordsOf, stateOf, countPhotos, mostOf } = window.QACapaBoxes;
  const store = () => window.QAOffline;   // offline.js, which loads after this file
  const cards = [...form.querySelectorAll('.capa-item[data-save]')];
  const isCopy = document.body.dataset.copy === '1';
  const page = location.pathname;
  const ON_PHONE = 'محفوظ على الموبايل', NOT_KEPT = 'مااتحفظش. سيب الصفحة مفتوحة لحد ما النت يرجع.';

  let waiting = [];                  // what is on the phone from this page and didn't upload yet
  const shown = new Set();           // the numbers of those written here, or put back in their boxes here
  let offline = !navigator.onLine;   // no connection, or the last try didn't go through
  let told = false;                  // the person was told so since the page opened: then they are told how it ends too
  let sent = '';                     // «إرسال» went up: 'all', or 'left' when some items are still to be written
  let renewal = 0;                   // the timer that asks for a new copy of the page

  const cardOf = (record) => document.getElementById('item-' + record.item);
  const waitsFor = (card) => waiting.some((record) => record.item === card.dataset.item);

  /* ---------- what the page shows ---------- */
  function showItem(card) {
    showState(stateOf(card));
    sayWhere(card, waitsFor(card) ? ON_PHONE : '');
  }

  // beside the item's state in the list: on the phone, or when it was uploaded
  function sayWhere(card, text, time) {
    const status = document.querySelector('.capa-row[data-open="' + card.dataset.item + '"] [data-row-status]');
    if (!status) return;   // without «بند بند» there is no list
    let word = status.parentElement.querySelector('[data-where]');
    if (!word) {
      word = document.createElement('span');
      word.className = 'capa-pill';
      word.dataset.where = '';
      status.after(word);
    }
    word.textContent = text;
    word.hidden = !text;
    if (time) {
      const at = document.createElement('bdi');
      at.className = 'num';
      at.textContent = time.getHours() + ':' + String(time.getMinutes()).padStart(2, '0');
      word.append(' ', at);
    }
  }

  // the line «المسؤول والموعد» of an item, which is closed over its two boxes
  function showOwn(card) {
    card.querySelectorAll('[data-own]').forEach((text) => {
      text.textContent = card.querySelector('[name^="' + text.dataset.own + '_"]').value || '-';
    });
  }

  function whichBanner() {
    if (sent) return sent === 'left' ? 'sent left' : 'sent';
    if (waiting.some((record) => record.status === 'login')) return '';   // the bar under the header asks to sign in
    if (offline) return waiting.some((record) => record.last) ? 'queued' : 'off';
    if (told) return waiting.length ? 'up' : 'done';
    return isCopy ? 'copy' : '';
  }

  // the banner on top, and the words of the send button
  function show() {
    const banner = whichBanner(), part = banner.split(' ')[0], later = offline || waiting.some((record) => record.last);
    if (part === 'off' || part === 'queued') told = true;
    document.body.classList.toggle('capa-queued', part === 'queued' || part === 'sent');   // «دوس إرسال تحت» isn't said now
    net.hidden = !part;
    net.className = 'capa-net ' + banner;   // its colour
    net.querySelectorAll('[data-net]').forEach((box) => { box.hidden = box.dataset.net !== part; });
    form.querySelectorAll('[data-send-now]').forEach((text) => { text.hidden = later; });
    form.querySelectorAll('[data-send-later]').forEach((text) => { text.hidden = !later; });
  }

  /* ---------- keeping on the phone ---------- */
  // one more thing waits; with a `key` it takes the place of the one before it. `hurry`: the page is being closed, or may be
  async function add(more, hurry) {
    const record = { kind: 'capa', page, branchName: info.branch, date: info.date, seconds: 60, draftKey: 'capa|' + store().uid(), ...more };
    const before = record.key && waiting.find((old) => old.key === record.key);
    try {
      record.id = await store().enqueue(record, { instead: before && before.id, hurry });
    } catch (error) {   // no room on the phone, or a browser that keeps nothing: the next save tries the server again
      offline = !navigator.onLine;
      throw error;
    }
    if (sent === 'left') sent = '';   // writing goes on
    shown.add(record.id);
    waiting = waiting.filter((old) => old !== before).concat(record);
    return record;
  }

  async function takeBack(record) {
    await store().takeBack(record.id);
    waiting = waiting.filter((old) => old.id !== record.id);
  }

  function tryNow() {
    show();
    if (navigator.onLine) store().sync();
  }

  const about = (card) => ({ item: card.dataset.item, name: card.querySelector('[data-name]').dataset.name });

  // an item's words. `failed`: capa.js just tried to send them and couldn't; `hurry`: the page is being closed
  async function keep(card, { failed, hurry } = {}) {
    if (failed) offline = true;
    const key = page + card.dataset.item, old = waiting.find((record) => record.key === key), entries = entriesOf(card);
    try {
      if (!hasChanges(card)) {
        if (old) await takeBack(old);
      } else if (!old || JSON.stringify(old.entries) !== JSON.stringify(entries)) {
        await add({ key, ...about(card), url: card.dataset.save, entries, typed: wordsOf(card) }, hurry);
      }
    } catch (error) {
      card.dataset.dirty = '1';
      savedNote(NOT_KEPT);
      return;
    }
    if (old || waitsFor(card)) { showItem(card); savedNote(waitsFor(card) ? ON_PHONE : ''); }
    tryNow();
  }

  // a photo waits by itself. `entries`: what to send; its number (uid) makes the server keep it once when it is sent twice
  async function keepPhoto(card, entries) {
    const picker = pickerOf(card, entries).closest('[data-picker]'), most = Number(picker.dataset.max);
    if (countPhotos(picker.parentElement) - picker.querySelectorAll('.thumb').length >= most) {
      throw Object.assign(new Error('full'), { errors: ['أقصى عدد ' + most + ' صور.'] });
    }
    showPhoto(await add({ ...about(card), url: card.dataset.photo, entries: [...entries, ['uid', store().uid()]], photo: true }));
    showItem(card);
    savedNote(ON_PHONE);
    tryNow();
  }

  // the field of the photos after the fix, or of those with the objection
  function pickerOf(card, entries) {
    const objection = entries.some(([name, value]) => name === 'kind' && value === 'dispute');
    return card.querySelector('[data-picked][name="' + (objection ? 'dphoto_' : 'aphoto_') + card.dataset.item + '"]');
  }

  function showPhoto(record) {
    const card = cardOf(record), picker = pickerOf(card, record.entries);
    if (!picker) return;
    const thumb = document.createElement('span'), img = document.createElement('img'), x = document.createElement('span');
    thumb.className = 'thumb waits';
    thumb.dataset.waits = record.id;
    img.src = URL.createObjectURL(record.entries.find(([name]) => name === 'photo')[1]);
    img.alt = 'صورة محفوظة على الموبايل';
    x.className = 'x';
    x.textContent = 'شيل';
    x.addEventListener('click', async () => {
      await takeBack(record);
      thumb.remove();
      showItem(card);
      show();
    });
    thumb.append(img, x);
    picker.closest('[data-picker]').before(thumb);
  }

  // «المسؤول والموعد لكل البنود»: the rule of approval/capa_item.py::capa_shared, on the page's own boxes
  async function share(owner, due) {
    offline = true;
    for (const card of cards.filter((one) => !isObjection(one))) {
      [[owner, 'owner_'], [due, 'due_']].forEach(([all, name]) => {
        const box = card.querySelector('[name^="' + name + '"]');
        if (all.value && ['', all.defaultValue].includes(box.value)) box.value = all.value;   // written by hand: it stays
      });
      showOwn(card);
      if (hasChanges(card)) await keep(card);
    }
    owner.defaultValue = owner.value;
    due.defaultValue = due.value;
  }

  /* ---------- what offline.js uploaded ---------- */
  function arrived(record, data, errors) {
    waiting = waiting.filter((old) => old.id !== record.id);
    if (record.last) {
      if (!errors) showSent(data || { url: page, text: 'الإجراء اتبعت من صفحة تانية.' });
      return;
    }
    const card = cardOf(record);
    if (!card || !card.dataset.save) return;
    if (record.photo) photoArrived(card, record, data, errors);
    else {
      if (!errors && !shown.has(record.id)) fill(card, record.entries);   // the page is older than what went up
      onServer(card, record.entries);   // refused too: the same isn't sent again and again, only what is written from now on
    }
    if (waitsFor(card)) showItem(card);
    else {
      if (data) showState(data);
      if (errors) sayWhere(card, 'مااترفعش');   // the reason is in the bar under the header
      else if (told) sayWhere(card, 'اترفع', new Date());
      else sayWhere(card, '');
      savedNote(errors ? 'مااترفعش' : 'اتحفظ ✓');
      renewSoon();
      if (!errors && hasChanges(card)) { card.dataset.dirty = '1'; saveItem(card); }   // written over while it was going up
    }
  }

  function photoArrived(card, record, data, errors) {
    const thumb = card.querySelector('[data-waits="' + record.id + '"]');
    if (!data && !errors) {   // another page uploaded it: the picture stays, without «شيل»
      if (thumb) thumb.querySelector('.x').remove();
      return;
    }
    if (thumb) thumb.remove();
    if (!data) return;
    const picker = pickerOf(card, record.entries);
    const already = card.querySelector('[name="del_' + picker.name + '"][value="' + data.photo.id + '"]');
    if (!already) addSavedThumb(picker, data.photo);
  }

  function showSent(data) {
    const link = net.querySelector('[data-net-link]');
    sent = data.url.includes('/capa/') ? 'left' : 'all';   // back to the action's page: some items are still to be written
    net.querySelector('[data-net-text]').textContent = data.text || 'الإجراء التصحيحي اتبعت.';
    link.href = data.url;
    link.textContent = sent === 'left' ? 'حدّث الصفحة' : 'افتح الزيارة';
    if (sent === 'all') document.querySelectorAll('#capaForm, .capa-shared').forEach((part) => { part.inert = true; });
  }

  document.addEventListener('outbox', async ({ detail: { item, data, errors } }) => {
    if (!item) {   // the run has ended: what is still here couldn't go
      await reread();
      offline = !navigator.onLine || waiting.length > 0;
    } else if (item.page === page) {
      offline = false;
      arrived(item, data, errors);
    }
    show();
  });

  // what another page uploaded meanwhile isn't on the phone any more
  async function reread() {
    const now = await store().waiting((record) => record.page === page);
    const isThere = (old) => now.some((record) => record.id === old.id || (old.key && record.key === old.key));
    waiting.filter((old) => !isThere(old)).forEach((old) => arrived(old));
    waiting = now;
  }

  /* ---------- «حفظ» and «إرسال» ---------- */
  // everything that changed is sent now, or kept on the phone; resolves to what went wrong, or ''
  async function saveAll() {
    const problems = new Set();
    for (const card of cards) {
      if (hasChanges(card)) card.dataset.dirty = '1';
      await saveItem(card);
      if (card.dataset.dirty) problems.add(NOT_KEPT);
      for (const picker of card.querySelectorAll('[data-picked]')) problems.add(await uploadPhotos(card, picker));
    }
    return [...problems].filter(Boolean).join(' ');
  }

  async function send() {
    if (!offline && waiting.length) {   // the last photo is still going up
      told = true;
      show();
      await store().sync();
    }
    if (!offline && !waiting.length) {
      const answer = await store().send([['action', 'submit']], { url: page, seconds: 30 });
      if (answer.ok) {
        if (window.QAHaptic) window.QAHaptic('done');
        location.assign(answer.data.url);
        return;
      }
      if (answer.invalid) { store().note(answer.errors.join(' '), 'error'); return; }
      offline = true;
    }
    // the server isn't there to say what is still missing
    const isReady = (card) => ['done', 'disp'].includes(card.dataset.state);
    const left = cards.filter((card) => !isReady(card)).length;
    const ready = cards.some((card) => isReady(card) && !card.dataset.sent);
    if (left && !(ready && form.hasAttribute('data-send-ready'))) {
      store().note('لسه فاضل ' + left + ' بند. اللي كتبته محفوظ على الموبايل، كمّل الناقص وابعت.', 'error');
      show();
      return;
    }
    // in a hurry: whoever presses «إرسال» may open another page at once, before the phone's database has written it
    await add({ key: page + 'submit', url: page, entries: [['action', 'submit']], last: true }, true);
    told = true;
    window.scrollTo(0, 0);
    tryNow();
  }

  form.addEventListener('submit', async (event) => {
    const button = event.submitter;
    if (!button || !store()) return;   // an old browser: the form goes as it is
    event.preventDefault();
    button.disabled = true;
    button.classList.add('busy');
    try {
      const problem = await saveAll();
      if (problem) store().note(problem, 'error');
      else if (button.value === 'submit') await send();
      else store().note(waiting.length ? ON_PHONE : 'اتحفظ ✓', 'success');
    } catch (error) {   // «إرسال» couldn't be kept either
      store().note(NOT_KEPT, 'error');
    } finally {
      button.disabled = false;
      button.classList.remove('busy');
    }
  });

  net.querySelector('[data-net-cancel]').addEventListener('click', async () => {
    await takeBack(waiting.find((record) => record.last));
    show();
  });
  net.querySelectorAll('[data-net-reload]').forEach((button) => button.addEventListener('click', () => location.reload()));

  /* ---------- the page's life ---------- */
  // the words that capa.js sent itself
  function saved(card, entries) {
    onServer(card, entries);
    sayWhere(card, '');
    renewSoon();
  }

  // the page's copy on the phone is made again a little later, once for a few saves
  function renewSoon() {
    clearTimeout(renewal);
    renewal = setTimeout(renewCopy, 4000);
  }

  function renewCopy() {
    clearTimeout(renewal);
    renewal = 0;
    if (window.QAVisits) window.QAVisits.capaChanged(page);
  }

  // leaving the page or closing the phone: what was typed a moment ago is kept at once
  function leave() {
    if (!store() || sent === 'all') return;
    cards.filter(hasChanges).forEach((card) => { delete card.dataset.dirty; keep(card, { hurry: true }); });
    if (renewal) renewCopy();
  }
  addEventListener('pagehide', leave);
  document.addEventListener('visibilitychange', () => { if (document.hidden) leave(); else if (store()) reread().then(show); });
  addEventListener('pageshow', (event) => { if (event.persisted) reread().then(show); });
  addEventListener('offline', () => { offline = true; show(); });
  addEventListener('online', () => {   // offline.js uploads what waits; what the phone couldn't keep goes from here
    offline = false;
    show();
    cards.filter((card) => card.dataset.dirty).forEach(saveItem);
  });

  // the page opened: what is still on the phone goes back in its place
  document.addEventListener('DOMContentLoaded', async () => {
    waiting = await store().waiting((record) => record.page === page);
    if (waiting.length) told = true;
    waiting.forEach((record) => shown.add(record.id));
    waiting.filter((record) => !record.last && cardOf(record)).forEach((record) => {
      if (record.photo) showPhoto(record); else putBack(cardOf(record), record.entries);
    });
    cards.filter(waitsFor).forEach(showItem);
    if (waiting.length) showShared();
    show();
  });

  function showShared() {
    [['[data-shared-owner]', 'owner_'], ['[data-shared-due]', 'due_']].forEach(([place, name]) => {
      const box = document.querySelector(place);   // none when «إعدادات الاعتماد» say so
      if (box) box.value = box.defaultValue = mostOf(cards, name);
    });
  }

  function putBack(card, entries) {
    fill(card, entries);
    showOwn(card);
    const texts = [...card.querySelectorAll('[data-write] textarea')], written = texts.filter((box) => box.value);
    if (written.length && written.length < texts.length) card.querySelector('[data-write]').open = true;   // half written
    const first = card.querySelector('[data-panel="action"] textarea');
    if (first && answerOf(card)) first.dispatchEvent(new Event('input', { bubbles: true }));   // the ready answer in them looks picked
    delete card.dataset.dirty;   // it is kept already
  }

  // for capa.js. `needed`: this item goes through the phone: no connection, or something of it waits there already
  window.QACapaPhone = { needed: (card) => offline || waitsFor(card), keep, keepPhoto, saved, share };
})();
