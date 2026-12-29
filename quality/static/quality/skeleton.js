/* The grey shapes of skeleton.css. Loaded while «شكل المحتوى وهو بيحمّل» is on:
   - QASkeleton.rows(box): lines in the place of a list that is on its way (quick-search.js)
   - QASkeleton.photos(): every photo of the page that hasn't arrived yet; the shape goes when it does */
(function () {
  function rows(box) {
    const line = () => { const el = document.createElement('span'); el.className = 'sk'; return el; };
    box.replaceChildren(...[1, 2, 3].map(() => {
      const row = document.createElement('div');
      row.className = 'sk-row';
      row.setAttribute('aria-hidden', 'true');
      row.append(line(), line());
      return row;
    }));
  }

  function photos() {
    document.querySelectorAll('.thumbs img').forEach((photo) => {
      if (photo.complete) return;
      photo.classList.add('sk');
      ['load', 'error'].forEach((name) => photo.addEventListener(name, () => photo.classList.remove('sk'), { once: true }));
    });
  }

  window.QASkeleton = { rows, photos };
  photos();
})();
