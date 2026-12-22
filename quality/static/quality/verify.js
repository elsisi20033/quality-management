/* «اتنفذ فعلاً؟» on a visit's page (causes/_verify.html): saves the answers, and with no connection keeps them on
   the phone; offline.js uploads them on its own once the connection is back.
   Only the answers that changed are sent, so a late upload never undoes what someone else marked meanwhile. */
(function () {
  const form = document.getElementById('verifyForm');
  const Q = window.QAOffline;
  if (!form || !Q) return;   // the plain form still works
  const btn = form.querySelector('.acts .btn');
  const rows = [...form.querySelectorAll('[data-action]')];

  function answer(row) {
    const picked = row.querySelector('input[type=radio]:checked');
    return { value: picked ? picked.value : '', note: row.querySelector('.input').value.trim() };
  }
  // the answers as the server sent them (not as the browser may have refilled them after a reload)
  function saved(row) {
    const picked = [...row.querySelectorAll('input[type=radio]')].find((x) => x.defaultChecked);
    return { value: picked ? picked.value : '', note: row.querySelector('.input').defaultValue.trim() };
  }
  const last = new Map(rows.map((row) => [row, saved(row)]));   // what was last saved, here or on the phone
  let queued = false;   // something from this page went to the waiting list: later answers go after it, in order

  function changedRows() {
    return rows.filter((row) => {
      const now = answer(row), old = last.get(row);
      return now.value !== old.value || now.note !== old.note;
    });
  }

  async function keepOnPhone(changed, entries) {
    const now = changed.map((row) => [row, answer(row)]);
    await Q.enqueue({
      kind: 'verify', url: form.getAttribute('action'), draftKey: 'verify|' + form.dataset.visit + '|' + Q.uid(),
      branchName: form.dataset.branch, date: form.dataset.date, entries,
    });
    now.forEach(([row, a]) => last.set(row, a));
    queued = true;
    if (navigator.onLine) Q.sync();
    else Q.note('📤 اتحفظ على الموبايل، وهيترفع لوحده لما النت يرجع.', 'info');
  }

  // answers of this visit still waiting on the phone (the page was opened again before they uploaded): show them
  Q.waitingFor(form.getAttribute('action')).then((items) => {
    const sent = new Map(items.flatMap((it) => it.entries));
    rows.forEach((row) => {
      const id = row.dataset.action;
      if (!sent.has('verify_' + id)) return;
      row.querySelectorAll('input[type=radio]').forEach((x) => { x.checked = x.value === sent.get('verify_' + id); });
      row.querySelector('.input').value = sent.get('verify_note_' + id) || '';
      last.set(row, answer(row));
      queued = true;
    });
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const changed = changedRows();
    if (!changed.length) { Q.note('مفيش حاجة اتغيرت علشان تتحفظ.', 'info'); return; }
    const entries = changed.flatMap((row) => {
      const a = answer(row), id = row.dataset.action;
      return [['verify_' + id, a.value], ['verify_note_' + id, a.note]];
    });
    btn.disabled = true;
    btn.textContent = 'بيتحفظ…';
    try {
      const r = navigator.onLine && !queued ? await Q.send(entries, { url: form.getAttribute('action') }) : { retry: true };
      if (r.ok) { location.assign(r.data.url); return; }
      if (r.invalid) { Q.note('⚠️ ' + r.errors.join(' '), 'error'); return; }
      await keepOnPhone(changed, entries);   // no connection, or the session ended
    } catch (err) {
      Q.note('⚠️ ماتحفظش: الموبايل مش سامح بالحفظ من غير نت. جرّب تاني لما النت يرجع.', 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'حفظ';
    }
  });
})();
