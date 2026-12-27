/* Picking photos on a form (complaint, supplier report, corrective action): see _photo_picker.html.
   «صوّر» opens the camera, «من الملفات» picks several at once; every pick is added to the photos picked before
   (a file box alone would forget them), up to the maximum. The photos sent are in the hidden field
   [data-picked]; a script that puts photos back in it (a draft) fires «change» on it and the previews follow. */
(function () {
  const supportsDT = (() => { try { new DataTransfer(); return true; } catch (e) { return false; } })();

  function start(box) {
    const sent = box.querySelector('[data-picked]');
    const picks = [...box.querySelectorAll('[data-pick]')];
    const previews = box.querySelector('.previews');
    const max = parseInt(box.dataset.max, 10) || 6;
    const have = parseInt(box.dataset.have, 10) || 0;
    if (!supportsDT) {   // old browser: each button sends what it holds (a new pick replaces that button's)
      picks.forEach((p) => { p.name = sent.name; });
      sent.removeAttribute('name');
      return;
    }
    let picked = [];

    function show() {
      previews.replaceChildren(...picked.map((f, i) => {
        const t = document.createElement('span');
        t.className = 'thumb new';
        const img = document.createElement('img');
        img.alt = 'صورة جديدة';
        img.src = URL.createObjectURL(f);
        const x = document.createElement('span');
        x.className = 'x';
        x.textContent = 'شيل';
        t.append(img, x);
        // «ارسم على الصورة» (photo-draw.js, while its setting is on)
        if (window.QADraw && !box.hasAttribute('data-no-draw')) {
          t.append(window.QADraw.button(() => f, (drawn) => { picked[i] = drawn; send(); }));
        }
        x.addEventListener('click', () => { picked.splice(i, 1); send(); });
        return t;
      }));
      box.querySelectorAll('.add-photo').forEach((l) => l.classList.toggle('full', have + picked.length >= max));
    }
    function send() {
      const dt = new DataTransfer();
      picked.forEach((f) => dt.items.add(f));
      sent.files = dt.files;
      sent.dispatchEvent(new Event('change', { bubbles: true }));   // previews follow, drafts are saved
    }
    sent.addEventListener('change', () => { picked = [...sent.files]; show(); });

    picks.forEach((p) => p.addEventListener('change', () => {
      const room = max - have - picked.length;
      const files = [...p.files];
      if (files.length > room) alert('أقصى عدد ' + max + ' صور، اتاخد أول ' + Math.max(room, 0) + ' بس.');
      picked = picked.concat(files.slice(0, Math.max(room, 0)));
      p.value = '';   // the same photo can be picked again after it is taken away
      send();
    }));
  }

  // a card added later (claims-form.js) starts its own pickers
  window.QAPhotoPickers = (root) => root.querySelectorAll('[data-picker]').forEach(start);
  window.QAPhotoPickers(document);
})();
