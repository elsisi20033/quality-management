/* Drawing on a photo before it is sent: a circle, an arrow or a free line on the problem, so nobody has to guess where
   it is. A form that picks photos puts a pencil on each new photo's preview:
     preview.append(window.QADraw.button(() => file, (drawn) => … ))
   Pressing it opens the photo large, and «تم» hands back a new file with the drawing on it.
   base.html loads this file while «الرسم على الصورة» is on («الإعدادات › تسهيل الاستخدام»). The look is in easier.css. */
(function () {
  const SIDE = parseInt(document.currentScript.dataset.side, 10) || 1600;   // the longest edge a photo is kept at
  const RED = getComputedStyle(document.documentElement).getPropertyValue('--brand-red').trim();
  const icon = (shape) => '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + shape + '</svg>';
  const PENCIL = icon('<path d="M4 20h4L19 9l-4-4L4 16z"/>');
  const TOOLS = [
    { key: 'circle', label: 'دايرة', icon: icon('<ellipse cx="12" cy="12" rx="9" ry="7"/>') },
    { key: 'arrow', label: 'سهم', icon: icon('<path d="M19 5 6 18M6 9v9h9"/>') },
    { key: 'free', label: 'رسم حر', icon: PENCIL },
  ];
  // a photo drawn on -> the photo as it was and its marks: opened again, it goes on from there
  const drawnFrom = new WeakMap();

  let box, canvas, pen;          // the window and its drawing area, made once, on the first photo opened
  let photo, file, marks, done;  // what is open now: the picture, its file, what is drawn on it, who asked
  let tool = 'circle', current = null;   // the mark under the finger

  /* ---------- the marks ---------- */
  function pathOf(mark) {
    const path = new Path2D();
    const [x1, y1] = mark.points[0], [x2, y2] = mark.points[mark.points.length - 1];
    if (mark.tool === 'circle') {
      path.ellipse((x1 + x2) / 2, (y1 + y2) / 2, Math.abs(x2 - x1) / 2, Math.abs(y2 - y1) / 2, 0, 0, 2 * Math.PI);
      return path;
    }
    mark.points.forEach(([x, y], n) => (n ? path.lineTo(x, y) : path.moveTo(x, y)));
    if (mark.tool === 'arrow') {   // its head: two short lines back from the end
      const angle = Math.atan2(y2 - y1, x2 - x1), head = Math.min(canvas.width, canvas.height) / 14;
      [angle - 2.5, angle + 2.5].forEach((side) => {
        path.moveTo(x2, y2);
        path.lineTo(x2 + head * Math.cos(side), y2 + head * Math.sin(side));
      });
    }
    return path;
  }

  function show() {
    const width = Math.max(4, Math.min(canvas.width, canvas.height) / 90);
    pen.drawImage(photo, 0, 0, canvas.width, canvas.height);
    pen.lineCap = pen.lineJoin = 'round';
    marks.map(pathOf).forEach((path) => {
      // white under the red, so the mark shows on a red or a dark photo too
      [['#fff', width * 1.7], [RED, width]].forEach(([color, size]) => {
        pen.strokeStyle = color;
        pen.lineWidth = size;
        pen.stroke(path);
      });
    });
    box.querySelector('[data-back]').disabled = !marks.length;
  }

  // a tap without moving: a circle around the place, or an arrow to it
  function growTap(mark) {
    const [x, y] = mark.points[0], r = Math.min(canvas.width, canvas.height) / 8;
    if (mark.tool === 'circle') mark.points = [[x - r, y - r], [x + r, y + r]];
    else if (mark.tool === 'arrow') mark.points = [[x + r * 1.5, y - r * 1.5], [x, y]];
    else mark.points.push([x + 1, y]);
  }

  function isTap(mark) {
    const [x, y] = mark.points[0], small = Math.min(canvas.width, canvas.height) / 40;
    return mark.points.every(([a, b]) => Math.hypot(a - x, b - y) < small);
  }

  /* ---------- the finger ---------- */
  function listenToFinger() {
    // from the screen to the photo's own pixels
    const place = (e) => {
      const r = canvas.getBoundingClientRect();
      return [(e.clientX - r.left) * canvas.width / r.width, (e.clientY - r.top) * canvas.height / r.height];
    };
    canvas.addEventListener('pointerdown', (e) => {
      if (!e.isPrimary || current) return;
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      current = { tool, points: [place(e)] };
      marks.push(current);
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!current || !e.isPrimary) return;
      if (current.tool === 'free') current.points.push(place(e));
      else current.points[1] = place(e);
      show();
    });
    canvas.addEventListener('pointerup', (e) => {
      if (!current || !e.isPrimary) return;
      if (isTap(current)) growTap(current);
      current = null;
      show();
    });
    canvas.addEventListener('pointercancel', () => {   // the phone took the touch for something else
      if (current) marks.pop();
      current = null;
      show();
    });
  }

  /* ---------- the window ---------- */
  function build() {
    box = document.createElement('dialog');
    box.className = 'draw';
    box.setAttribute('aria-labelledby', 'drawTitle');
    box.innerHTML = '<div class="draw-head"><button type="button" class="btn ghost" data-cancel>إلغاء</button>'
      + '<h2 id="drawTitle">ارسم على الصورة</h2><button type="button" class="btn" data-done>تم</button></div>'
      + '<div class="draw-photo"><canvas></canvas></div>'
      + '<div class="draw-foot"><p>حرّك صباعك على مكان المشكلة، أو دوس عليه.</p><div class="draw-tools">'
      + TOOLS.map((t) => '<button type="button" data-tool="' + t.key + '">' + t.icon + t.label + '</button>').join('')
      + '<button type="button" data-back>' + icon('<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>') + 'تراجع</button></div></div>';
    canvas = box.querySelector('canvas');
    pen = canvas.getContext('2d');
    box.querySelectorAll('[data-tool]').forEach((b) => b.addEventListener('click', () => choose(b.dataset.tool)));
    box.querySelector('[data-back]').addEventListener('click', () => { marks.pop(); show(); });
    box.querySelector('[data-cancel]').addEventListener('click', () => box.close());
    box.querySelector('[data-done]').addEventListener('click', finish);
    box.addEventListener('close', () => photo.close());   // a large picture: give its memory back
    listenToFinger();
    document.body.appendChild(box);
  }

  function choose(key) {
    tool = key;
    box.querySelectorAll('[data-tool]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tool === key)));
  }

  async function open(picked, onDone) {
    const from = drawnFrom.get(picked) || { file: picked, marks: [] };
    let picture;
    try {
      picture = await createImageBitmap(from.file, { imageOrientation: 'from-image' });
    } catch (e) {   // a kind of photo this browser can't open (HEIC on a computer)
      if (window.QAToast) window.QAToast('الصورة دي مش بتتفتح للرسم على الجهاز ده.', 'error');
      return;
    }
    if (!box) build();
    [photo, file, marks, done, current] = [picture, from.file, [...from.marks], onDone, null];
    const scale = Math.min(1, SIDE / Math.max(photo.width, photo.height));
    canvas.width = Math.round(photo.width * scale);
    canvas.height = Math.round(photo.height * scale);
    choose(tool);
    show();
    box.showModal();
  }

  async function finish() {
    if (!marks.length) {   // nothing drawn, or all of it taken back: the photo as it was
      done(file);
      box.close();
      return;
    }
    const blob = await new Promise((ready) => canvas.toBlob(ready, 'image/jpeg', 0.88));
    if (!blob) return;
    const drawn = new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' });
    drawnFrom.set(drawn, { file, marks });
    done(drawn);
    box.close();
  }

  const canDraw = window.createImageBitmap && window.HTMLDialogElement && HTMLDialogElement.prototype.showModal;
  window.QADraw = {
    // the pencil for a photo's preview. `file()` gives the photo as it is now, `onDone` gets the one drawn on
    // ('' = nothing to add: an old browser, or not a photo)
    button(file, onDone) {
      if (!canDraw || !file().type.startsWith('image/')) return '';
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'draw-btn';
      b.setAttribute('aria-label', 'ارسم على الصورة');
      b.innerHTML = PENCIL;
      b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); open(file(), onDone); });
      return b;
    },
  };
})();
