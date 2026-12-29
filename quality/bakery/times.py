"""When an order is delivered and when it closes, and writing a time the way people say it."""
import datetime

from django.utils import timezone

ONE_DAY = datetime.timedelta(days=1)

# from this hour on, the time is called …
PARTS_OF_DAY = [(18, "مساء"), (15, "عصرا"), (12, "ظهرا"), (6, "صباحا"), (1, "فجرا"), (0, "ليلا")]


def _moment(day, time):
    return timezone.make_aware(datetime.datetime.combine(day, time))


def slot_times(bakery_round, day, day_start):
    """(delivered at, closed at) of this order on the working day `day`. An order before the working day's start
    («12 ليلا») is the night at its end."""
    date = day + ONE_DAY if bakery_round.time < day_start else day
    # the deadline is the last time the clock shows it before the delivery
    closes_on = date if bakery_round.deadline <= bakery_round.time else date - ONE_DAY
    return _moment(date, bakery_round.time), _moment(closes_on, bakery_round.deadline)


def time_words(value):
    """06:00 → «6 صباحا», 00:00 → «12 ليلا», 15:30 → «3:30 عصرا». Takes a time or a moment."""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value).time()
    part = next(name for hour, name in PARTS_OF_DAY if value.hour >= hour)
    minutes = f":{value.minute:02d}" if value.minute else ""
    return f"\u2068{value.hour % 12 or 12}{minutes}\u2069 {part}"


def order_label(name, moment):
    """What an order is called: its name if it has one, and its time."""
    return f"{name} {time_words(moment)}".strip()


def day_words(day, today):
    """«النهارده», «بكرة», «امبارح», or the date."""
    near = {0: "النهارده", 1: "بكرة", -1: "امبارح"}.get((day - today).days)
    return near or f"\u2068{day:%d/%m}\u2069"


def deadline_words(moment, today):
    """A deadline that isn't today says its day too: «4 عصرا بكرة»."""
    day = timezone.localtime(moment).date()
    return time_words(moment) if day == today else f"{time_words(moment)} {day_words(day, today)}"


def left_words(seconds):
    """How long until the deadline: «3 س 20 د»."""
    minutes = max(0, int(seconds)) // 60
    if minutes < 1:
        return "أقل من دقيقة"
    parts = [(minutes // 60, "س"), (minutes % 60, "د")]
    return " ".join(f"\u2068{number}\u2069 {unit}" for number, unit in parts if number)
