/* The «new report» form, part 2 of 3: the note and photo panels of each item. Photos are made smaller on the phone
   before they are sent. Part 1 is entry.js, part 3 entry-save.js. */
(function () {
  const E = window.QAEntry;
  const { $, needsNote, toast } = E;

  /* ---------- per-item note & photo panels ---------- */
  // the longest edge comes from «الإعدادات العامة»; the quality here is only for sending (the server makes the
  // final copy with its own quality setting)
  const MAX_SIDE = parseInt(document.getElementById('f').dataset.photoSide, 10) || 1600, QUALITY = 0.82;
  const photoApi = {};   // item id -> add already-compressed photos (draft restore)
  const supportsDT = (() => { try { new DataTransfer(); return true; } catch (e) { return false; } })();

  document.querySelectorAll('.item').forEach((item) => {
    item.querySelectorAll('[data-open]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const panel = item.querySelector('[data-panel="' + btn.dataset.open + '"]');
        const open = panel.hidden;
        panel.hidden = !open;
        btn.setAttribute('aria-expanded', String(open));
        if (open && btn.dataset.open === 'note') panel.querySelector('textarea').focus();
      });
    });

    const note = item.querySelector('[data-panel="note"] textarea');
    const noteBtn = item.querySelector('[data-open="note"]');
    note.addEventListener('input', () => {
      const has = note.value.trim() !== '';
      noteBtn.classList.toggle('has', has);
      noteBtn.querySelector('[data-note-flag]').textContent = has ? '✓' : '';
      item.classList.toggle('need-note', needsNote(item));
      if (has) item.classList.remove('missing');
    });

    const panel = item.querySelector('[data-panel="photo"]');
    const input = panel.querySelector('input[type=file]');
    const addBox = panel.querySelector('.add-photo');
    const previews = panel.querySelector('.previews');
    const photoBtn = item.querySelector('[data-open="photo"]');
    const max = parseInt(panel.dataset.maxPhotos, 10) || 5;
    let picked = []; // compressed File objects waiting to upload
    const itemId = input.name.replace('photo_', '');

    const keptExisting = () => [...panel.querySelectorAll('input[name=del_photo]')].filter((c) => !c.checked).length;
    function refresh() {
      const total = keptExisting() + picked.length;
      addBox.classList.toggle('full', total >= max);
      photoBtn.querySelector('[data-photo-count]').textContent = total || '';
      photoBtn.classList.toggle('has', total > 0);
      if (supportsDT) {
        const dt = new DataTransfer();
        picked.forEach((f) => dt.items.add(f));
        input.files = dt.files;
      }
    }
    panel.addEventListener('change', (e) => { if (e.target.name === 'del_photo') refresh(); });

    input.addEventListener('change', async () => {
      if (!supportsDT) { refresh(); return; } // old browser: send originals, server shrinks them
      const files = [...input.files].filter((f) => !picked.includes(f));
      const room = max - keptExisting() - picked.length;
      if (files.length > room) toast('أقصى عدد ' + max + ' صور للبند، اتاخد أول ' + Math.max(room, 0) + ' بس.', 'error');
      for (const file of files.slice(0, Math.max(room, 0))) {
        const thumb = newThumb();
        E.pendingPhotos++;
        const small = await compress(file);
        E.pendingPhotos--;
        showPicked(thumb, small);
      }
      refresh();
      E.saveDraftSoon();
    });

    function newThumb() {
      const thumb = document.createElement('span');
      thumb.className = 'thumb new busy';
      thumb.innerHTML = '<img alt=""><span class="tag">جديدة</span><span class="x">حذف</span>';
      previews.appendChild(thumb);
      return thumb;
    }
    function showPicked(thumb, small) {
      let file = small;   // another one takes its place when something is drawn on it
      thumb.classList.remove('busy');
      thumb.querySelector('img').src = URL.createObjectURL(file);
      thumb.querySelector('img').alt = 'صورة جديدة';
      picked.push(file);
      thumb.querySelector('.x').addEventListener('click', (ev) => {
        ev.preventDefault();
        picked = picked.filter((f) => f !== file);
        thumb.remove();
        refresh();
        E.saveDraftSoon();
      });
      if (window.QADraw) {   // «ارسم على الصورة» (photo-draw.js, while its setting is on)
        thumb.append(window.QADraw.button(() => file, (drawn) => {
          picked = picked.map((f) => (f === file ? drawn : f));
          file = drawn;
          thumb.querySelector('img').src = URL.createObjectURL(file);
          refresh();
          E.saveDraftSoon();
        }));
      }
      refresh();
    }
    // a draft brought back from the phone: its photos are already small
    photoApi[itemId] = (files) => {
      if (!supportsDT) return;
      files.slice(0, Math.max(0, max - keptExisting() - picked.length)).forEach((f) => showPicked(newThumb(), f));
      if (files.length) {
        photoBtn.classList.add('has');
      }
    };
  });

  async function compress(file) {
    if (!file.type.startsWith('image/')) return file;
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
      const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
      const c = document.createElement('canvas');
      c.width = Math.round(bmp.width * scale);
      c.height = Math.round(bmp.height * scale);
      const ctx = c.getContext('2d');
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(bmp, 0, 0, c.width, c.height);
      const blob = await new Promise((r) => c.toBlob(r, 'image/jpeg', QUALITY));
      if (!blob || blob.size >= file.size) return file;
      return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' });
    } catch (e) {
      return file; // e.g. HEIC on desktop Chrome — server will handle or reject it
    }
  }

  E.photoApi = photoApi;   // entry-save.js puts the photos of a restored draft back
})();
