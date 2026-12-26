/* The next page, before the tap. The first links marked data-ahead (in the page's order) are what the person most likely
   opens next: a moment after the page is ready the phone asks for them, and on a computer for the one under the mouse.
   The service worker keeps them for a minute (sw-ahead.js), so the tap shows the page at once.
   How many: «الإعدادات › تسهيل الاستخدام». Only for links whose page changes nothing by being opened: never the
   notifications' links, which mark them as read. */
(function () {
  const most = Number(document.currentScript.dataset.most);
  const net = navigator.connection || {};
  if (!most || !('serviceWorker' in navigator) || !window.isSecureContext || document.body.dataset.copy) return;

  function ask(links) {
    const urls = [...new Set(links.map((a) => a.href.split('#')[0]))];
    const saving = net.saveData || /2g/.test(net.effectiveType || '');   // «توفير البيانات», or a very weak network
    if (!urls.length || saving || !navigator.onLine) return;
    navigator.serviceWorker.ready.then((reg) => { if (reg.active) reg.active.postMessage({ type: 'ahead', urls }); });
  }

  const askFirst = () => ask([...document.querySelectorAll('a[data-ahead]')].filter((a) => a.getClientRects().length).slice(0, most));
  addEventListener('load', () => setTimeout(askFirst, 500));
  document.addEventListener('fresh', askFirst);   // new rows were just shown (live.js)

  let resting = 0;
  document.addEventListener('mouseover', (e) => {
    clearTimeout(resting);
    const link = e.target.closest('a[data-ahead]');
    if (link && matchMedia('(hover:hover)').matches) resting = setTimeout(() => ask([link]), 90);
  });
})();
