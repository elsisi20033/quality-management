"""«رقم الأوردر مطلوب»: the order channels a complaint can't be saved without its order number for."""
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, Complaint, ComplaintOption
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class OrderNumberTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البحر")
        self.hotline = ComplaintOption.objects.get(kind="channel", name="Hotline")
        self.require(True)

    def require(self, on):
        """Ticks (or unticks) «رقم الأوردر مطلوب» on Hotline from the settings page, as a manager does."""
        data = {"tab": "channels", "what": "option", "kind": "channel", "action": "save", "pk": self.hotline.pk,
                "name": "Hotline", "active": "1", "flag": "1", "order": self.hotline.order}
        if on:
            data["needs_order_no"] = "1"
        self.client.post(reverse("complaint_settings"), data)
        self.hotline.refresh_from_db()
        self.assertEqual(self.hotline.needs_order_no, on)

    def data(self, **extra):
        return {"phone": "01000000055", "customer": "علا", "branch": self.branch.pk, "channel": "Hotline",
                "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس",
                "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0",
                "date": timezone.localdate().isoformat(), **extra}

    def save(self, **extra):
        return self.client.post(reverse("complaint_new"), self.data(**extra))

    def test_a_new_complaint_needs_the_number(self):
        for missing in ("", "   ", "-", "مش عارف"):
            with self.subTest(missing):
                self.assertContains(self.save(order_no=missing), "اكتب رقم الأوردر")
        self.assertFalse(Complaint.objects.exists())
        self.save(order_no="12345")
        self.assertEqual(Complaint.objects.get().order_no, "12345")

    def test_saved_from_the_phone_says_which_field(self):
        r = self.client.post(reverse("complaint_new"), self.data(), headers={"X-Entry-Sync": "1"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual([f["field"] for f in r.json()["fields"]], ["order_no"])

    def test_other_channels_and_the_setting_off(self):
        self.save(channel="Take away")
        self.assertEqual(Complaint.objects.count(), 1)
        self.require(False)
        self.save()
        self.assertEqual(Complaint.objects.count(), 2)

    def test_an_old_complaint_without_a_number_can_be_edited(self):
        self.require(False)
        self.save()
        old = Complaint.objects.get()
        self.require(True)
        url = reverse("complaint_edit", args=[old.pk])
        self.assertRedirects(self.client.post(url, self.data(details="اتعدلت")), reverse("complaint_detail", args=[old.pk]))
        # once it has a number, the number can't be taken out
        self.client.post(url, self.data(order_no="77"))
        self.assertContains(self.client.post(url, self.data(order_no="")), "اكتب رقم الأوردر")
        old.refresh_from_db()
        self.assertEqual(old.order_no, "77")

    def test_only_channels_have_the_box(self):
        action = ComplaintOption.objects.filter(kind="action").first()
        self.client.post(reverse("complaint_settings"), {
            "tab": "actions", "what": "option", "kind": "action", "action": "save", "pk": action.pk,
            "name": action.name, "active": "1", "needs_order_no": "1"})
        action.refresh_from_db()
        self.assertFalse(action.needs_order_no)

    def test_the_migration_ticks_the_delivery_channels(self):
        ComplaintOption.objects.filter(kind="channel").update(needs_order_no=False)
        import_module("quality.migrations.0115_order_no_required").tick(apps, None)
        ticked = ComplaintOption.objects.filter(needs_order_no=True).values_list("name", flat=True)
        self.assertEqual(set(ticked), {"Hotline", "Talabat", "Fast"})
