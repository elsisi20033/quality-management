/* Ready answers: the chips under a box write in it what was written before, so there is less to type. A tap adds the
   chip's words on a line of their own, a second tap on it takes them away, and the box is edited as usual.
   In a page: <div class="tips" data-for="the box's id"><button type="button" class="tip">…</button></div>, with `data-text`
   on a chip that writes something else than its own words. */
(function () {
  const wordsOf = (chip) => (chip.dataset.text || chip.textContent).trim().replace(/\r\n/g, '\n');
  const linesOf = (box) => '\n' + box.value.replace(/\r\n/g, '\n') + '\n';
  const isIn = (box, words) => linesOf(box).includes('\n' + words + '\n');

  document.addEventListener('click', (e) => {
    const chip = e.target.closest('.tips .tip');
    if (!chip) return;
    const box = document.getElementById(chip.closest('.tips').dataset.for), words = wordsOf(chip);
    if (isIn(box, words)) box.value = linesOf(box).replace('\n' + words + '\n', '\n').trim();
    else if (!box.value.includes(words)) box.value = (box.value.trim() + '\n' + words).trim();
    box.dispatchEvent(new Event('input', { bubbles: true }));   // as if it was typed: the page keeps it
  });

  // a chip whose words are in the box looks chosen
  function mark(tips) {
    const box = document.getElementById(tips.dataset.for);
    tips.querySelectorAll('.tip').forEach((chip) => chip.setAttribute('aria-pressed', String(isIn(box, wordsOf(chip)))));
  }
  document.addEventListener('input', (e) => {
    const tips = e.target.id && document.querySelector('.tips[data-for="' + e.target.id + '"]');
    if (tips) mark(tips);
  });
  document.querySelectorAll('.tips').forEach(mark);
})();
