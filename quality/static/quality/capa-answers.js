/* «الإجراء بصورة ودوسة» (capa/_item_easy.html): a tap on a whole answer that was accepted before writes its cause, what was
   done and what stops it coming back in their boxes, where they can be edited. A second tap on it takes it away.
   What the person had typed is kept: «رجّع اللي كنت كاتبه» brings it back. Saving is capa.js's, as for anything typed. */
(function () {
  const TEXTS = ['cause', 'immediate', 'preventive'];
  const EMPTY = { texts: ['', '', ''], type: '' };
  const typed = {};   // item id -> what its boxes had before a ready answer took their place

  const box = (name, id) => document.getElementById(name + '_' + id);
  const answersOf = (id) => [...document.querySelectorAll('.capa-whole[data-item="' + id + '"]')];
  const textsOf = (answer) => TEXTS.map((name) => answer.querySelector('[data-text="' + name + '"]').textContent.trim());
  const same = (a, b) => a.every((text, i) => text === b[i]);

  function read(id) {
    const type = box('cause_type', id);   // «نوع السبب», only when its list is on
    return { texts: TEXTS.map((name) => box(name, id).value.trim()), type: type ? type.value : '' };
  }

  function write(id, { texts, type }) {
    TEXTS.forEach((name, i) => { box(name, id).value = texts[i]; });
    const list = box('cause_type', id);
    if (list && [...list.options].some((option) => option.value === type)) list.value = type;
    box('cause', id).dispatchEvent(new Event('input', { bubbles: true }));   // as if it was typed: the page saves it
    const back = document.querySelector('[data-typed="' + id + '"]');
    back.hidden = !typed[id] || same(typed[id].texts, texts);
  }

  document.addEventListener('click', (e) => {
    const back = e.target.closest('[data-typed]');
    if (back) { write(back.dataset.typed, typed[back.dataset.typed]); return; }
    const answer = e.target.closest('.capa-whole');
    if (!answer) return;
    const id = answer.dataset.item, texts = textsOf(answer), now = read(id);
    if (same(now.texts, texts)) { write(id, EMPTY); return; }
    const byHand = now.texts.some(Boolean) && !answersOf(id).some((other) => same(now.texts, textsOf(other)));
    if (byHand) typed[id] = now;
    write(id, { texts, type: answer.dataset.type || now.type });
    // something this answer doesn't have is still asked for (the root cause, the type of the cause): show it
    const boxes = document.querySelector('[data-write="' + id + '"]');
    if ([...boxes.querySelectorAll('textarea, select')].some((field) => !field.value.trim())) boxes.open = true;
  });

  // the answer that is in the boxes now looks picked
  function mark(id) {
    const now = read(id).texts;
    answersOf(id).forEach((answer) => answer.setAttribute('aria-pressed', String(same(now, textsOf(answer)))));
  }

  document.addEventListener('input', (e) => {
    const card = e.target.closest('.capa-item');
    if (!card || !e.target.closest('[data-panel="action"]')) return;
    // the page starts on «إجراء تصحيحي»: the first thing done there picks it
    if (!card.querySelector('.capa-answers input:checked')) card.querySelector('.capa-answers input').checked = true;
    mark(card.dataset.item);
  });
  document.querySelectorAll('[data-write]').forEach((boxes) => mark(boxes.dataset.write));
})();
