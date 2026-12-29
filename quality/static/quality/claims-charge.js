/* «حدد البند، ويتحمّل على مين» on a claim's page (claims/_charge.html). The boxes in the list of every item are what is
   sent; the card shows the suggested ones and the chosen ones as buttons that press those boxes. */
(function () {
  const form = document.getElementById('chargeForm');
  if (!form) return;
  const list = document.getElementById('chargeList');
  const $ = (name, within = form) => within.querySelector(`[data-${name}]`);
  const all = (selector, within = list) => [...within.querySelectorAll(selector)];
  const boxes = all('input[name=item]');
  const NONE = list.querySelector('.chg-none input').value;   // «مفيش بند متأثر»
  const many = boxes[0].type === 'checkbox';
  const suggested = form.dataset.suggested.split(',').filter(Boolean);
  const chosen = () => boxes.filter((box) => box.checked);
  const items = () => chosen().filter((box) => box.value !== NONE);
  const isolate = (n) => '\u2066' + n + '\u2069';   // a number inside Arabic text
  const count = (n) => (n === 1 ? 'بند واحد' : n === 2 ? 'بندين' : isolate(n) + (n < 11 ? ' بنود' : ' بند'));

  // ---- the card
  function cardButton(box) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chg-item' + (box.checked ? ' on' : '');
    button.dataset.pick = box.value;
    button.setAttribute('aria-pressed', box.checked);
    button.append(box.nextElementSibling.cloneNode(true));
    all('mark', button).forEach((mark) => mark.replaceWith(mark.textContent));
    button.addEventListener('click', () => {
      box.checked = many ? !box.checked : true;
      changed(box);
      form.querySelector(`[data-pick="${box.value}"]`).focus({ preventScroll: true });   // drawn again: stay on the same item
    });
    return button;
  }

  function drawCard() {
    const added = items().filter((box) => !suggested.includes(box.value));
    const known = suggested.map((id) => boxes.find((box) => box.value === id)).filter(Boolean);
    const rows = [...added, ...known];
    if (!suggested.includes(NONE)) rows.push(boxes.find((box) => box.value === NONE));
    $('picks').replaceChildren(...rows.map(cardButton));
    const n = items().length;
    $('hint').textContent = n > 1 ? 'اخترت ' + count(n)
      : (suggested.length ? 'الأقرب لكلام البلاغ.' : '') + (many ? ' تقدر تختار أكتر من بند.' : '');
    $('hint').hidden = !$('hint').textContent;
    $('done', list).textContent = n && many ? 'تم، اخترت ' + count(n) : 'تم';
  }

  // what saving will do, in words, before it is saved
  function drawSays() {
    const who = form.querySelector('[name=charge]:checked');
    const n = items().length;
    const says = $('says');
    says.hidden = !who || !chosen().length;
    if (says.hidden) return;
    const { name, moves } = who.dataset;
    const score = n > 2 ? 'درجة الـ' + count(n) : n === 2 ? 'درجة البندين' : 'درجة البند';
    const lines = [n ? `لو المشرف لقى نفس المشكلة في الزيارة، ${score} هتتحسب على ${name}${who.value === 'branch' ? '' : '، مش على الفرع'}.`
      : `مفيش درجة هتتغيّر، والبلاغ متسجل على ${name}.`];
    if (moves) lines.push(`البلاغ هيتحوّل من ${form.dataset.now} ${moves.startsWith('ال') ? 'لل' + moves.slice(2) : 'لـ' + moves}، وهي اللي ترد عليه.`);
    says.replaceChildren(...lines.map((line) => Object.assign(document.createElement('p'), { textContent: line })));
  }

  // «مفيش بند متأثر» can't stay beside an item
  function changed(box) {
    if (box.checked) boxes.forEach((other) => { if (other !== box && (box.value === NONE || other.value === NONE)) other.checked = false; });
    if (chosen().length) $('no-item').hidden = true;
    drawCard();
    drawSays();
  }

  // ---- search: the same word written another way is found too («تلاجة»: «الثلاجات», «حوض»: «أحواض»)
  const LETTERS = { 'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ى': 'ي', 'ة': 'ه', 'ث': 'ت' };
  const plain = (word) => word.replace(/[\u064B-\u0652\u0640]/g, '').replace(/[أإآىةث]/g, (c) => LETTERS[c]).toLowerCase().replace(/[^\u0621-\u064Aa-z0-9]/g, '');
  const singular = (word) => { const short = word.replace(/(ات|ه)$/, ''); return short.length > 2 ? short : word; };
  const root = (word) => singular(word.replace(/^(وال|بال|ال|لل)/, ''));
  const forms = (word) => [singular(word), root(word), root(word.replace(/^[وبل]/, '')), root(word).replace(/^ا(..)ا(.)$/, '$1$2')];
  const weak = (word) => word.replace(/[او]/g, '');   // «بلاعة» for «بالوعات»: only when nothing else is found
  const texts = new Map(all('[data-text]').map((el) => [el, el.textContent]));
  const rows = all('[data-report] [data-item]').map((row) => ({
    row, report: row.closest('[data-report]').dataset.report, section: row.closest('[data-in]').dataset.in,
    words: [...all('[data-text]', row).flatMap((el) => texts.get(el).split(/[\s()/]+/)), ...row.closest('[data-in]').dataset.in.split(/\s+/)].map(plain).filter(Boolean).map(forms),
  }));
  let tab = rows.length ? rows[0].report : '';
  let section = '';

  const starts = (found, typed, loose) => found.some((f) => (loose ? weak(f).startsWith(weak(typed)) && weak(typed) : f.startsWith(typed)));
  const match = (typed, loose) => rows.filter((r) => typed.every((t) => r.words.some((found) => starts(found, t, loose))));

  function highlight(typed, loose) {
    texts.forEach((text, el) => {
      if (!typed.length) { if (el.children.length) el.textContent = text; return; }
      el.replaceChildren(...text.split(/(\s+)/).map((word) => {
        const clean = plain(word);
        if (!clean || !typed.some((t) => starts(forms(clean), t, loose))) return word;
        return Object.assign(document.createElement('mark'), { textContent: word });
      }));
    });
  }

  function drawList() {
    const typed = $('find', list).value.trim().split(/\s+/).map(plain).filter(Boolean).map(root);
    let loose = false;
    let found = match(typed, loose);
    if (!found.length) { loose = true; found = match(typed, loose); }
    const here = found.filter((r) => r.report === tab);
    if (!here.some((r) => r.section === section)) section = '';
    const shown = new Set(here.filter((r) => !section || r.section === section));
    rows.forEach((r) => { r.row.hidden = !shown.has(r); });
    all('[data-in]').forEach((part) => { part.hidden = !part.querySelector('[data-item]:not([hidden])'); });
    all('[data-report]').forEach((part) => { part.hidden = part.dataset.report !== tab; });
    all('[data-tab]').forEach((button) => {
      button.setAttribute('aria-pressed', button.dataset.tab === tab);
      button.querySelector('bdi').textContent = found.filter((r) => r.report === button.dataset.tab).length;
    });
    all('[data-section]').forEach((button) => {
      const name = button.dataset.section;
      button.hidden = Boolean(name) && !here.some((r) => r.section === name);
      button.classList.toggle('on', name === section);
      button.setAttribute('aria-pressed', name === section);
    });
    $('empty', list).hidden = found.length > 0;
    $('elsewhere', list).hidden = here.length > 0 || !found.length;
    $('elsewhere', list).dataset.to = found.length ? found[0].report : '';
    highlight(typed, loose);
  }

  function show(report, name = '') {
    tab = report;
    section = name;
    drawList();
    list.scrollTop = 0;
  }

  $('open-list').addEventListener('click', () => {
    $('find', list).value = '';
    const first = rows.find((r) => r.row.querySelector('input').checked);
    show(first ? first.report : tab);
    list.showModal();
    list.scrollTop = 0;
    if (first) first.row.scrollIntoView({ block: 'center' });
  });
  all('[data-close-list]').forEach((button) => button.addEventListener('click', () => list.close()));
  list.addEventListener('click', (e) => {   // a press on the shade around it
    const box = list.getBoundingClientRect();
    if (e.target === list && (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)) list.close();
  });
  all('[data-tab]').forEach((button) => button.addEventListener('click', () => show(button.dataset.tab)));
  all('[data-section]').forEach((button) => button.addEventListener('click', () => show(tab, button.dataset.section)));
  $('elsewhere', list).addEventListener('click', (e) => show(e.currentTarget.dataset.to));
  $('find', list).addEventListener('input', () => show(tab, section));
  $('find', list).addEventListener('keydown', (e) => { if (e.key === 'Enter') e.preventDefault(); });   // not «حفظ»

  boxes.forEach((box) => box.addEventListener('change', () => changed(box)));
  form.addEventListener('change', drawSays);
  form.addEventListener('invalid', () => { $('no-item').hidden = chosen().length > 0; }, true);   // «على مين» is missing: say both
  form.addEventListener('submit', (e) => {
    if (chosen().length) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    $('no-item').hidden = false;
    $('no-item').scrollIntoView({ block: 'center' });
  });
  drawCard();
  drawSays();
})();
