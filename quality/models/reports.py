"""The kinds of report (quality, maintenance, visits and those added in the settings), the rating choices and the
helpers that read them."""
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

RATING_CHOICES = [(v, str(v)) for v in range(10)]


# Each item is rated on a scale (RatingScale): a few options, each a number 0–9 with a label. A line's score is
# max_score × rating / out_of, where out_of is the scale's top number. An option marked «problem» needs a note
# (and, on a quality visit, a photo and a corrective action). Defaults: quality and maintenance 2 مطابق / 1 جزئي /
# 0 غير مطابق; branch visit 3 ممتاز / 2 مقبول / 1 ضعيف. The rating scale of each report and item is set from
# «الفروع والبنود».

# Each branch has a location type; each item is linked to the types it applies to (with its score there).
LOCATION_TYPES = [
    ("sales", "فرع بيع"),
    ("production", "إنتاج"),
    ("warehouse", "مخزن"),
    ("bakery", "فرن"),
]


# Kinds of report, each with its own items. Three come with the app (the quality evaluation, one per branch per day,
# plus one night visit;
# the weekly maintenance report, one per branch per week, the week starting on Saturday; and the branch visit by
# branch / operations managers, one per person per branch per day, seen only by its author, the managers above them
# in the chart and those who see everything); more are added from «الفروع والبنود» (ReportType).
BUILTIN_REPORTS = {
    "quality": {"name": "تقييم جودة", "icon": "✅", "period": "day", "audience": "branch",
                "order": 1, "follow": False},
    "maintenance": {"name": "تقرير صيانة", "icon": "🛠", "period": "week", "audience": "branch",
                    "order": 2, "follow": False},
    "visit": {"name": "زيارة فرع", "icon": "🏬", "period": "person", "audience": "chain",
              "order": 3, "follow": False},
}


# the scales the app starts with (also the fallback when a report has no default scale)
BUILTIN_SCALES = {
    "compliance": ("مطابق / جزئي / غير مطابق", [
        {"value": 2, "label": "مطابق", "problem": False},
        {"value": 1, "label": "جزئي", "problem": True},
        {"value": 0, "label": "غير مطابق", "problem": True}]),
    "visit": ("ممتاز / مقبول / ضعيف", [
        {"value": 3, "label": "ممتاز", "problem": False},
        {"value": 2, "label": "مقبول", "problem": False},
        {"value": 1, "label": "ضعيف", "problem": True}]),
    # a checklist report: each item is done or not
    "check": ("تم / لم يتم", [
        {"value": 1, "label": "تم", "problem": False},
        {"value": 0, "label": "لم يتم", "problem": True}]),
}


BUILTIN_DEFAULTS = {"quality": "compliance", "maintenance": "compliance", "visit": "visit"}


def tone(rating, top=2):
    """0 / 1 / 2 = bad / partial / full, whatever the scale (for colours): full marks, at least half, less."""
    if rating is None:
        return ""
    top = top or 2
    return 2 if rating >= top else 1 if rating * 2 >= top else 0


def report_of(value):
    """A report seen by branch (dashboard, PDF) from a request value; anything else is the quality evaluation.
    Pages that also show reports seen by person (branch visits) use any_report (see permissions.scope_reports)."""
    t = report_types().get(value)
    return value if t and not t.by_chain else "quality"


def any_report(value):
    return value if value in report_types() else "quality"


def week_start(day):
    """The Saturday on or before `day`."""
    import datetime
    return day - datetime.timedelta(days=(day.weekday() - 5) % 7)


PERIODS = [("day", "مرة لكل فرع في اليوم"), ("week", "مرة لكل فرع في الأسبوع (من السبت للجمعة)"),
           ("person", "مرة لكل شخص في الفرع في اليوم")]


AUDIENCES = [("branch", "كل اللي بيشوف الفرع"), ("chain", "صاحبه ومديرينه في الهيكل بس (واللي بيشوف كل حاجة)")]


# Monday = 0, as datetime.weekday(); shown from Saturday (the week starts on Saturday)
WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


WEEK_ORDER = [5, 6, 0, 1, 2, 3, 4]


MODES = [("scored", "بالدرجات (طرق التقييم)"), ("checklist", "تشيك ليست (تم / لم يتم)")]


class ReportType(models.Model):
    """A kind of report: its own items, how they're rated (scored, or a checklist: done / not done), how often it's
    done, who fills it in and who sees it. The three that come with the app keep their keys and rules."""

    key = models.CharField(max_length=20, unique=True)
    name = models.CharField("الاسم", max_length=60, unique=True)
    icon = models.CharField("الأيقونة", max_length=8, default="📋", blank=True)
    mode = models.CharField("طريقة التقييم", max_length=10, choices=MODES, default="scored")
    period = models.CharField("بيتعمل", max_length=10, choices=PERIODS, default="day")
    audience = models.CharField("مين يشوفه", max_length=10, choices=AUDIENCES, default="branch")
    # who fills it in, sees it, approves it...: the report's row in the jobs' permissions («report.<key>.*»)
    active = models.BooleanField("شغال", default=True)        # stopped: no new reports, old ones stay
    builtin = models.BooleanField(default=False, editable=False)
    order = models.PositiveIntegerField(default=0)
    # when it's due (reports done by branch only): a daily report by `due_time` on each of `due_days` (weekdays,
    # Monday = 0; empty = every day); a weekly one by `due_time` on `due_days[0]` of its week. No time = no alert.
    due_time = models.TimeField("آخر معاد", null=True, blank=True)
    due_days = models.JSONField(default=list, blank=True)
    # the dashboard's card «اتعمل ولا لأ»: each branch's days (or weeks) with and without this report (report_days.py)
    follow = models.BooleanField("كارد «اتعمل ولا لأ» في اللوحة", default=True)
    # the department whose report it is (الجودة، التشغيل...): its dashboard counts it; empty = no department
    department = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="report_types", verbose_name="الإدارة")

    class Meta:
        verbose_name = "نوع تقرير"
        verbose_name_plural = "أنواع التقارير"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def weekly(self):
        return self.period == "week"

    @property
    def per_person(self):
        return self.period == "person"

    @property
    def by_chain(self):
        return self.audience == "chain"

    @property
    def checklist(self):
        return self.mode == "checklist"

    @property
    def label(self):
        return f"{self.icon} {self.name}".strip()

    TABS = {"quality": ("تقييم جودة", "الجودة"), "maintenance": ("تقرير صيانة", "الصيانة"),
            "visit": ("زيارة فرع", "زيارات الفروع")}

    @property
    def has_due(self):
        return self.due_time is not None and not self.per_person and not self.by_chain

    def due_at(self, day):
        """When the report covering `day` is due (an aware datetime), or None when none is expected for that day.
        A daily report: that day at `due_time`, if it's one of its days. A weekly one: its week's due day."""
        import datetime
        if not self.has_due:
            return None
        if self.weekly:
            wd = self.due_days[0] if self.due_days else 3   # Thursday
            start = week_start(day)
            day = start + datetime.timedelta(days=(wd - start.weekday()) % 7)
        elif self.due_days and day.weekday() not in self.due_days:
            return None
        return timezone.make_aware(datetime.datetime.combine(day, self.due_time))

    def due_label(self):
        """«كل يوم الساعة 12:00», «يوم الخميس الساعة 09:00» …"""
        if not self.has_due:
            return ""
        at = self.due_time.strftime("%H:%M")
        if self.weekly:
            return f"يوم {WEEKDAYS[self.due_days[0] if self.due_days else 3]} الساعة {at}"
        if self.due_days and len(self.due_days) < 7:
            return f"الساعة {at} ({'، '.join(WEEKDAYS[d] for d in sorted(self.due_days, key=lambda d: (d - 5) % 7))})"
        return f"كل يوم الساعة {at}"

    @property
    def tab_name(self):
        """The tab's text: the short names of the reports that come with the app (while not renamed)."""
        name, tab = self.TABS.get(self.key, ("", ""))
        return tab if self.name == name else self.name


_types = {"rows": None}


def forget_report_types(**kwargs):
    _types["rows"] = None


def report_types():
    """Every report type as {key: ReportType}, in tab order (stopped ones too). Read once per request."""
    if _types["rows"] is None:
        rows = {t.key: t for t in ReportType.objects.select_related("department")}
        if not rows:   # before the migration that adds them (or a flushed test db); once stored, a deleted one stays gone
            for key, spec in BUILTIN_REPORTS.items():
                rows.setdefault(key, ReportType(key=key, builtin=True, **spec))
        _types["rows"] = dict(sorted(rows.items(), key=lambda kv: (kv[1].order, kv[1].pk or 0)))
    return _types["rows"]


def rtype(key):
    return report_types().get(key) or ReportType(key=key or "", name=key or "", builtin=False)


def report_label(key):
    return rtype(key).name


class _Labels(dict):
    """REPORT_LABELS kept for old callers: the live names."""

    def _live(self):
        return {k: t.name for k, t in report_types().items()}

    def __getitem__(self, k):
        return self._live()[k]

    def get(self, k, default=None):
        return self._live().get(k, default)

    def __contains__(self, k):
        return k in self._live()

    def __iter__(self):
        return iter(self._live())

    def __len__(self):
        return len(self._live())


REPORT_LABELS = _Labels()


post_save.connect(forget_report_types, sender=ReportType)


post_delete.connect(forget_report_types, sender=ReportType)
