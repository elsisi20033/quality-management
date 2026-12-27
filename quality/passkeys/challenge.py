"""The random text a device signs (its «challenge»), so an answer is good for one question only, asked a moment ago.
It waits for the answer in a signed cookie in the person's own browser: a visitor who isn't signed in yet leaves nothing
in the database."""
import secrets
import time

from django.core import signing
from django.http import JsonResponse

from ..push import b64u

COOKIE = "qa-passkey"
SECONDS = 300   # time enough to read the phone's window and put a finger


def _salt(purpose):
    return f"quality.passkeys.{purpose}"


def ask(request, purpose, options):
    """The answer to a page that is about to call the device: `options` with a new challenge. `purpose`: what it is for;
    a challenge given for one thing is no good for another."""
    challenge = b64u(secrets.token_bytes(32))
    response = JsonResponse({**options, "challenge": challenge, "timeout": SECONDS * 1000})
    response.set_cookie(COOKIE, signing.dumps([challenge, time.time()], salt=_salt(purpose)), max_age=SECONDS,
                        httponly=True, secure=request.is_secure(), samesite="Strict")
    return response


def asked(request, purpose):
    """(the challenge this browser was given for `purpose`, when), or ("", 0) when there is none or its time is over."""
    try:
        return signing.loads(request.COOKIES.get(COOKIE, ""), salt=_salt(purpose), max_age=SECONDS)
    except signing.BadSignature:
        return "", 0


def done(response):
    """The question was answered: the browser drops it."""
    response.delete_cookie(COOKIE, samesite="Strict")
    return response
