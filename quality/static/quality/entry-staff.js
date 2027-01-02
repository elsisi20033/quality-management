/* The «new report» form: the employees' names inside the health certificates' item (quality/hr/). Counts the marks, and
   rates the item from them when the settings say so. entry.js calls QAEntry.staff() before it adds up the score, so the
   marks that come back with a draft are counted too. */
(function () {
  const E = window.QAEntry;
  const list = document.querySelector('[data-staff-list]');
  if (!list) return;
  const item = list.closest('.item');
  const people = [...list.querySelectorAll('[data-person]')];
  const show = (name, n) => { list.querySelector('[data-staff-' + name + ']').textContent = n; };
  const markOf = (person) => { const c = person.querySelector('input:checked'); return c ? c.value : ''; };
  const isLeft = (person) => person.hasAttribute('data-needed') && !markOf(person);

  // only when it is rated by itself: nothing until every name is marked, then its best or its problem
  function rate(missing, left) {
    if (!item.hasAttribute('data-staff')) return;
    const options = [...item.querySelectorAll('.seg input')];
    const problem = options.find((o) => o.hasAttribute('data-problem'));
    options.forEach((o) => { o.checked = !left && (missing ? o === problem : o === options[0]); });
  }

  E.staff = () => {
    const missing = people.filter((p) => markOf(p) === '0').length;
    const left = people.filter(isLeft).length;
    show('have', people.filter((p) => markOf(p) === '1').length);
    show('missing', missing);
    show('left', left);
    list.querySelector('[data-staff-left-box]').hidden = !left;
    list.querySelector('[data-staff-all]').hidden = !left;
    people.forEach((p) => p.classList.toggle('left', isLeft(p)));
    rate(missing, left);
  };

  list.querySelector('[data-staff-all]').addEventListener('click', () => {
    people.filter(isLeft).forEach((p) => { p.querySelector('input[type="radio"][value="1"]').checked = true; });
    list.dispatchEvent(new Event('change', { bubbles: true }));   // updates the score, keeps the draft
  });
  E.update();
})();
