"""Cutting off what an account left open: Claude connections, API keys, phone notifications, the devices that sign in
with a finger or a face, and open sessions.
Every new password (from any page, Django admin or `manage.py changepassword`) goes through here, by a signal."""
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver


def cut_access(user, keep_push=(), keep_passkeys=()):
    """Disconnect Claude, stop the API keys and forget the phones. Returns how many API keys were stopped."""
    from ..models import ApiToken, OAuthCode, OAuthToken, Passkey, PushSubscription
    OAuthToken.objects.filter(user=user, revoked=False).update(revoked=True)
    OAuthCode.objects.filter(user=user, used=False).update(used=True)
    PushSubscription.objects.filter(user=user).exclude(pk__in=list(keep_push)).delete()
    Passkey.objects.filter(user=user).exclude(pk__in=list(keep_passkeys)).delete()
    return ApiToken.objects.filter(user=user, active=True).update(active=False)


def close_account(user):
    """A stopped account: signed out everywhere, and nothing it set up works again by itself when it's turned on."""
    from django.contrib.sessions.models import Session
    for s in Session.objects.iterator():
        if s.get_decoded().get("_auth_user_id") == str(user.pk):
            s.delete()
    cut_access(user)


@receiver(post_save, sender=get_user_model(), dispatch_uid="quality_new_password")
def _new_password(instance, created, raw=False, **kwargs):
    """A new password cuts off what someone holding the old one could have set up. `_password` is only filled by
    set_password(): Django empties it when it just stores the same password in a newer hash."""
    if raw or created or instance._password is None:
        return
    instance.keys_stopped = cut_access(instance, keep_push=getattr(instance, "keep_push", ()),
                                       keep_passkeys=getattr(instance, "keep_passkeys", ()))
