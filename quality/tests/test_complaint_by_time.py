"""«تحليل الوقت والتاريخ» on the complaints dashboard: each branch by part of the day, weekday and date, the links to
the list, and its settings («إعدادات الشكاوى › تحليل الوقت»)."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse

from ..complaints import bands, hour_name
from ..models import Branch, Complaint, ComplaintTimeSettings, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

FRIDAY = datetime.date(2026, 5, 8)
MAY = "?p=custom&from=2026-05-01&to=2026-05-31"


class ComplaintByTimeTests(LoggedIn):

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")

    def complaint(self, branch, date=FRIDAY, order="13:30", received="16:10", **extra):
        def time(text):
            return datetime.time.fromisoformat(text) if text else None
        return Complaint.objects.create(**{
            "date": date, "branch": branch, "phone": "01000000055", "channel": "Hotline", "type": "نقص عدد",
            "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص", "action": "إرسال النواقص",
            "reply": "تقبل الاعتذار", "order_time": time(order), "complaint_time": time(received), **extra})

    def by_time(self, query=MAY):
        return self.client.get(reverse("complaint_dashboard") + query).context["by_time"]

    def listed(self, url):
        return {c.pk for c in self.client.get(reverse("complaints") + "?" + url).context["rows"]}

    @staticmethod
    def filled(row):
        return {c["label"]: c["n"] for c in row["cells"] if c["n"]}

    def test_hours_and_bands(self):
        self.assertEqual([hour_name(h) for h in (0, 9, 12, 23, 24)], ["12 ص", "9 ص", "12 م", "11 م", "12 ص"])
        parts = bands(22, 6)
        self.assertEqual([(p["start"], p["end"]) for p in parts], [(22, 4), (4, 10), (10, 16), (16, 22)])

    def test_each_branch_by_part_weekday_and_date(self):
        self.complaint(self.bahr)
        self.complaint(self.bahr, order="14:59")
        self.complaint(self.bahr, date=FRIDAY + datetime.timedelta(days=1), order="01:00")
        self.complaint(self.shorouk, order=None)                  # no time: in the dates, not in the hours
        self.complaint(self.shorouk, verified="no")               # not verified: not counted
        t = self.by_time()
        self.assertEqual((t["total"], t["no_time"], t["unit"]), (4, 1, "day"))
        self.assertEqual([r["name"] for r in t["by_part"]], ["البحر", "الشروق"])
        self.assertEqual(self.filled(t["by_part"][0]), {"12 م - 3 م": 2, "12 ص - 3 ص": 1})
        self.assertEqual(t["by_part"][0]["sub"], "أكتر يوم: الجمعة")
        self.assertEqual(self.filled(t["by_part"][1]), {})
        self.assertEqual(self.filled(t["by_date"][0]), {"8/5": 2, "9/5": 1})
        self.assertEqual((t["peak_part"], t["peak_day"]), ("12 م - 3 م", "الجمعة"))
        friday = next(r for r in t["by_weekday"] if r["name"] == "الجمعة")
        self.assertEqual((friday["total"], friday["sub"]), (3, "متوسط 0.6"))   # 5 Fridays in May 2026
        self.assertEqual({h["label"]: h["n"] for h in t["hours"] if h["n"]}, {"1 م": 1, "2 م": 1, "1 ص": 1})

    def test_every_number_opens_its_complaints(self):
        ComplaintTimeSettings.objects.create(day_start=22, band_hours=6)   # the first part passes midnight
        for i, order in enumerate(("22:00", "23:30", "03:59", "04:00", "13:00", None)):
            self.complaint(self.bahr, date=FRIDAY + datetime.timedelta(days=i), order=order)
        self.complaint(self.shorouk, order="23:00")
        self.complaint(self.bahr, order="23:00", verified="no")
        t = self.by_time()
        for table in ("by_part", "by_weekday", "by_date"):
            for row in t[table]:
                if row["total"]:
                    self.assertEqual(len(self.listed(row["url"])), row["total"], (table, row["name"]))
                for c in row["cells"]:
                    self.assertEqual(len(self.listed(c["url"])), c["n"], (table, row["name"], c["label"]))
        for h in t["hours"]:
            self.assertEqual(len(self.listed(h["url"])), h["n"], h["label"])
        # the list says what it is filtered by, and keeps it when it is filtered again
        r = self.client.get(reverse("complaints") + "?" + t["by_part"][0]["cells"][0]["url"])
        self.assertContains(r, "وقت تنفيذ الطلب من 10 م لـ 4 ص")
        self.assertContains(r, '<input type="hidden" name="h1" value="22">')

    def test_by_the_time_received(self):
        self.complaint(self.bahr)
        self.assertEqual(self.filled(self.by_time(MAY + "&by=complaint")["by_part"][0]), {"3 م - 6 م": 1})
        self.assertEqual(self.by_time(MAY + "&by=wrong")["by"], "order")

    def test_long_period_by_week_and_month(self):
        self.complaint(self.bahr)
        t = self.by_time("?p=custom&from=2026-05-05&to=2026-06-30")
        self.assertEqual(t["unit"], "week")
        self.assertEqual(self.filled(t["by_date"][0]), {"2/5": 1})
        self.assertIn("from=2026-05-05", t["by_date"][0]["cells"][0]["url"])   # not before the period
        self.assertEqual(self.by_time("?p=custom&from=2026-01-01&to=2026-06-30")["unit"], "month")

    def test_settings_change_the_analysis(self):
        self.complaint(self.bahr)
        url = reverse("complaint_settings") + "?tab=time"
        self.assertContains(self.client.get(url), "طول كل فترة في اليوم")
        data = {"tab": "time", "what": "time", "action": "save", "basis": "complaint", "day_start": "0",
                "band_hours": "4", "daily_up_to": "7"}
        self.client.post(url, data)
        t = self.by_time()
        self.assertEqual((t["by"], t["unit"], len(t["parts"])), ("complaint", "week", 6))
        self.assertEqual(self.filled(t["by_part"][0]), {"4 م - 8 م": 1})
        # a part that doesn't divide the day, or an unknown time: refused, nothing changes
        for wrong in ({"band_hours": "5"}, {"basis": "x"}, {"day_start": "24"}, {"daily_up_to": ""}):
            self.client.post(url, {**data, **wrong})
        s = ComplaintTimeSettings.get()
        self.assertEqual((s.basis, s.day_start, s.band_hours, s.daily_up_to), ("complaint", 0, 4, 7))

    def test_only_their_branches(self):
        self.complaint(self.bahr)
        self.complaint(self.shorouk)
        manager = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=manager, role="branch_manager").branches.set([self.shorouk])
        self.client.force_login(manager)
        self.assertEqual([r["name"] for r in self.by_time()["by_part"]], ["الشروق"])
        self.client.post(reverse("complaint_settings"), {"tab": "time", "what": "time", "action": "save"})
        self.assertFalse(ComplaintTimeSettings.objects.filter(band_hours=1).exists())
