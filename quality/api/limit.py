"""How much one API key may ask: SecuritySettings.api_per_minute requests in a minute, counted on the key's own row, so
all the app's processes count together."""
from django.db.models import Case, F, Q, Value, When
from django.utils import timezone

from .. import security
from ..models import ApiToken


def count_use(token, now=None):
    """Counts one more request of this key; False (and nothing counted) when it asked too much this minute."""
    now = now or timezone.now()
    minute = now.replace(second=0, microsecond=0)
    full = Q(minute=minute, minute_uses__gte=security.current().api_per_minute)
    # one UPDATE that checks and counts: two requests at the same moment can't both take the last place
    return ApiToken.objects.filter(pk=token.pk).exclude(full).update(
        last_used_at=now, uses=F("uses") + 1, minute=minute,
        minute_uses=Case(When(minute=minute, then=F("minute_uses") + 1), default=Value(1))) == 1
