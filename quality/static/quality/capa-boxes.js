/* What is in the boxes of one item of the corrective action (its card, `.capa-item`): which of them changed since the
   server last had them, and what the item still needs. For capa-offline.js, which has no server to ask.
   What the server has is each box's own «default» value: what the page came with, then what was saved since. */
(function () {
  const all = (card) => [...card.querySelectorAll('input[name], textarea[name], select[name]')].filter((box) => box.type !== 'file');
  const isTick = (box) => box.type === 'radio' || box.type === 'checkbox';
  const answerOf = (card) => card.querySelector('.capa-answers input:checked');
  const isObjection = (card) => !!answerOf(card) && answerOf(card).value === 'dispute';

  function serverValue(box) {
    if (box.tagName !== 'SELECT') return box.defaultValue;
    return ([...box.options].find((option) => option.defaultSelected) || box.options[0]).value;
  }
  const isChanged = (box) => (isTick(box) ? box.checked && !box.defaultChecked : box.value !== serverValue(box));
  const hasChanges = (card) => all(card).some(isChanged);

  function put(box, value) {
    if (!isTick(box)) box.value = value;
    else if (box.value === value) box.checked = true;
  }

  // calls `work(box, value)` for each box that `entries` ([name, value]) speak of
  function each(card, entries, work) {
    entries.forEach(([name, value]) => all(card).filter((box) => box.name === name).forEach((box) => work(box, value)));
  }

  const fill = (card, entries) => each(card, entries, put);

  // `entries` are on the server now
  function onServer(card, entries) {
    each(card, entries, (box, value) => {
      if (box.type === 'checkbox') {   // a photo that was taken away
        if (box.value === value) box.closest('.thumb').remove();
      } else if (box.type === 'radio') {
        box.defaultChecked = box.value === value;
      } else if (box.tagName === 'SELECT') {
        [...box.options].forEach((option) => { option.defaultSelected = option.value === value; });
      } else {
        box.defaultValue = value;
      }
    });
  }

  // what is sent for an item: the answer picked and only the boxes that changed, so a late upload doesn't undo what
  // somebody else wrote meanwhile (an objection goes whole: the server reads its parts together)
  function entriesOf(card) {
    return all(card).filter((box) => box === answerOf(card) || isChanged(box) || (isObjection(card) && box.name.startsWith('dispute_')))
      .map((box) => [box.name, box.value]);
  }

  // the same in words, for the person: «السبب: …»
  function wordsOf(card) {
    const text = (box) => (box.tagName === 'SELECT' ? box.selectedOptions[0].textContent.trim() : box.value);
    return all(card).filter((box) => !isTick(box) && box.value && isChanged(box))
      .map((box) => (box.dataset.need ? box.dataset.need + ': ' : '') + text(box)).join('\n');
  }

  // what is still missing, by the marks in the page (data-need …); the server says it for certain when it gets the item
  function missingIn(card) {
    const answer = answerOf(card);
    if (!answer) return [card.querySelector('.capa-answers').dataset.needAnswer];
    const parts = [...card.querySelectorAll('[data-panel="' + answer.value + '"]')];
    const missing = parts.flatMap((part) => [...part.querySelectorAll('[data-need]')])
      .filter((box) => !box.value.trim()).map((box) => box.dataset.need);
    const photos = parts.map((part) => part.querySelector('[data-need-photo]')).find(Boolean);
    if (photos && !countPhotos(photos) && !photoCanWait(card)) missing.push(photos.dataset.needPhoto);
    return missing;
  }

  // the photos of a `.thumbs` row, without those ticked to be taken away (`.photo-later`: one the phone can't show now)
  const countPhotos = (row) => [...row.querySelectorAll('.thumb, .photo-later')].filter((one) => !one.querySelector('input:checked')).length;

  // the fix is still to come: its photo is asked for on its day (how many days ahead is in «إعدادات الاعتماد»)
  function photoCanWait(card) {
    const now = new Date(), today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const days = (Date.parse(card.querySelector('[name^="due_"]').value) - today) / 864e5;
    return days > 0 && days <= Number(card.closest('form').dataset.photoLater);
  }

  // the owner or the date most items have: what «المسؤول والموعد لكل البنود» shows (approval/capa_item.py::shared_values)
  function mostOf(cards, name) {
    const values = cards.filter((card) => !isObjection(card)).map((card) => card.querySelector('[name^="' + name + '"]').value).filter(Boolean);
    const times = (value) => values.filter((one) => one === value).length;
    return values.sort((a, b) => times(b) - times(a))[0] || '';
  }

  // as the server's answer to a save (approval/capa_item.py::_item_json), for capa.js::showState
  function stateOf(card) {
    const missing = missingIn(card);
    const state = !answerOf(card) ? 'todo' : missing.length ? 'part' : isObjection(card) ? 'disp' : 'done';
    return { id: card.dataset.item, state, missing, sent: false };
  }

  window.QACapaBoxes = { answerOf, isObjection, hasChanges, fill, onServer, entriesOf, wordsOf, stateOf, countPhotos, mostOf };
})();
