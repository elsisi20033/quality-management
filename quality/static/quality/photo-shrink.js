/* A photo is made small on the phone before it is sent: a phone's photo is 3 to 8 MB, and on a weak connection a form
   with a few of them never arrives. Used by every form with photos:
     QAShrink(file) -> a promise of the small photo, or of the same file when it can't or needn't be made smaller
   The longest edge comes from «الإعدادات العامة»; the quality here is only for sending (the server makes the final copy
   with its own quality setting). */
(function () {
  const SIDE = parseInt(document.currentScript.dataset.side, 10) || 1600, QUALITY = 0.82;
  const LIGHT = 1024 * 1024;     // up to this size, a photo that isn't too large goes as it is
  const asked = new WeakMap();   // a photo -> its answer, so it is never made small twice
  let last = Promise.resolve();  // one at a time: several large photos open together fill a small phone's memory

  async function shrink(file) {
    try {
      const picture = await createImageBitmap(file, { imageOrientation: 'from-image' });
      const longest = Math.max(picture.width, picture.height);
      if (longest <= SIDE && file.size <= LIGHT) { picture.close(); return file; }
      const scale = Math.min(1, SIDE / longest);
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(picture.width * scale);
      canvas.height = Math.round(picture.height * scale);
      const pen = canvas.getContext('2d');
      pen.fillStyle = '#fff';   // behind a transparent picture
      pen.fillRect(0, 0, canvas.width, canvas.height);
      pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
      picture.close();
      const blob = await new Promise((ready) => canvas.toBlob(ready, 'image/jpeg', QUALITY));
      if (!blob || blob.size >= file.size) return file;
      return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' });
    } catch (e) {
      return file;   // e.g. HEIC on a computer, or an old browser: the server will handle or refuse it
    }
  }

  window.QAShrink = function (file) {
    if (!file.type.startsWith('image/')) return Promise.resolve(file);
    if (!asked.has(file)) {
      last = last.then(() => shrink(file));
      asked.set(file, last);
      last.then((small) => { if (!asked.has(small)) asked.set(small, Promise.resolve(small)); });
    }
    return asked.get(file);
  };
})();
