/* Phone notifications (Web Push): the switch on the bell's page («التنبيهات») turns them on/off for THIS phone.
   Once on, every page visit quietly re-sends the phone's subscription to the app when it changed (new login,
   browser renewed it), and logging out turns them off on this phone. Server side: quality/push.py. */
(function () {
  'use strict';
  const body = document.body;
  const USER = body.dataset.user || '';
  const STORE = 'qa-push';          // {user, endpoint, at, site} once this phone is signed up
  const supported = window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;

  function csrf() {
    const t = document.querySelector('[name=csrfmiddlewaretoken]');
    if (t) return t.value;
    const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function post(url, data) {
    return fetch(url, { method: 'POST', credentials: 'same-origin', body: JSON.stringify(data || {}),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() } })
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
  }
  function saved() { try { return JSON.parse(localStorage.getItem(STORE) || 'null'); } catch (e) { return null; } }
  function save(v) { try { if (v) localStorage.setItem(STORE, JSON.stringify(v)); else localStorage.removeItem(STORE); } catch (e) { /* ignore */ } }
  function keyBytes(k) {
    const s = atob(k.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - k.length % 4) % 4));
    return Uint8Array.from(s, (c) => c.charCodeAt(0));
  }
  async function registration() {
    await navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    return navigator.serviceWorker.ready;
  }
  async function current() {
    if (!supported) return null;
    const reg = await registration();
    return reg.pushManager.getSubscription();
  }

  async function turnOn() {
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') throw new Error(perm === 'denied' ? 'denied' : 'dismissed');
    const reg = await registration();
    const key = (await (await fetch('/push/key/', { credentials: 'same-origin' })).json()).key;
    let sub = await reg.pushManager.getSubscription();
    // a subscription made with another key (or none) can't be used: start over
    if (sub && sub.options && sub.options.applicationServerKey) {
      const old = new Uint8Array(sub.options.applicationServerKey), want = keyBytes(key);
      if (old.length !== want.length || old.some((b, i) => b !== want[i])) { await sub.unsubscribe(); sub = null; }
    }
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
    await post('/push/subscribe/', sub.toJSON());
    save({ user: USER, endpoint: sub.endpoint, at: Date.now(), site: location.host });
  }

  async function turnOff() {
    const sub = await current();
    save(null);
    if (sub) {
      await post('/push/unsubscribe/', { endpoint: sub.endpoint }).catch(() => {});
      await sub.unsubscribe().catch(() => {});
    }
  }

  // every visit: keep the app's copy of this phone's subscription up to date
  async function refresh() {
    const s = saved();
    if (!supported || !s || Notification.permission !== 'granted') return;
    const sub = await current();
    if (s.user !== USER) {     // someone else logged in on this phone: they turn it on themselves
      if (sub) await sub.unsubscribe();   // first, or the one before would go on getting theirs here
      save(null);
      return;
    }
    if (!sub) { await turnOn().catch(() => save(null)); return; }
    // no `site`: signed up before the app kept the address (forget_other_addresses in push.py needs it)
    if (sub.endpoint !== s.endpoint || s.site !== location.host || !s.at || Date.now() - s.at > 7 * 864e5) {
      await post('/push/subscribe/', sub.toJSON());
      save({ user: USER, endpoint: sub.endpoint, at: Date.now(), site: location.host });
    }
  }

  // leaving: this phone stops getting this account's notifications (the server forgets it too)
  document.querySelectorAll('form[action$="/logout/"]').forEach((f) => f.addEventListener('submit', () => {
    if (!saved()) return;
    save(null);
    current().then((sub) => sub && sub.unsubscribe()).catch(() => {});
  }));

  // the card on the bell's page
  const card = document.getElementById('pushCard');
  if (card) {
    const sw = card.querySelector('#pushSwitch'), state = card.querySelector('#pushState'),
      testBtn = card.querySelector('#pushTest'), hint = card.querySelector('#pushHint');
    function show(on, text) {
      sw.setAttribute('aria-checked', on ? 'true' : 'false');
      testBtn.hidden = !on;
      state.textContent = text;
    }
    async function render() {
      if (!supported) {
        sw.disabled = true;
        if (ios && !standalone) {
          show(false, 'على الآيفون: ضيف البرنامج للشاشة الرئيسية الأول (زرار المشاركة ⬆️ ثم «إضافة إلى الشاشة الرئيسية»)، وافتحه من الأيقونة، وبعدين شغّل الإشعارات من هنا. محتاج iOS 16.4 أو أحدث.');
        } else {
          show(false, 'المتصفح ده مش بيدعم الإشعارات. افتح البرنامج من Chrome على أندرويد أو من الأيقونة على الآيفون.');
        }
        return;
      }
      if (Notification.permission === 'denied') {
        show(false, 'الإشعارات مقفولة للبرنامج من إعدادات الموبايل. افتح إعدادات المتصفح/التطبيق ← الإشعارات ← اسمح، وبعدين ارجع هنا.');
        return;
      }
      const sub = await current().catch(() => null);
      const on = !!(sub && saved() && Notification.permission === 'granted');
      show(on, on ? 'شغالة على الموبايل ده: أي تنبيه جديد هيظهرلك زي رسالة الواتساب حتى لو البرنامج مقفول.'
        : 'مقفولة على الموبايل ده. شغّلها علشان التنبيهات توصلك زي رسالة الواتساب حتى لو البرنامج مقفول.');
    }
    sw.addEventListener('click', async () => {
      const on = sw.getAttribute('aria-checked') === 'true';
      sw.disabled = true;
      hint.textContent = '';
      try {
        // the browser's push service can hang with no answer (no Google services on the phone, blocked network)
        const limit = new Promise((_, no) => setTimeout(() => no(new Error('timeout')), 25000));
        await Promise.race([on ? turnOff() : turnOn(), limit]);
      } catch (e) {
        hint.textContent = e.message === 'denied' ? 'رفضت الإذن. لو عايز تشغلها، اسمح بالإشعارات من إعدادات الموبايل.'
          : e.message === 'dismissed' ? 'لازم تدوس «سماح» علشان الإشعارات تشتغل.'
          : e.message === 'timeout' ? 'الموبايل ماردّش. اتأكد إن النت شغال وجرّب تاني (على أندرويد لازم خدمات جوجل تكون شغالة).'
          : 'حصلت مشكلة، اتأكد إن النت شغال وجرّب تاني.';
      }
      sw.disabled = false;
      render();
    });
    testBtn.addEventListener('click', () => {
      testBtn.disabled = true;
      post('/push/test/').then((d) => {
        hint.textContent = d.ok ? 'اتبعت إشعار تجربة، المفروض يظهرلك دلوقتي.' : 'مقدرناش نبعت. اقفل الإشعارات وشغلها تاني.';
      }).catch(() => { hint.textContent = 'مقدرناش نبعت، اتأكد إن النت شغال.'; })
        .finally(() => { testBtn.disabled = false; });
    });
    card.hidden = false;
    render();
  }

  if (USER) refresh().catch(() => {});
})();
