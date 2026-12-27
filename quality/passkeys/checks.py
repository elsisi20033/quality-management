"""The checks of what a browser sends back, as the WebAuthn standard asks (www.w3.org/TR/webauthn-3, chapter 7). The
browser speaks first (`client_data`: which question it answers, on which address), then the device (`device_data`: for
which address, was it sure who holds it), and at a sign-in the device's signature covers both."""
import hashlib
import json

from django.utils.crypto import constant_time_compare

from ..push import unb64u
from .refused import Refused

OLD = "الوقت عدّى. جرّب تاني."
DOUBT = "معرفناش نتأكد من البصمة. جرّب تاني، أو ادخل بكلمة السر."

# the kinds of key we ask for: ES256 (phones) and RS256 (Windows)
KINDS = [-7, -257]
# the device's part is bytes: the hash of the address (32), its flags (1), its count (4), then the key it just made
SEEN, SURE, NEW_KEY = 0x01, 0x04, 0x40   # flags: someone was there; the finger, face or PIN was right; a key follows


def read(request, *names):
    """What the browser sent (written as base64url text), as bytes."""
    try:
        return {name: unb64u(request.POST.get(name, "")) for name in names}
    except ValueError:
        raise Refused(DOUBT, "اللي اتبعت مش مفهوم")


def check_browser(client_data, kind, challenge, origins):
    """The browser answers our question (`challenge`), for the same thing (`kind`), on one of the app's addresses."""
    try:
        said = json.loads(client_data)
        kind_said, challenge_said, origin = said["type"], str(said["challenge"]), str(said["origin"])
    except (ValueError, TypeError, KeyError):
        raise Refused(DOUBT, "اللي اتبعت مش مفهوم")
    if not challenge or not constant_time_compare(challenge_said, challenge):
        raise Refused(OLD, "الطلب قديم")
    if kind_said != kind or origin not in origins or said.get("crossOrigin"):
        raise Refused(DOUBT, f"من عنوان تاني: {origin}")


def read_device(data, host):
    """The device's part: (its flags, its count, the rest). It must be for this address, and sure who holds it."""
    if len(data) < 37 or data[:32] != hashlib.sha256(host.encode()).digest():
        raise Refused(DOUBT, "مفتاح عنوان تاني")
    flags = data[32]
    if not (flags & SEEN and flags & SURE):
        raise Refused(DOUBT, "الجهاز ماتأكدش من البصمة")
    return flags, int.from_bytes(data[33:37], "big"), data[37:]


def read_key(public_key):
    """The public key, when it is of one of the two kinds we ask for."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    try:
        key = load_der_public_key(public_key)
    except (ValueError, UnsupportedAlgorithm):
        raise Refused(DOUBT, "المفتاح مش مفهوم")
    good = (isinstance(key, ec.EllipticCurvePublicKey) and key.curve.name == "secp256r1"
            or isinstance(key, rsa.RSAPublicKey) and key.key_size >= 2048)
    if not good:
        raise Refused(DOUBT, "نوع المفتاح مش مدعوم")
    return key


def check_signature(public_key, sent):
    """Only the secret key that matches `public_key` could have signed this."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    key = read_key(public_key)
    what = sent["device_data"] + hashlib.sha256(sent["client_data"]).digest()
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(sent["signature"], what, ec.ECDSA(hashes.SHA256()))
        else:
            key.verify(sent["signature"], what, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        raise Refused(DOUBT, "التوقيع غلط")


def check_new_key(sent, challenge, host, origins):
    """A device has just made a key: is it all right to keep? Returns the device's count."""
    check_browser(sent["client_data"], "webauthn.create", challenge, origins)
    flags, count, rest = read_device(sent["device_data"], host)
    # what follows: the device's model (16 bytes), how long the key's number is (2), then the number itself
    size = int.from_bytes(rest[16:18], "big")
    if not flags & NEW_KEY or not size or rest[18:18 + size] != sent["id"]:
        raise Refused(DOUBT, "رقم المفتاح مختلف")
    read_key(sent["public_key"])
    return count


def check_sign_in(sent, public_key, challenge, host, origins):
    """A device signs in: is it the one that `public_key` was kept for? Returns the device's count."""
    check_browser(sent["client_data"], "webauthn.get", challenge, origins)
    _, count, _ = read_device(sent["device_data"], host)
    check_signature(public_key, sent)
    return count
