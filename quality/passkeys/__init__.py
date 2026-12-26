"""«الدخول بالبصمة أو الوش»: signing in with the phone's own finger or face check instead of the password (the standard
is called WebAuthn, and the key a device makes for it a «passkey»). One file per part:

- address.py: where the app is opened from: a key works only on the address it was made on, over https
- challenge.py: the random text the device signs, once and within a few minutes
- checks.py: is what the browser sent back really this device's answer to our question
- refused.py: saying no, in words the page can show
- mine.py: the page «الدخول بالبصمة أو الوش»: a person's devices, adding this one and removing one
- signin.py: the button on the sign-in page

How it goes: the device makes two keys that match. The secret one stays on it, and is used only after it has seen the
finger or the face; the public one comes here (models/passkeys.py) and can only check what the secret one signed. The
finger or the face itself never leaves the device, and the password keeps working beside it.

The switch and the numbers are in «الإعدادات › الحماية» (SecuritySettings). The browser's side is passkeys.js."""
from .address import offered
from .mine import add_device, add_options, my_devices, remove_device
from .signin import sign_in, sign_in_options
