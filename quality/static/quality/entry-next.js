/* The «new report» form, «النزول للبند اللي بعده»: after an item is rated the page goes down to the next one that isn't
   finished. A problem waits for its note and photo first, with a button to go on. Loaded after entry.js, only while
   its switch is on in «الإعدادات › تسهيل الاستخدام». What is finished is decided by entry.js (window.QAEntry). */
(function () {
  const { $, fold, items, needsNote, needsPhoto, openNote, syncFoldAll } = window.QAEntry;
  const WAIT = 350;   // ms: the choice is seen before the page moves
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const saveButton = document.querySelector('.dock .btn[form="f"]');

  const isRated = (it) => !!it.querySelector('.seg input:checked');
  const isProblem = (it) => !!it.querySelector('.seg input[data-problem]:checked');
  const isFinished = (it) => isRated(it) && !needsNote(it) && !needsPhoto(it);

  // the first unfinished item after this one, or from the top when there is none below
  function nextOf(it) {
    const at = items.indexOf(it);
    return [...items.slice(at + 1), ...items.slice(0, at)].find((other) => !isFinished(other));
  }

  function goOn(from) {
    const next = nextOf(from);
    if (!next) {   // nothing left: the save button shows it is its turn
      if (isFinished(from) && saveButton) saveButton.classList.add('ready');
      return;
    }
    const section = next.closest('[data-section]');
    if (section.classList.contains('closed')) { fold(section, false); syncFoldAll(); }
    next.scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' });
  }

  /* ---------- when to move by itself ---------- */
  let tapped = null;    // the item just touched, and whether it had a rating before
  let timer = 0;
  const stop = () => clearTimeout(timer);
  document.addEventListener('pointerdown', (e) => {
    stop();
    const it = e.target.closest('.item');
    tapped = it && { it, wasRated: isRated(it) };
  }, true);
  // the arrow keys pass over the ratings one by one: whoever uses them moves by themselves
  document.addEventListener('keydown', () => { stop(); tapped = null; }, true);
  // the person moved the page: leave it where they put it
  ['wheel', 'touchmove'].forEach((name) => addEventListener(name, stop, { passive: true }));

  document.addEventListener('change', (e) => {
    if (saveButton && !items.every(isFinished)) saveButton.classList.remove('ready');
    if (e.target.matches('[data-section]')) {   // «الكل ✓»: the section's empty items were rated together
      const list = e.target.querySelectorAll('.item');
      timer = setTimeout(goOn, WAIT, list[list.length - 1]);
      return;
    }
    const it = e.target.closest('.item');
    if (!it || !e.target.matches('.seg input')) return;
    showButton(it);
    const first = tapped && tapped.it === it && !tapped.wasRated;   // a changed rating stays where it is
    if (first && isFinished(it) && !isProblem(it)) timer = setTimeout(goOn, WAIT, it);
  });

  /* ---------- a problem: the button that goes on ---------- */
  function showButton(it) {
    let button = it.querySelector('.next-item');
    if (!button && isProblem(it)) {
      button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn ghost sm next-item';
      button.textContent = 'البند اللي بعده';
      button.addEventListener('click', () => leave(it));
      it.appendChild(button);
    }
    if (button) button.hidden = !isProblem(it);
  }

  function leave(it) {
    if (needsNote(it)) { openNote(it, true); return; }
    if (needsPhoto(it)) {
      const photo = it.querySelector('[data-open="photo"]');
      if (it.querySelector('[data-panel="photo"]').hidden) photo.click();
      window.QAToast('البند ده محتاج صورة', 'info');
      return;
    }
    goOn(it);
  }

  $('f').addEventListener('submit', () => { stop(); if (saveButton) saveButton.classList.remove('ready'); });
})();
