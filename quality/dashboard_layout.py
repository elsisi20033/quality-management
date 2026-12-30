"""The order of the parts of «لوحة المتابعة» (the numbers at the top, the trend, the branch ranking …).

The order is a setting: «الإعدادات العامة › ترتيب لوحة المتابعة» (GeneralSettings.dash_order). This file knows the
parts, puts the saved order in shape (a part added later still shows, at the end) and tells the dashboard which
parts to show, in which order, and which of them take the whole width."""
from .general import current
from .order_list import put_in_shape

# (key, name on the settings page, half width?). The template of each part is dashboard/_<key>.html.
# The list is also the starting order (GeneralSettings.dash_order's default).
BLOCKS = [
    ("kpi", "الأرقام (المتوسط والزيارات والمشاكل)", False),
    ("days", "التقرير اتعمل ولا لأ (كل يوم أو كل أسبوع)", False),
    ("capa", "متابعة الإجراءات التصحيحية", False),
    ("trend", "اتجاه النسبة", True),
    ("branches", "ترتيب الفروع", True),
    ("weak", "أكتر البنود اللي بتضيّع درجات", True),
    ("sections", "الأقسام (الأضعف أولاً)", True),
    ("matrix", "الفروع × الأقسام", False),
    ("company", "مشاكل على مستوى الشركة", False),
    ("problems", "مشاكل متكررة", False),
    ("owned", "بنود الإدارات (زي الدليفري) في الفروع", False),
    ("moved", "بنود محوّلة للإدارات (من البلاغات)", False),
]
HALF = {key for key, _, half in BLOCKS if half}

# parts that only show when they have something (the others always show, with an «empty» line when needed)
SHOWN_WHEN = {"days": "days", "capa": "capa", "matrix": "matrix", "company": "company", "owned": "owned", "moved": "moved"}


def default_order():
    """The starting order: the list above."""
    return [key for key, _, _ in BLOCKS]


def clean_order(saved):
    """The saved order without unknown or repeated keys, then any part missing from it (added after the save)."""
    return put_in_shape(saved, default_order())


def blocks(data):
    """[{key, template, wide}] for the dashboard, in the order of the settings.

    Two half-width parts that come one after the other sit side by side; a half part with no partner next to it
    takes the whole width, so there is never an empty half on a wide screen."""
    keys = [k for k in clean_order(current().dash_order) if k not in SHOWN_WHEN or data.get(SHOWN_WHEN[k])]
    out, waiting = [], None   # `waiting`: a half part still looking for its partner
    for key in keys:
        part = {"key": key, "template": f"quality/dashboard/_{key}.html", "wide": True}
        if key in HALF:
            if waiting:
                waiting["wide"] = part["wide"] = False
                waiting = None
            else:
                waiting = part
        else:
            waiting = None
        out.append(part)
    return out
