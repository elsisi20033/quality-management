/* The phone's location, for shifts and saved reports (server side: quality/tracking.py).
   - QAGeo.get(): one location → {lat, lng, acc, at} or {error: 'denied' | 'unavailable' | 'timeout' | 'unsupported'}.
   - QAGeo.fill(form): puts the location into the form's geo_* fields (added if missing) before it's sent.
   - QAGeo.put(form, g, prefix, keep): puts a location already taken into prefix* fields (keep: not over one there).
   - QAGeo.help(error): {title, steps} on how to get the location back on this phone, for the person to read.
   - Shift bar: «start / end shift» take the location first; while a shift is open, the page sends the location
     every data-ping seconds (only while it's open and visible: a browser can't do it in the background). */
(function () {
  function get({ timeout = 15000, maxAge = 60000, high = true } = {}) {
    return new Promise((resolve) => {
      if (!navigator.geolocation) { resolve({ error: 'unsupported' }); return; }
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      setTimeout(() => finish({ error: 'timeout' }), timeout + 1000);   // some phones never answer
      navigator.geolocation.getCurrentPosition(
        (p) => finish({ lat: p.coords.latitude, lng: p.coords.longitude, acc: p.coords.accuracy, at: p.timestamp || Date.now() }),
        (e) => finish({ error: e.code === 1 ? 'denied' : e.code === 3 ? 'timeout' : 'unavailable' }),
        { enableHighAccuracy: high, timeout, maximumAge: maxAge });
    });
  }

  function field(form, name) {
    let el = form.querySelector('input[name="' + name + '"]');
    if (!el) {
      el = document.createElement('input');
      el.type = 'hidden'; el.name = name;
      form.appendChild(el);
    }
    return el;
  }

  function put(form, g, prefix = 'geo_', keep = false) {
    const set = (k, v) => { field(form, prefix + k).value = v == null ? '' : String(v); };
    if (g.error) {
      // keep a location taken earlier on this page (e.g. when the form was opened) rather than none
      if (prefix === 'geo_') set('error', g.error);
      return g;
    }
    if (keep && field(form, prefix + 'lat').value) return g;
    set('lat', g.lat.toFixed(6)); set('lng', g.lng.toFixed(6));
    set('acc', Math.round(g.acc)); set('at', Math.round(g.at));
    if (prefix === 'geo_') set('error', '');
    return g;
  }

  async function fill(form, opts) {
    return put(form, await get(opts));
  }

  /* how to get the location back: a short title, and the steps for this phone only (iPhone / Android, browser or
     the app installed on the home screen). Latin names in <bdi> so they don't scramble the Arabic around them. */
  const ua = navigator.userAgent;
  const IOS = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  const ANDROID = /Android/.test(ua);
  const INSTALLED = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const CHROME_IOS = /CriOS/.test(ua);
  const b = (t) => '<bdi>' + t + '</bdi>';
  function steps(error) {
    if (error === 'denied') {
      if (IOS && INSTALLED) return [   // the app added to the home screen: it goes by Safari's settings
        'الإعدادات ← الخصوصية والأمان ← خدمات الموقع (تكون شغالة) ← انزل لـ«مواقع ' + b('Safari') + '» ← «أثناء استخدام التطبيق»، وفعّل «الموقع الدقيق».',
        'الإعدادات ← التطبيقات ← ' + b('Safari') + ' ← الموقع ← «اسأل» أو «سماح» (في الآيفونات الأقدم: الإعدادات ← ' + b('Safari') + ' ← الموقع).',
        'اقفل البرنامج خالص (اسحبه لفوق من قايمة البرامج المفتوحة) وافتحه تاني.',
        'لو لسه رافض: البرنامج فاكر إنك دوست «رفض» قبل كده. اتأكد الأول إن مفيش تقارير مستنية تترفع (الشريط اللي فوق)، وبعدين امسح أيقونته وضيفها تاني من ' + b('Safari') + ' (زرار المشاركة ← «إضافة إلى الشاشة الرئيسية»)، ولما يسألك عن الموقع دوس «سماح».'];
      if (IOS) return [
        CHROME_IOS ? 'الإعدادات ← ' + b('Chrome') + ' ← الموقع ← «أثناء استخدام التطبيق».'
          : 'الإعدادات ← الخصوصية والأمان ← خدمات الموقع (تكون شغالة) ← انزل لـ«مواقع ' + b('Safari') + '» ← «أثناء استخدام التطبيق»، وفعّل «الموقع الدقيق».',
        ...(!CHROME_IOS ? ['لو لسه: في ' + b('Safari') + ' دوس «' + b('aA') + '» جنب العنوان ← إعدادات موقع الويب ← الموقع ← سماح.'] : []),
        'ارجع هنا ودوس «جرّب تاني».'];
      // Android: the installed app shares Chrome's permission for the site, and Chrome itself needs the phone's
      const chromeApp = 'إعدادات الموبايل ← التطبيقات ← ' + b('Chrome') + ' ← الأذونات ← الموقع ← «السماح فقط أثناء استخدام التطبيق»، وفعّل «استخدام الموقع الدقيق».';
      if (ANDROID && INSTALLED) return [
        'اتأكد إن «الموقع» شغال من الشريط اللي فوق في الشاشة.',
        'اضغط مطوّل على أيقونة البرنامج ← معلومات التطبيق (ⓘ) ← الأذونات أو «إعدادات الموقع» ← الموقع ← سماح.',
        'لو مش لاقيها: افتح ' + b('Chrome') + ' ← ⋮ ← الإعدادات ← إعدادات المواقع ← الموقع ← دوّر على البرنامج وخليه «سماح» (البرنامج المتثبّت بياخد نفس الإذن).',
        chromeApp,
        'اقفل البرنامج خالص وافتحه تاني.'];
      if (ANDROID) return [
        'دوس على 🔒 أو ⓘ جنب العنوان فوق ← الأذونات ← الموقع ← سماح.',
        'اتأكد إن «الموقع» شغال من الشريط اللي فوق في الشاشة.',
        'لو لسه: ' + chromeApp,
        'ارجع هنا ودوس «جرّب تاني».'];
      return ['افتح إذن الموقع للموقع ده من إعدادات المتصفح، ودوس «جرّب تاني».'];
    }
    if (error === 'unsupported') return ['افتح البرنامج من ' + b('Chrome') + ' أو ' + b('Safari') + '.'];
    return ['شغّل «الموقع» من الشريط اللي فوق في الشاشة.', 'قرّب من باب أو شباك ودوس «جرّب تاني».'];
  }
  const TITLE = { denied: 'الموبايل رافض يدّي مكانك للبرنامج', unavailable: 'الموبايل مش عارف يحدد مكانك',
                  timeout: 'الموقع اتأخر', unsupported: 'المتصفح ده مش بيدّي الموقع' };
  const help = (error) => ({ title: TITLE[error] || TITLE.unavailable, steps: steps(error) });

  window.QAGeo = { get, fill, put, help };

  /* ---------- shift bar ---------- */
  const bar = document.getElementById('shiftBar');
  if (!bar) return;
  const where = document.getElementById('shiftWhere');
  const say = (text, warn) => { if (where) { where.textContent = text; where.classList.toggle('warn', !!warn); } };
  const NO_GEO = { denied: '⚠️ إذن الموقع مقفول — افتحه من إعدادات المتصفح', unavailable: '⚠️ الـGPS مقفول أو مش لاقي إشارة',
                   timeout: '⚠️ الموقع اتأخر، هنجرب تاني', unsupported: '⚠️ المتصفح ده مش بيدي الموقع' };

  bar.querySelectorAll('form[data-geo-form]').forEach((form) => form.addEventListener('submit', async (e) => {
    if (form.dataset.ready) return;
    e.preventDefault();
    if (form.dataset.confirm && !confirm(form.dataset.confirm)) return;
    if (!navigator.onLine) { alert('مفيش نت دلوقتي. الشيفت بيبدأ ويخلص لما النت يرجع.'); return; }
    const btn = form.querySelector('button');
    btn.disabled = true; btn.textContent = '📍 بناخد مكانك…';
    await fill(form, { timeout: 20000, maxAge: 30000 });
    form.dataset.ready = '1';
    form.submit();
  }));

  if (document.body.dataset.shift !== '1') return;
  const every = Math.max(60, parseInt(document.body.dataset.ping, 10) || 180) * 1000;
  let last = 0, busy = false;

  function cookie(name) {
    const m = document.cookie.match('(?:^|; )' + name + '=([^;]*)');
    return m ? decodeURIComponent(m[1]) : '';
  }

  async function beat() {
    if (busy || document.visibilityState !== 'visible' || !navigator.onLine) return;
    if (Date.now() - last < every - 5000) return;
    busy = true;
    try {
      const g = await get({ timeout: 15000, maxAge: 60000 });
      if (g.error) { say(NO_GEO[g.error] || NO_GEO.unavailable, true); return; }
      last = Date.now();
      const b = new FormData();
      b.append('geo_lat', g.lat.toFixed(6)); b.append('geo_lng', g.lng.toFixed(6));
      b.append('geo_acc', Math.round(g.acc)); b.append('geo_at', Math.round(g.at));
      const res = await fetch('/shift/ping/', { method: 'POST', body: b, credentials: 'same-origin',
                                                headers: { 'X-CSRFToken': cookie('csrftoken') } });
      if (res.status === 409) { location.reload(); return; }   // the shift was closed (another tab, or too long)
      const d = res.ok ? await res.json().catch(() => null) : null;
      if (d) say(d.inside ? '📍 في «' + d.branch + '»' : d.branch ? '📍 على بعد ' + d.dist + ' من «' + d.branch + '»' : '📍 الموقع اتبعت');
    } catch (e) {
      /* no connection: try at the next beat */
    } finally {
      busy = false;
    }
  }
  beat();
  setInterval(beat, 30000);
  document.addEventListener('visibilitychange', beat);
})();
