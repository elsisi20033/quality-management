/* The form of a محضر: in each ruling, an ending with no penalty (البراءة …) hides the penalties, a ticked penalty opens its
   amount, and «مدة مفتوحة» switches the amount off. What is hidden is dropped by the server too (legal/rulings.py). */
(function () {
  const form = document.getElementById('lglForm');

  function draw(box) {
    const ending = box.querySelector('[data-ending]:checked');
    const free = box.querySelector('[data-free]');
    free.hidden = !ending;
    free.querySelector('b').textContent = ending ? ending.value : '';
    box.querySelector('[data-penalties]').hidden = !!ending;
    box.querySelectorAll('[data-penalty]').forEach((tick) => {
      const amount = box.querySelector('[data-amount="' + tick.value + '"]');
      const open = amount.querySelector('[data-open]');
      amount.hidden = !tick.checked;
      amount.querySelectorAll('.input').forEach((el) => { el.disabled = !!(open && open.checked); });
    });
  }

  form.querySelectorAll('[data-degree]').forEach((box) => {
    let chosen = box.querySelector('[data-ending]:checked');
    box.addEventListener('click', (e) => {   // a second tap on the chosen ending takes it off
      if (!e.target.matches('[data-ending]')) return;
      if (e.target === chosen) { e.target.checked = false; chosen = null; } else chosen = e.target;
      draw(box);
    });
    box.addEventListener('change', () => {   // the arrow keys move between the endings with no click
      chosen = box.querySelector('[data-ending]:checked');
      draw(box);
    });
    draw(box);
  });

  const wrong = document.getElementById('lglWrong');
  if (wrong) window.QAFieldErrors(form, JSON.parse(wrong.textContent));
})();
