"""One problem of the «بلاغ جديد» form: reading it, and what is wrong or missing in it."""
from ..images import InvalidImage, shrink
from ..models import Claim
from .charge import find_item
from .common import MOST_TEXT

TEXTS = ("equipment", "problem", "interim", "item", "urgency", "suggested", "staff_type", "job", "count", "shift")
MOST_PEOPLE = 999   # only against a slip of the finger


def read_photos(files, s):
    """The uploaded photos, shrunk: ([(image, its size before)], [errors])."""
    if len(files) > s.max_photos:
        return [], [f"أقصى عدد صور {s.max_photos}."]
    photos, errors = [], []
    for f in files:
        try:
            photos.append(shrink(f))
        except InvalidImage as e:
            errors.append(f"«{f.name}»: {e}")
    return photos, errors


def _same_open(branch, kind, equipment, item):
    """The branch's claims of this kind that aren't over yet about the same equipment or the same item."""
    name = " ".join(equipment.split()).casefold()
    still_open = Claim.objects.filter(branch=branch, kind=kind).exclude(state__in=("closed", "rejected")).select_related("item").prefetch_related("more_items")
    return [c for c in still_open
            if " ".join(c.equipment.split()).casefold() == name or (item and item in c.items)]


def _picked(rows, pk):
    return next((row for row in rows if str(row.pk) == pk), None)


class Problem:
    """The fields of one problem are named «p<n>-<field>» (`n`: its number on the page)."""

    def __init__(self, n, post, files=None):
        self.n = n if n == "__n__" or n.isdigit() else ""
        self.prefix = f"p{self.n}-" if self.n else ""
        self.kind = post.get(f"{self.prefix}kind", "maintenance")
        self.d = {name: str(post.get(f"{self.prefix}{name}", "")).strip() for name in TEXTS}
        self.files = files.getlist(f"{self.prefix}photos") if files else []
        self.same_ok = bool(post.get(f"{self.prefix}same_ok"))
        if not self.n:   # shown again (something is missing), it gets a number like the others
            self.n, self.prefix = "0", "p0-"
        self.errors, self.same, self.photos = [], [], []
        self.item = self.urgency = self.suggested = self.staff_type = None

    @property
    def is_staff(self):
        return self.kind == "staff"

    @property
    def photos_name(self):
        return f"{self.prefix}photos"

    @property
    def title(self):
        """What the claim is about: the equipment, or «نقص عدد: شيف» for a staff problem."""
        if self.is_staff:
            return f"{self.staff_type}: {self.d['job']}" if self.staff_type else self.d["job"]
        return self.d["equipment"]

    def check(self, branch, s, lists):
        """Finds what was picked from `lists` (form_page.py), fills in `errors` and `same`, and shrinks the photos."""
        d, errors = self.d, self.errors
        self.urgency = _picked(lists["urgencies"], d["urgency"])
        if self.is_staff:
            self.staff_type = _picked(lists["staff_problems"], d["staff_type"])
            if lists["staff_problems"] and self.staff_type is None:
                errors.append("اختار نوع المشكلة.")
            if not d["job"]:
                errors.append("اكتب الوظيفة.")
            if d["count"] and not (d["count"].isdecimal() and 1 <= int(d["count"]) <= MOST_PEOPLE):
                errors.append(f"العدد المطلوب لازم يكون من 1 لـ {MOST_PEOPLE}.")
        else:
            self.item = find_item(lists["groups"], d["item"])
            if self.kind == "operations":
                self.suggested = _picked(lists["departments"], d["suggested"])
            if not d["equipment"]:
                errors.append("اكتب المعدة أو المكان اللي فيه العطل." if self.kind == "maintenance" else "اكتب الموضوع أو الصنف.")
        if not d["problem"]:
            errors.append("اكتب المشكلة.")
        if len(d["problem"]) > MOST_TEXT or len(d["interim"]) > MOST_TEXT:
            errors.append(f"الكلام طويل. أقصى حاجة {MOST_TEXT} حرف.")
        if lists["urgencies"] and self.urgency is None:
            errors.append("اختار درجة الاستعجال.")
        if s.need_photo and not self.files and not self.is_staff:
            errors.append("صوّر المشكلة: الصورة مطلوبة.")
        if not errors and not self.same_ok:
            self.same = _same_open(branch, self.kind, self.title[:120], self.item)
        if not errors and not self.same:
            self.photos, wrong = read_photos(self.files, s)
            errors += wrong

    def fields(self):
        """The claim's fields, for flow.open_claim."""
        out = {"kind": self.kind, "equipment": self.title[:120], "problem": self.d["problem"],
               "interim": self.d["interim"], "item": self.item, "urgency": self.urgency, "suggested": self.suggested}
        if self.is_staff:
            out |= {"staff_count": int(self.d["count"]) if self.d["count"] else None, "staff_shift": self.d["shift"][:40]}
        return out
