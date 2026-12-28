"""The filters of the complaints list beyond its branch, type, department, stage, dates and search: what the problem
was, the compensation, what is repeated, who is responsible (also by person) and the follow-up.

Every filter is a parameter in the page's address. The choices offered are what the complaints of the period really
have (names as saved, so a choice stopped in the settings later is still found), read once in `Period`.
`narrow` applies them, `fields` draws them, `chips` says which are on, each with a link that takes it off."""
from collections import Counter

from django.contrib.auth.models import User
from django.db.models import Q

from ..models import CHARGE_CHOICES, ComplaintDeptAction, ComplaintTimeSettings
from ..permissions import can
from .common import _DIGITS, _money
from .drivers import name_key, one_spelling
from .telling import full_name

# a list of names: (parameter, its label, the complaint's field, the field of «more than one» if it has any)
PROBLEM = [("cause", "السبب الأولي", "cause", "extra_causes"), ("root", "السبب الجذري", "root_cause", ""),
           ("channel", "طريقة الطلب", "channel", "")]
RESPONSIBLE = ("resp", "المسؤول", "responsible", "extra_responsibles")
PAID = [("comp_type", "نوع التعويض", "comp_type", ""),
        ("charge_branch", "الفرع اللي اتحمّل التعويض", "charge_branch", "")]
# «did», not «action»: a box named «action» hides the form's own address from live-filter.js
FOLLOWED = [("did", "الإجراء المتخذ", "action", ""), ("reply", "رد العميل", "reply", ""),
            ("feedback", "نتيجة الفيد باك", "feedback", ""), ("final", "الحالة النهائية", "final_status", "")]
NAMES = [*PROBLEM, RESPONSIBLE, *PAID, *FOLLOWED]

# a fixed list: parameter -> (its label, [(value, what it says, the complaints it keeps)])
FIXED = {
    "comp": ("التعويض", [("1", "اتعوّض", Q(compensated=True)), ("0", "من غير تعويض", Q(compensated=False))]),
    "charge": ("التعويض يتحمّل على", [(key, label, Q(charge_to=key, compensated=True)) for key, label in CHARGE_CHOICES]),
    "verified": ("الشكوى اتأكدت؟", [("yes", "اتأكدت", Q(verified="yes")), ("no", "مش مؤكدة", Q(verified="no")),
                                    ("none", "لسه ما اتحددش", Q(verified=""))]),
    "warning": ("تنبيه", [("1", "عليها تنبيه", Q(warning=True)), ("0", "من غير تنبيه", Q(warning=False))]),
    "documented": ("صور أو فيديو", [("1", "موثقة", Q(documented=True)), ("0", "من غير توثيق", Q(documented=False))]),
    "safety": ("سلامة غذاء", [("1", "سلامة غذاء", Q(safety=True)), ("0", "حاجة تانية", Q(safety=False))]),
}

# a person, by what they did on the complaint: (key, the title of their group, the field, a user's id?).
# "dept" is read from the departments' actions, not from the complaint.
PEOPLE = [("safety", "مشرف الجودة اللي استلمها", "safety_by", True), ("branch", "كتب إجراء الفرع", "capa_by", True),
          ("dept", "كتب إجراء الإدارة", "", True), ("paid", "موظف دليفري اتحمّل التعويض", "charge_driver", False),
          ("agent", "موظف كول سنتر اتحمّل التعويض", "charge_agent", False),
          ("asked", "طلب تحميل التعويض", "charge_asked_by", False),
          ("made", "سجّل الشكوى", "created_by", True), ("call", "كلّم العميل (فيد باك)", "feedback_by", True)]
CALL_CENTRE = {"made", "call"}   # names shown only to whoever has «complaint_who.view»

# what makes complaints «repeated»: (value, what it says, the fields that must be the same)
REPEAT = [("customer", "نفس العميل", ("phone",)), ("problem", "نفس المشكلة في نفس الفرع", ("branch", "type", "cause")),
          ("driver", "نفس الطيار", ("driver",))]

PARAMS = [*(n[0] for n in NAMES), *FIXED, "driver", "asked", "person", "cost_from", "cost_to", "repeat", "times"]
_READ = {"pk", "driver", *(n[2] for n in NAMES), *(n[3] for n in NAMES if n[3]), *(p[2] for p in PEOPLE if p[2]),
         *(field for r in REPEAT for field in r[2])}


class Period:
    """The complaints this person sees between the two dates, read once for all the filters."""

    def __init__(self, qs, user):
        self.rows = list(qs.order_by().values(*_READ))
        self.dept_rows = list(ComplaintDeptAction.objects.filter(complaint__in=qs.order_by().values("pk"))
                              .values("complaint", "department__name", "written_by"))
        sees_who = can(user, "complaint_who.view")
        self.people = [p for p in PEOPLE if sees_who or p[0] not in CALL_CENTRE]

    def names(self, field, extra=""):
        """Every name the complaints have in `field` (and in its `extra` list)."""
        found = {r[field] for r in self.rows}
        if extra:
            found.update(name for r in self.rows for name in r[extra] or [])
        return sorted(found - {""})

    def person_groups(self):
        """The people, each under what they did: [(title, [(value, name)])]."""
        ids = {key: {r[field] for r in self.rows} for key, _, field, is_user in self.people if field and is_user}
        ids["dept"] = {r["written_by"] for r in self.dept_rows}
        users = {u.pk: full_name(u) for u in User.objects.filter(pk__in=set().union(*ids.values()) - {None})}
        groups = []
        for key, title, field, is_user in self.people:
            if is_user:
                found = [(f"{key}:{pk}", users[pk]) for pk in ids[key] if pk in users]
            else:
                found = [(f"{key}:{name}", name) for name in one_spelling(r[field] for r in self.rows)]
            if found:
                groups.append((title, sorted(found, key=lambda x: x[1])))
        return groups


def read(params):
    """What was chosen: {parameter: value}. A money box with something that isn't money, or a number of times under 2,
    counts as empty."""
    f = {name: params.get(name, "").strip() for name in PARAMS}
    for name in ("cost_from", "cost_to"):
        amount = _money(f[name]) if f[name] else None
        f[name] = "" if amount is None else format(amount, "f")
    times = f["times"].translate(_DIGITS)
    f["times"] = int(times) if times.isdecimal() and int(times) >= 2 else ComplaintTimeSettings.get().repeat_times
    return f


# ── applying them ──────────────────────────────────────────────────────────────────────────────────────────────

def narrow(qs, f, period):
    """`qs` with only the complaints that match everything chosen in `f`."""
    for param, _, field, extra in NAMES:
        if f[param]:
            also = [r["pk"] for r in period.rows if extra and f[param] in (r[extra] or [])]
            qs = qs.filter(Q(**{field: f[param]}) | Q(pk__in=also))
    for param, (_, choices) in FIXED.items():
        if f[param]:
            qs = qs.filter(next((q for value, _, q in choices if value == f[param]), Q(pk__in=[])))
    if f["driver"]:
        qs = qs.filter(pk__in=_same_name(period, "driver", f["driver"]))
    if f["asked"]:
        qs = qs.filter(pk__in=[r["complaint"] for r in period.dept_rows if r["department__name"] == f["asked"]])
    if f["person"]:
        qs = qs.filter(pk__in=_of_person(period, f["person"]))
    if f["cost_from"]:
        qs = qs.filter(comp_cost__gte=f["cost_from"])
    if f["cost_to"]:   # «up to 50» means a compensation of at most 50, not the complaints without one
        qs = qs.filter(comp_cost__lte=f["cost_to"], comp_cost__gt=0)
    if f["repeat"]:
        qs = qs.filter(pk__in=_repeated(period, f["repeat"], f["times"]))
    return qs


def _same_name(period, field, name):
    """The complaints with this name typed in `field`, however it was spelled."""
    return [r["pk"] for r in period.rows if r[field] and name_key(r[field]) == name_key(name)]


def _of_person(period, value):
    """The complaints of a choice of the people's list, e.g. «safety:12» or «paid:كريم»."""
    key, _, who = value.partition(":")
    person = next((p for p in period.people if p[0] == key), None)
    if person is None:
        return []
    if key == "dept":
        return [r["complaint"] for r in period.dept_rows if str(r["written_by"]) == who]
    _, _, field, is_user = person
    if is_user:
        return [r["pk"] for r in period.rows if str(r[field]) == who]
    return _same_name(period, field, who)


def _repeated(period, kind, times):
    """The complaints whose customer, problem or driver comes `times` times or more in the period."""
    same = next((fields for value, _, fields in REPEAT if value == kind), None)
    if same is None:
        return []
    keys = {}
    for r in period.rows:
        key = tuple(name_key(r[field]) if field == "driver" else r[field] for field in same)
        if all(key):   # no phone / no driver written: nothing to compare
            keys[r["pk"]] = key
    count = Counter(keys.values())
    return [pk for pk, key in keys.items() if count[key] >= times]


# ── drawing them ───────────────────────────────────────────────────────────────────────────────────────────────

def _select(name, label, chosen, options=(), groups=()):
    """A list to choose from: `options` [(value, text)], or the same under titles in `groups`. The value chosen is
    always among them, also when the period has none of it."""
    known = {value for value, _ in options} | {value for _, found in groups for value, _ in found}
    if chosen and chosen not in known:
        options = [*options, (chosen, chosen.partition(":")[2] if name == "person" else chosen)]
    return {"name": name, "label": label, "chosen": chosen, "options": options, "groups": groups}


def fields(f, period):
    """The filters as the page shows them: (the ones always in sight, [(title, the ones under «فلاتر أكتر»)]).
    A list with nothing to choose is left out."""
    def names(row):
        param, label, field, extra = row
        return _select(param, label, f[param], [(n, n) for n in period.names(field, extra)])

    def fixed(param):
        label, choices = FIXED[param]
        return _select(param, label, f[param], [(value, text) for value, text, _ in choices])

    drivers = one_spelling(r["driver"] for r in period.rows)
    driver = next((n for n in drivers if name_key(n) == name_key(f["driver"])), f["driver"])
    asked = sorted({r["department__name"] for r in period.dept_rows})
    main = [names(RESPONSIBLE), fixed("comp"),
            _select("repeat", "المتكرر", f["repeat"], [(value, text) for value, text, _ in REPEAT])]
    more = [
        ("المشكلة", [names(row) for row in PROBLEM] + [fixed("safety"), fixed("documented")]),
        ("التعويض", [{"name": "cost_from", "label": "التكلفة من (جنيه)", "money": True, "chosen": f["cost_from"]},
                     {"name": "cost_to", "label": "التكلفة لحد (جنيه)", "money": True, "chosen": f["cost_to"]},
                     names(PAID[0]), fixed("charge"), names(PAID[1])]),
        ("مين المسؤول", [_select("driver", "الطيار / المندوب", driver, [(n, n) for n in drivers]),
                         _select("person", "شخص معيّن", f["person"], groups=period.person_groups()),
                         _select("asked", "إدارة عليها المسؤولية", f["asked"], [(n, n) for n in asked])]),
        ("المتابعة والتكرار", [names(row) for row in FOLLOWED] + [fixed("verified"), fixed("warning"),
                               {"name": "times", "label": "متكرر كام مرة على الأقل", "times": True, "chosen": f["times"]}]),
    ]
    shown = lambda x: x.get("money") or x.get("times") or x["options"] or x["groups"]
    return [x for x in main if shown(x)], [(title, [x for x in found if shown(x)]) for title, found in more]


def without(params, *names):
    """The address of the same list without these parameters (and without the boxes left empty)."""
    left = params.copy()
    for name in [*names, "export"]:
        left.pop(name, None)
    for name in [n for n in left if not left[n].strip()]:
        del left[name]
    return left.urlencode()


def chips(f, main, more, params):
    """The filters that are on: [{text, url (the list without it)}]."""
    out = []
    for x in [*main, *(x for _, found in more for x in found)]:
        if x.get("times") or not x["chosen"]:
            continue
        if x.get("money"):
            text = f"{x['label']}: {x['chosen']}"
        else:
            every = dict([*x["options"], *(o for _, found in x["groups"] for o in found)])
            label = next((title for title, found in x["groups"] if x["chosen"] in dict(found)), x["label"])
            text = f"{label}: {every[x['chosen']]}"
        if x["name"] == "repeat":
            text += f" ({f['times']} مرات أو أكتر)"
        out.append({"text": text, "url": without(params, x["name"], *(["times"] if x["name"] == "repeat" else []))})
    return out
