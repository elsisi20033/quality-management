/* «الدخول بالبصمة أو الوش»: the button on the sign-in page (passkeys/_login.html) and «ضيف بصمة الجهاز ده» on the
   person's own page (passkeys/mine.html). The device itself looks at the finger or the face; this file asks the server
   what the device should sign, hands it over, and takes the answer back.

   The keys made on this device are remembered here (localStorage), so at the next sign-in it asks for the finger at
   once, with no list to choose from. */
(function () {
  const KEYS = 'qa-passkeys';         // the numbers of the keys made on this device
  const CANT = 'qa-passkeys-cant';    // this device has no finger, face or screen lock set up
  const NO_NET = 'مفيش نت. جرّب تاني لما يرجع.', FAILED = 'حصلت مشكلة. حدّث الصفحة وجرّب تاني.';
  const FIRST = 'لو لسه ماضفتش بصمة الجهاز ده: ادخل بكلمة السر، ومن «حسابي» ضيفها.';

  function load(name) {
    try { return JSON.parse(localStorage.getItem(name)) || []; } catch (e) { return []; }
  }
  function store(name, value) {
    try { localStorage.setItem(name, JSON.stringify(value)); } catch (e) { /* private browsing: the device shows its list */ }
  }
  const known = () => load(KEYS);
  const remember = (id) => store(KEYS, [...known().filter((x) => x !== id), id].slice(-10));
  function forget(id) {
    store(KEYS, known().filter((x) => x !== id));
    // the phone's own list of passwords drops it too, where the browser can say so
    if (PublicKeyCredential.signalUnknownCredential) {
      PublicKeyCredential.signalUnknownCredential({ rpId: location.hostname, credentialId: id }).catch(() => {});
    }
  }

  // the server writes bytes as text (base64url); the browser's calls want and give bytes
  const toBytes = (text) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
  const toText = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer)))
    .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

  // resolves to the server's answer. What went wrong is thrown as an Error to show, with the answer in `data`
  async function post(url, values) {
    const body = new FormData();
    body.append('csrfmiddlewaretoken', document.querySelector('[name=csrfmiddlewaretoken]').value);
    Object.entries(values).forEach(([name, value]) => body.append(name, value));
    const r = await fetch(url, { method: 'POST', body, headers: { 'X-Requested-With': 'fetch' } })
      .catch(() => { throw new Error(NO_NET); });
    const data = await r.json().catch(() => null);
    if (r.ok && data) return data;
    throw Object.assign(new Error(data && data.errors ? data.errors.join(' ') : FAILED), { data: data || {} });
  }

  const hasCalls = () => !!(window.PublicKeyCredential && navigator.credentials);
  const hasLock = () => PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => false);

  // after a tap on `button`: its ring turns while `work` runs, and what went wrong is written in `error`
  async function run(button, error, work) {
    if (button.classList.contains('busy')) return;
    button.classList.add('busy');
    error.hidden = true;
    try {
      await work();   // done: the page is changing, and the ring stays until it has
    } catch (e) {
      error.textContent = e.message;
      error.hidden = false;
      button.classList.remove('busy');
    }
  }

  // ── the sign-in page ──
  const login = document.querySelector('[data-passkey-login]');
  if (login && hasCalls()) {
    const form = login.closest('form'), hint = document.querySelector('[data-passkey-hint]');
    const show = (on) => {
      login.hidden = !on;
      hint.hidden = !on || known().length > 0;   // «أول مرة بس…» until this device has a key
      form.querySelector('[data-enter]').classList.toggle('ghost', on);
    };
    show(known().length > 0 || load(CANT) !== true);   // at once, so nothing jumps under the finger
    if (!known().length) hasLock().then((can) => { store(CANT, !can); show(can); });

    let tries = 0;
    async function signIn() {
      const options = await post(login.dataset.ask, {});
      const mine = tries++ ? [] : known();   // the second time, the device shows every key it has for this address
      const got = await navigator.credentials.get({ publicKey: {
        ...options, challenge: toBytes(options.challenge),
        allowCredentials: mine.map((id) => ({ type: 'public-key', id: toBytes(id), transports: ['internal'] })),
      } }).catch(() => { throw new Error(known().length ? 'البصمة ماكملتش. جرّب تاني، أو ادخل بكلمة السر.' : FIRST); });
      try {
        const answer = await post(login.dataset.send, {
          id: got.id, client_data: toText(got.response.clientDataJSON),
          device_data: toText(got.response.authenticatorData), signature: toText(got.response.signature),
          next: form.elements.next.value,
        });
        if (got.authenticatorAttachment !== 'cross-platform') remember(got.id);
        location.replace(answer.url);
      } catch (e) {
        if (e.data && e.data.forget) forget(got.id);
        throw e;
      }
    }
    const button = login.querySelector('button'), error = login.querySelector('[data-error]');
    button.addEventListener('click', () => run(button, error, signIn));
  }

  // ── the person's own page ──
  const add = document.querySelector('[data-passkey-add]');
  if (add) {
    const password = add.querySelector('[data-password]');
    const say = (name) => { add.querySelector(`[data-say=${name}]`).hidden = false; };

    // which of the devices listed is this one
    const here = [...document.querySelectorAll('[data-key]')].find((row) => known().includes(row.dataset.key));
    if (here) here.querySelector('[data-here]').hidden = false;
    document.querySelectorAll('[data-remove]').forEach((form) => form.addEventListener('submit', (e) => {
      if (!confirm(form.dataset.remove)) e.preventDefault();
      else if (hasCalls()) forget(form.closest('[data-key]').dataset.key);
    }));

    if (here) say('here');
    else if (!hasCalls() || !('getPublicKey' in AuthenticatorAttestationResponse.prototype)) say('old');
    else hasLock().then((can) => { store(CANT, !can); if (can) add.querySelector('[data-can]').hidden = false; else say('lock'); });

    async function addThis() {
      const field = password.querySelector('input');
      const options = await post(add.dataset.ask, { password: field.value }).catch((e) => {
        if (e.data && e.data.url) location.assign(e.data.url);   // too many wrong passwords: signed out
        if (e.data && e.data.password) { password.hidden = false; field.value = ''; field.focus(); }
        throw e;
      });
      const made = await navigator.credentials.create({ publicKey: {
        ...options, challenge: toBytes(options.challenge), user: { ...options.user, id: toBytes(options.user.id) },
        excludeCredentials: options.excludeCredentials.map((x) => ({ ...x, id: toBytes(x.id) })),
      } }).catch((e) => {
        throw new Error(e.name === 'InvalidStateError' ? 'الجهاز ده متضاف قبل كده.' : 'البصمة ماكملتش. جرّب تاني.');
      });
      const answer = await post(add.dataset.send, {
        id: made.id, client_data: toText(made.response.clientDataJSON),
        device_data: toText(made.response.getAuthenticatorData()), public_key: toText(made.response.getPublicKey()),
      }).catch((e) => { forget(made.id); throw e; });
      remember(made.id);
      location.assign(answer.url);
    }
    add.addEventListener('submit', (e) => {
      e.preventDefault();
      run(add.querySelector('[data-add]'), add.querySelector('[data-error]'), addThis);
    });
  }
})();
