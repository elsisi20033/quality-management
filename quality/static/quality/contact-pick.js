/* «من جهات الاتصال»: a button under a phone box that opens the phone's contacts and puts the picked number in it.
   Any <input data-contact-pick> gets the button. It shows only where the browser can open the contacts
   (the Contact Picker API: Chrome on Android); elsewhere the box stays as it is and the number is typed. */
(function () {
  if (!('contacts' in navigator) || !('ContactsManager' in window)) return;

  // An Egyptian number as people write it here: +20 10 1234 5678 / 0020... -> 01012345678. Others keep their digits.
  function tidy(raw) {
    let digits = String(raw || '').replace(/[^\d+]/g, '');
    digits = digits.replace(/^\+/, '00');
    if (digits.startsWith('0020')) digits = '0' + digits.slice(4);
    else if (digits.startsWith('20') && digits.length === 12) digits = '0' + digits.slice(2);
    return digits.replace(/\D/g, '');
  }

  document.querySelectorAll('input[data-contact-pick]').forEach((box) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn ghost sm contact-pick';
    btn.textContent = '📇 من جهات الاتصال';
    box.insertAdjacentElement('afterend', btn);

    btn.addEventListener('click', async () => {
      let picked;
      try {
        picked = await navigator.contacts.select(['tel'], { multiple: false });
      } catch (e) {
        return;   // closed without picking, or the phone refused
      }
      const tels = (picked && picked[0] && picked[0].tel) || [];
      if (!tels.length) { alert('الاسم ده مالوش رقم متسجّل'); return; }
      box.value = tidy(tels[0]);
      box.dispatchEvent(new Event('input', { bubbles: true }));   // scripts that watch the box see the new number
    });
  });
})();
