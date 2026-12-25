"""Making the numbers a page draws ready for an answer: the parts that are only for drawing go (bar widths, colours,
links), and a branch, a department or a person is written as in the other answers."""
from django.contrib.auth.models import AbstractUser

from ..api import _branch, _user
from ..models import Branch, Department

# keys that only the page needs
DRAWING = {"url", "width", "h", "shade", "peak", "chart", "t_label", "t_tone", "t_sign", "key"}


def clean(value, drop=DRAWING):
    """`value` (dicts and lists, as a page gets them) without the keys in `drop`."""
    if isinstance(value, dict):
        return {k: clean(v, drop) for k, v in value.items() if k not in drop}
    if isinstance(value, (list, tuple)):
        return [clean(v, drop) for v in value]
    if isinstance(value, Branch):
        return _branch(value)
    if isinstance(value, Department):
        return value.name
    if isinstance(value, AbstractUser):
        return _user(value)
    return value


def field_rows(obj, names):
    """Settings fields as [{key, name, value}], with the names of the settings page."""
    return [{"key": n, "name": str(obj._meta.get_field(n).verbose_name), "value": getattr(obj, n)} for n in names]
