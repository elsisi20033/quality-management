/* «بلاغ جديد» (claims/form.html): several problems in one form. Each one is a card (_problem.html) numbered by its
   hidden `row`; a new card is copied from the <template>, and the ones before it fold to their title. The page stays open until the
   server has answered: when the connection is weak, what was written and the photos are still there to send again. */
(function () {
  const form = document.getElementById('claimForm');
  if (!form) return;
  const list = form.querySelector('[data-problems]');
  const template = form.querySelector('template');
  const add = form.querySelector('[data-add]');
  const send = form.querySelector('[data-send]');
  const notSent = form.querySelector('[data-not-sent]');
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

  function say(text) {
    notSent.textContent = text;
    notSent.hidden = !text;
    if (text) notSent.scrollIntoView({ block: 'center' });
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

  // what the form sends, its photos made small (photo-shrink.js)
  function entries() {
    const filled = [...new FormData(form)].filter(([, value]) => !(value instanceof File && !value.size));
    return Promise.all(filled.map(async ([name, value]) => [name, value instanceof File ? await window.QAShrink(value) : value]));
  }

  // the server didn't take it: each problem's card says what is wrong with it
  function showWrong({ errors, fields }) {
    let first = null;
    fields.forEach(({ row, html }) => {
      const card = cards().find((c) => c.querySelector('[name=row]').value === row);
      if (!card) return;
      const box = card.querySelector('[data-wrong]');
      const another = box.querySelector('[name$=same_ok]:checked, [name$=same_ok][type=hidden]');   // «دي مشكلة تانية» was said already
      box.innerHTML = html;
      if (another && !box.querySelector('[name$=same_ok]')) {
        another.type = 'hidden';
        box.append(another);
      }
      if (!html) return;
      card.open = true;
      first = first || card;
    });
    say(['البلاغ متبعتش، وفيه حاجة محتاجة مراجعة فوق.', ...errors].join(' '));
    if (first) first.scrollIntoView({ block: 'start' });
  }

  // one tap = one claim, even on a slow connection
  function busy(on) {
    send.disabled = on;
    send.classList.toggle('busy', on);   // motion.css turns a ring in it
    if (on) send.textContent = 'بيتبعت…'; else count();
  }

  form.addEventListener('submit', async (e) => {
    if (!window.QAOffline) { send.disabled = true; return; }   // a very old browser: plain form post
    e.preventDefault();
    say('');
    busy(true);
    const answer = await window.QAOffline.send(await entries(), { url: form.action });
    if (answer.ok) { location.href = answer.data.url; return; }
    busy(false);
    if (answer.invalid) showWrong(answer);
    else if (answer.login) say('البلاغ متبعتش: لازم تدخل بحسابك تاني. افتح البرنامج في صفحة تانية وادخل، وبعدين ارجع هنا وابعته.');
    else if (answer.network) say('النت ضعيف والبلاغ متبعتش. اللي كتبته والصور لسه موجودين، دوس «ابعت» تاني.');
    else say('البرنامج مردش والبلاغ متبعتش. اللي كتبته والصور لسه موجودين، جرّب تاني بعد شوية.');
  });
  addEventListener('pageshow', () => busy(false));

  cards().forEach(showKind);
  count();
})();
