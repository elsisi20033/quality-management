/* Lists to put in order (data-rt-order): «ترتيب التقارير» in الفروع والبنود and «ترتيب لوحة المتابعة» in
   الإعدادات العامة. Each row moves with its ▲ ▼ buttons, or by dragging its ⋮⋮ handle (mouse or finger). The rows
   carry hidden inputs, so the form sends them in their new order. */
(function(){
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-rt-order] [data-rt-up], [data-rt-order] [data-rt-down]'); if (!b) return;
    const li = b.closest('li');
    if (b.hasAttribute('data-rt-up')) { if (li.previousElementSibling) li.previousElementSibling.before(li); }
    else if (li.nextElementSibling) li.nextElementSibling.after(li);
  });
  // pointer events so it also works with a finger on phones
  let row = null;
  document.addEventListener('pointerdown', e => {
    const h = e.target.closest('[data-rt-order] [data-rt-drag]');
    if (!h || e.button > 0 || h.closest('fieldset:disabled')) return;
    e.preventDefault();
    row = h.closest('li'); row.classList.add('dragging'); h.setPointerCapture(e.pointerId);
  });
  document.addEventListener('pointermove', e => {
    if (!row) return;
    const el = document.elementFromPoint(e.clientX, e.clientY), over = el && el.closest('[data-rt-order] li');
    if (!over || over === row || over.parentElement !== row.parentElement) return;
    const r = over.getBoundingClientRect();
    if (e.clientY < r.top + r.height / 2) over.before(row); else over.after(row);
  });
  const end = () => { if (row) { row.classList.remove('dragging'); row = null; } };
  document.addEventListener('pointerup', end); document.addEventListener('pointercancel', end);
})();
