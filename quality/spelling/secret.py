"""The services' keys are encrypted in the database with a key made from the app's DJANGO_SECRET_KEY, so a backup file
alone doesn't give them away. After that key changes, they have to be typed again."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _box():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"spelling:" + settings.SECRET_KEY.encode()).digest()))


def lock(key):
    return _box().encrypt(key.encode()).decode() if key else ""


def unlock(kept):
    """The key itself, or "" when there is none (or it was encrypted with another secret)."""
    try:
        return _box().decrypt(kept.encode()).decode() if kept else ""
    except InvalidToken:
        return ""
