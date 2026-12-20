/* «صانع التقارير»: the page's small helpers.
   - choosing another kind of data opens it (its fields are different)
   - each filter row offers the comparisons and values of the field chosen in it; «+ فلتر» adds a row, ✕ removes one
   - «كل يوم / أسبوع / شهر» shows only when grouping by a date */
(function () {
  var form = document.getElementById('bForm');
  if (!form) return;
  var info = JSON.parse((document.getElementById('bFields') || {}).textContent || '{}');

  form.querySelector('[data-b-source]').addEventListener('change', function () {
    location.search = '?data=' + encodeURIComponent(this.value);
  });

  // a filter row: the comparisons of its field, and a list of values when the field has one
  function setupRow(row) {
    var fk = row.querySelector('[data-b-fk]'), fo = row.querySelector('[data-b-fo]');
    var fv = row.querySelector('[data-b-fv]');
    var f = info[fk.value];
    var op = fo.dataset.value || fo.value;
    fo.innerHTML = '';
    (f ? f.ops : []).forEach(function (o) { fo.add(new Option(o[1], o[0], false, o[0] === op)); });
    var value = fv.value;
    var useList = f && f.choices.length && f.kind !== 'text';
    var next = document.createElement(useList ? 'select' : 'input');
    next.className = 'input';
    next.name = 'fv';
    next.setAttribute('data-b-fv', '');
    if (useList) {
      next.add(new Option('اختار…', ''));
      f.choices.forEach(function (c) { next.add(new Option(c[1], c[0], false, c[0] === value)); });
    } else {
      next.value = value;
      next.placeholder = 'القيمة';
      if (f && f.kind === 'date') next.type = 'date';
      if (f && (f.kind === 'num' || f.kind === 'pct')) next.inputMode = 'decimal';
    }
    fv.replaceWith(next);
    fo.dataset.value = '';
    toggleValue(row);
  }

  // «فاضية / مش فاضية» need no value
  function toggleValue(row) {
    var op = row.querySelector('[data-b-fo]').value;
    row.querySelector('[data-b-fv]').hidden = op === 'empty' || op === 'filled';
  }

  var box = document.getElementById('bFilters');
  box.addEventListener('change', function (e) {
    var row = e.target.closest('[data-b-filter]');
    if (e.target.matches('[data-b-fk]')) { row.querySelector('[data-b-fv]').value = ''; setupRow(row); }
    if (e.target.matches('[data-b-fo]')) toggleValue(row);
  });
  box.addEventListener('click', function (e) {
    if (!e.target.matches('[data-b-remove]')) return;
    var row = e.target.closest('[data-b-filter]');
    if (box.children.length > 1) row.remove();
    else { row.querySelector('[data-b-fk]').value = ''; row.querySelector('[data-b-fv]').value = ''; setupRow(row); }
  });
  form.querySelector('[data-b-add]').addEventListener('click', function () {
    var last = box.lastElementChild, row = last.cloneNode(true);
    row.querySelector('[data-b-fk]').value = '';
    row.querySelector('[data-b-fv]').value = '';
    box.appendChild(row);
    setupRow(row);
  });
  box.querySelectorAll('[data-b-filter]').forEach(setupRow);

  // the period of a date grouping
  form.querySelectorAll('[data-b-group]').forEach(function (sel) {
    var period = form.querySelector('[data-b-period="' + sel.dataset.bGroup + '"]');
    function show() {
      var opt = sel.options[sel.selectedIndex];
      period.hidden = !(opt && opt.dataset.date);
    }
    sel.addEventListener('change', show);
    show();
  });
})();
