"""The drivers on the complaints dashboard (complaints/drivers.py), and the types that ask for the root cause."""
from django.urls import reverse
from django.utils import timezone

from ..complaints import _stage_q, driver_rows, of_driver
from ..models import Branch, Complaint, ComplaintType
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _Complaints(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البحر")

    def add(self, **values):
        return Complaint.objects.create(**{
            "date": timezone.localdate(), "branch": self.branch, "phone": "01000000055", "channel": "Hotline",
            "type": "جودة", "cause": "جودة", "responsible": "الطيار", "details": "اتأخر", "action": "اعتذار",
            "reply": "تقبل", **values})


class DriverTests(_Complaints):

    def test_one_name_in_two_spellings_is_one_driver(self):
        self.add(driver="أسامة  محمد", comp_cost=50)
        self.add(driver="اسامه محمد")
        self.add(driver="كريم")
        self.add()
        rows = driver_rows(Complaint.objects.all(), 10)
        self.assertEqual([(r["n"], r["cost"], r["width"]) for r in rows], [(2, 50, 100), (1, 0, 50)])
        self.assertEqual(of_driver(Complaint.objects.all(), "أسامه محمد").count(), 2)

    def test_on_the_dashboard_with_a_link_to_the_same_complaints(self):
        self.add(driver="كريم", details="الأوردر الأول")
        self.add(driver="كريم", verified="no", details="مش مؤكدة")   # not counted against the driver
        self.add(driver="سامي", details="أوردر تاني")
        page = self.client.get(reverse("complaint_dashboard"))
        self.assertEqual({r["name"]: r["n"] for r in page.context["drivers"]}, {"كريم": 1, "سامي": 1})
        found = self.client.get(reverse("complaints"), {"driver": "كريم", "counted": "1"})
        self.assertEqual(found.context["total"], 1)
        self.assertContains(found, "الطيار / المندوب: كريم")


class RootRequiredTests(_Complaints):

    def form(self, **extra):
        return {"phone": "01000000055", "customer": "عميل", "branch": self.branch.pk, "channel": "Hotline",
                "type": "جودة", "cause": "جودة", "responsible": "الفرع - تجهيز", "details": "طعم متغير",
                "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0", **extra}

    def new(self):
        self.client.post(reverse("complaint_new"), self.form())
        return Complaint.objects.latest("id")

    def test_the_type_decides_and_the_complaint_waits_for_it(self):
        self.assertFalse(self.new().root_required)
        ComplaintType.objects.filter(name="جودة").update(needs_root=True, opens_capa=False)
        c = self.new()
        self.assertTrue(c.root_required)
        Complaint.objects.filter(pk=c.pk).update(feedback="راضي")
        c.refresh_from_db()
        self.assertEqual(c.stage[0], "root")
        self.assertContains(self.client.get(reverse("complaint_detail", args=[c.pk])), "السبب الجذري مطلوب")
        in_stage = lambda s: Complaint.objects.filter(_stage_q(s), pk=c.pk).exists()
        self.assertEqual((in_stage("root"), in_stage("done"), in_stage("open")), (True, False, True))
        c.root_note = "التلاجة واقفة"
        c.save()
        self.assertEqual(c.stage[0], "done")
        self.assertEqual((in_stage("root"), in_stage("done")), (False, True))

    def test_a_complaint_nobody_could_verify_does_not_wait(self):
        c = self.add(root_required=True, verified="no", feedback="راضي")
        self.assertEqual(c.stage[0], "done")
        self.assertTrue(Complaint.objects.filter(_stage_q("done"), pk=c.pk).exists())

    def test_switched_from_the_complaint_settings(self):
        t = ComplaintType.objects.get(name="جودة")
        self.client.post(reverse("complaint_settings"), {
            "what": "type", "action": "save", "pk": t.pk, "name": t.name, "order": t.order, "active": "1", "needs_root": "1",
            "max_causes": t.max_causes, "max_responsibles": t.max_responsibles,
            "cause": [], "resp": [r.pk for r in t.responsibles.all()]})
        t.refresh_from_db()
        self.assertTrue(t.needs_root)
