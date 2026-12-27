/* The photo viewer, the same on every page (base.html loads it): a tap on any photo inside a `.thumbs` row opens it
   large, and the person moves between all the photos the page shows: the two arrows, a swipe, or the keyboard's
   arrows. The words under it are the photo's `alt`. A tap beside the buttons, × or Escape closes it.
   Nothing to add in a page: put the photos in a `.thumbs` row. The look is «.lightbox» in base.css. */
(function () {
  const PHOTOS = '.thumbs img';
  const SWIPE = 45;   // how far a finger moves sideways (px) to count as a swipe
  let box, big, words, count, next, prev, draw;   // the viewer's parts, made once, on the first photo opened
  let photos = [], at = 0;                  // the page's photos, and which one is open

  // the photo at its full size: where its link goes, or the picture itself (a form's photos have no link), which may be the
  // small copy of it («?small=1», media.py)
  function address(img) {
    const link = img.closest('a[href]');
    return link ? link.href : img.src.replace(/\?small=1$/, '');
  }
  // a photo in a closed part of the page, or still being made small, is left out
  const isShown = (img) => img.getAttribute('src') && img.getClientRects().length > 0;

  function button(name, label, sign, onTap) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'lb-btn ' + name;
    b.setAttribute('aria-label', label);
    b.dir = 'ltr';   // in Arabic text the browser turns ‹ and › around
    b.textContent = sign;
    b.addEventListener('click', (e) => { e.stopPropagation(); onTap(); });
    return b;
  }

  function build() {
    box = document.createElement('dialog');
    box.className = 'lightbox';
    box.setAttribute('aria-label', 'عرض الصور');
    big = document.createElement('img');
    big.addEventListener('load', () => big.classList.remove('loading'));
    big.addEventListener('error', () => {   // no connection: the small one is better than nothing
      big.classList.remove('loading');
      if (big.src !== photos[at].src) big.src = photos[at].src;
    });
    words = document.createElement('span');
    count = document.createElement('bdi');
    count.className = 'num';
    const foot = document.createElement('div');
    foot.className = 'lb-foot';
    foot.setAttribute('aria-live', 'polite');
    foot.append(words, count);
    // the page reads from right to left, so the next photo is on the left
    next = button('lb-next', 'الصورة اللي بعدها', '‹', () => move(1));
    prev = button('lb-prev', 'الصورة اللي قبلها', '›', () => move(-1));
    // a photo that isn't sent yet can be drawn on: the same as the pencil on its preview (photo-draw.js)
    draw = button('lb-draw', 'ارسم على الصورة', 'ارسم على الصورة', () => { const go = pencil(); box.close(); go.click(); });
    box.append(button('lb-close', 'اقفل الصورة', '×', () => box.close()), big, prev, next, draw, foot);
    box.addEventListener('click', () => box.close());
    listenToSwipes();
    document.body.appendChild(box);
  }

  const pencil = () => photos[at].parentElement.querySelector('.draw-btn');

  function show() {
    const img = photos[at], url = address(img);
    if (big.src !== url) { big.classList.add('loading'); big.src = url; }
    big.alt = words.textContent = img.alt;
    count.textContent = (at + 1) + ' / ' + photos.length;
    count.hidden = next.hidden = prev.hidden = photos.length < 2;
    next.disabled = at === photos.length - 1;
    prev.disabled = at === 0;
    draw.hidden = !pencil();
  }

  function move(step) {
    const to = at + step;
    if (to < 0 || to >= photos.length) return;
    at = to;
    show();
  }

  function listenToSwipes() {
    let start = null;
    const zoomed = () => window.visualViewport && window.visualViewport.scale > 1.05;   // then a finger moves inside the photo
    box.addEventListener('touchstart', (e) => {
      start = e.touches.length === 1 && !zoomed() ? e.touches[0] : null;
    }, { passive: true });
    box.addEventListener('touchend', (e) => {
      if (!start) return;
      const x = e.changedTouches[0].clientX - start.clientX, y = e.changedTouches[0].clientY - start.clientY;
      start = null;
      if (Math.abs(x) > SWIPE && Math.abs(x) > Math.abs(y)) move(x > 0 ? 1 : -1);
    });
  }

  document.addEventListener('click', (e) => {
    // a link opened with Enter: the click is on the link, not on the picture in it
    const link = e.target.closest('.thumbs a');
    const img = link ? link.querySelector('img') : e.target.closest(PHOTOS);
    if (!img || !isShown(img) || e.ctrlKey || e.metaKey || e.shiftKey) return;   // with Ctrl: a new tab, as any link
    openAt(img, e);
  });

  function openAt(img, e) {
    if (!box) build();
    if (!box.showModal) return;   // an old browser: the link opens the photo by itself
    e.preventDefault();           // no link followed, and a photo on a form isn't ticked for deleting
    photos = [...document.querySelectorAll(PHOTOS)].filter(isShown);
    at = photos.indexOf(img);
    show();
    box.showModal();
  }

  document.addEventListener('keydown', (e) => {
    if (!box || !box.open) return;
    if (e.key === 'ArrowLeft') move(1);
    if (e.key === 'ArrowRight') move(-1);
  });
})();
