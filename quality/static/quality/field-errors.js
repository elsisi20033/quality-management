/* Shows what is wrong in a long form: a list on top whose lines open their field, and each message again under it.
   window.QAFieldErrors(form, [{text, field}]): `field` is the input's name ('' = about the whole form). */
window.QAFieldErrors = function (form, list) {
  form.querySelectorAll('.field-err[data-by-list]').forEach((el) => el.remove());
  form.querySelectorAll('.field.wrong').forEach((el) => el.classList.remove('wrong'));
  form.querySelectorAll('[aria-invalid]').forEach((el) => { el.removeAttribute('aria-invalid'); el.removeAttribute('aria-describedby'); });
  let box = document.getElementById('cmpErrors');
  if (!list.length) { if (box) box.remove(); return; }
  if (!box) {
    box = document.createElement('div');
    box.id = 'cmpErrors';
    box.className = 'card note-box forced err-list';
    box.setAttribute('role', 'alert');
    form.before(box);
  }
  box.replaceChildren(...list.map(({ text, field }, n) => {
    const line = document.createElement('div');
    const input = field && form.querySelector('[name="' + CSS.escape(field) + '"]');
    const holder = input && input.closest('.field');
    if (!holder) { line.textContent = text; return line; }
    const words = document.createElement('div');
    words.className = 'field-err';
    words.dataset.byList = '';
    words.id = 'err-' + n;
    words.textContent = text;
    holder.append(words);
    holder.classList.add('wrong');
    input.setAttribute('aria-invalid', 'true');
    input.setAttribute('aria-describedby', words.id);
    const go = document.createElement('button');   // the line on top opens its field
    go.type = 'button';
    go.textContent = text;
    go.addEventListener('click', () => { holder.scrollIntoView({ block: 'center' }); input.focus({ preventScroll: true }); });
    line.append(go);
    return line;
  }));
  box.scrollIntoView({ block: 'center' });
};
