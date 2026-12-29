/* Sheets (sheet.css): what a phone's sheet does when it is touched. Every element with the class `sheet` gets a short line
   on top; pulling it down by that line or by its title closes the sheet, and so does a tap on the shade behind a dialog.
   What was typed in it stays there for the next time it opens. */
(function () {
  const phone = matchMedia('(max-width:720px)');
  const FAR = 90;       // pulled this far (px), it closes
  const FAST = 0.5;     // or this fast (px in a millisecond), a flick

  function close(sheet) {
    if (sheet.close) sheet.close();            // a <dialog>
    else sheet.closest('details').open = false;   // the menu under the person's name
  }

  // after the finger leaves: down and closed, or back up to its place
  function letGo(sheet, closing) {
    sheet.classList.add('letting-go');
    sheet.style.translate = closing ? '0 100%' : '0 0';
    setTimeout(() => {
      if (closing) close(sheet);
      sheet.classList.remove('letting-go');
      sheet.style.translate = '';
    }, 200);
  }

  function pullable(sheet, handle) {
    let from = null, down = 0, since = 0;
    handle.addEventListener('pointerdown', (e) => {
      if (!phone.matches || e.button > 0 || e.target.closest('button, a')) return;
      from = e.clientY;
      down = 0;
      since = e.timeStamp;
      handle.setPointerCapture(e.pointerId);
    });
    handle.addEventListener('pointermove', (e) => {
      if (from === null) return;
      down = Math.max(0, e.clientY - from);
      sheet.style.translate = '0 ' + down + 'px';
    });
    const end = (e) => {
      if (from === null) return;
      from = null;
      if (!down) { sheet.style.translate = ''; return; }
      const flick = down > 24 && down / Math.max(1, e.timeStamp - since) > FAST;
      letGo(sheet, e.type === 'pointerup' && (down > FAR || flick));
    };
    handle.addEventListener('pointerup', end);
    handle.addEventListener('pointercancel', end);
  }

  document.querySelectorAll('.sheet').forEach((sheet) => {
    const grip = document.createElement('div');
    grip.className = 'sheet-grip';
    grip.setAttribute('aria-hidden', 'true');   // the close button is there for a screen reader and the keyboard
    sheet.prepend(grip);
    [grip, ...sheet.querySelectorAll(':scope > .me-head, :scope > h2, :scope > form > h2')].forEach((el) => pullable(sheet, el));
    if (sheet.tagName !== 'DIALOG') return;
    sheet.addEventListener('click', (e) => {
      const box = sheet.getBoundingClientRect();
      // the shade is a part of the dialog, outside its box
      if (e.target === sheet && phone.matches && e.clientY < box.top) sheet.close();
    });
  });

  // the keyboard covers the bottom of the screen without moving what is fixed there: sheet.css lifts the sheet by --kb
  const seen = window.visualViewport;
  if (!seen) return;
  function lift() {
    const covered = seen.scale > 1.01 ? 0 : Math.max(0, Math.round(innerHeight - seen.height - seen.offsetTop));   // zoomed in: no keyboard
    document.documentElement.style.setProperty('--kb', covered + 'px');
  }
  seen.addEventListener('resize', lift);
  seen.addEventListener('scroll', lift);
})();
