"""The hours of the day in the complaints: their names («3 م»), the bands the day is cut into, and the filters of the
complaints list by hour, by day of the week and without the complaints that couldn't be verified (the links of
«تحليل الوقت والتاريخ», by_time.py)."""
from django.db.models import Q

from ..models import COMPLAINT_TIME_CHOICES, WEEKDAYS

DAY = 24
# which field each choice of «by which time» reads
TIME_FIELDS = {"order": "order_time", "complaint": "complaint_time"}


def hour_name(hour):
    """0 -> «12 ص», 15 -> «3 م»."""
    hour %= DAY
    return f"{hour % 12 or 12} {'ص' if hour < 12 else 'م'}"


def bands(first_hour, length):
    """The day cut into bands of `length` hours, starting at `first_hour`: [{start, end, label}]. A band may pass
    midnight (22 -> 1); `end` is the hour it stops at."""
    out = []
    for i in range(0, DAY, length):
        start, end = (first_hour + i) % DAY, (first_hour + i + length) % DAY
        out.append({"start": start, "end": end, "label": f"{hour_name(start)} - {hour_name(end)}"})
    return out


def band_index(hour, first_hour, length):
    """The place in `bands` of the band that has this hour."""
    return (hour - first_hour) % DAY // length


def _hour(value):
    return int(value) if value.isdigit() and int(value) < DAY else None


def list_filter(params):
    """The time filters asked for in the address of the complaints list:
    (Q, what they say in Arabic, the parameters to keep when the list is filtered again)."""
    q, words, keep = Q(), [], {}
    start, end = _hour(params.get("h1", "")), _hour(params.get("h2", ""))
    by = params.get("by", "")
    if start is not None and end is not None and by in TIME_FIELDS:
        after, before = Q(**{f"{TIME_FIELDS[by]}__hour__gte": start}), Q(**{f"{TIME_FIELDS[by]}__hour__lt": end})
        q &= after & before if start < end else after | before   # 22 -> 1 passes midnight
        words.append(f"{dict(COMPLAINT_TIME_CHOICES)[by]} من {hour_name(start)} لـ {hour_name(end)}")
        keep.update(by=by, h1=start, h2=end)
    day = params.get("wd", "")
    if day in ("0", "1", "2", "3", "4", "5", "6"):
        # ours: Monday = 0. The database's: Sunday = 1 … Saturday = 7
        q &= Q(date__week_day=(int(day) + 1) % 7 + 1)
        words.append(f"يوم {WEEKDAYS[int(day)]}")
        keep["wd"] = day
    if params.get("counted") == "1":
        q &= ~Q(verified="no")
        words.append("من غير الشكاوى غير المؤكدة")
        keep["counted"] = "1"
    return q, words, keep
