/* «بلاغ جديد» (claims/form.html): several problems in one form. Each one is a card (_problem.html) numbered by its
   hidden `row`; a new card is copied from the <template>, and the ones before it fold to their title. */
(function () {
  const form = document.getElementById('claimForm');
  if (!form) return;
  const list = form.querySelector('[data-problems]');
  const template = form.querySelector('template');
  const add = form.querySelector('[data-add]');
  const send = form.querySelector('[data-send]');
  const max = parseInt(form.dataset.max, 10);
  const cards = () => [...list.querySelectorAll('[data-problem]')];
  let next = 1 + Math.max(...cards().map((c) => Number(c.querySelector('[name=row]').value)));

  const kindOf = (card) => (card.querySelector('[data-kind]:checked') || card.querySelector('[data-kind]')).value;

  // only the parts of the chosen kind show, and only they are sent
  function showKind(card) {
    const kind = kindOf(card);
    card.querySelectorAll('[data-for]').forEach((part) => {
      part.hidden = !part.dataset.for.split(' ').includes(kind);
      if (part.tagName === 'FIELDSET') part.disabled = part.hidden;
    });
    const equipment = card.querySelector('[name$=equipment]');
    equipment.setAttribute('list', 'known-' + kind);
    equipment.placeholder = kind === 'operations' ? 'مثلاً: نقص في التوريد' : 'مثلاً: ثلاجة العرض';
    showTitle(card);
  }

  function showTitle(card) {
    const about = card.querySelector('fieldset:not([disabled]) [data-eq]').value.trim();
    const type = card.querySelector('fieldset:not([disabled]) [name$=staff_type]:checked');
    const name = type && about ? type.nextElementSibling.textContent + ': ' + about : about;
    card.querySelector('[data-title]').textContent = name || 'مشكلة جديدة';
  }

  function count() {
    const all = cards();
    all.forEach((card, i) => {
      card.querySelector('[data-no]').textContent = i + 1;
      card.querySelector('[data-remove]').hidden = all.length === 1;
    });
    add.hidden = all.length >= max;
    send.textContent = all.length > 1 ? 'ابعت الـ\u2066' + all.length + '\u2069 مرة واحدة' : 'ابعت البلاغ';
  }

  add.addEventListener('click', () => {
    // a card with something missing stays open, and says what
    if (![...form.elements].every((field) => field.checkValidity())) { form.reportValidity(); return; }
    cards().forEach((card) => { card.open = false; });
    const holder = document.createElement('div');
    holder.innerHTML = template.innerHTML.replaceAll('__n__', next++);
    const card = holder.firstElementChild;
    list.append(card);
    window.QAPhotoPickers(card);
    showKind(card);
    count();
    card.scrollIntoView({ block: 'start' });
    card.querySelector('summary').focus({ preventScroll: true });
  });

  list.addEventListener('click', (e) => {
    const button = e.target.closest('[data-remove]');
    if (!button || !confirm('تشيل المشكلة دي من البلاغ؟')) return;
    button.closest('[data-problem]').remove();
    cards().at(-1).open = true;
    count();
  });
  list.addEventListener('change', (e) => {
    const card = e.target.closest('[data-problem]');
    if (e.target.matches('[data-kind]')) showKind(card); else showTitle(card);
  });
  // a field inside a folded card can't show its message: open the card first
  form.addEventListener('invalid', (e) => {
    const card = e.target.closest('[data-problem]');
    if (card) card.open = true;
  }, true);
  // one tap = one claim, even on a slow connection
  form.addEventListener('submit', () => { send.disabled = true; });
  addEventListener('pageshow', () => { send.disabled = false; });

  cards().forEach(showKind);
  count();
})();
