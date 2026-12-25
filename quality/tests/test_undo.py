"""«تراجع» after a delete (quality/undo.py): the person who deleted brings it back within the seconds of the setting,
nobody else can, and with the switch off the page asks before deleting as it used to."""
from unittest import mock

from django.test import override_settings
from django.urls import reverse

from .. import general, undo
from ..models import (Complaint, ComplaintPhoto, DeletedRecord, Evaluation, GeneralSettings, LinePhoto, Product)
from .helpers import TMP_MEDIA, ApprovalSetup, _jpeg, make_user, setUpModule, tearDownModule  # noqa: F401


def switch(**values):
    """Change these fields of «الإعدادات العامة»."""
    s = GeneralSettings.get()
    for name, value in values.items():
        setattr(s, name, value)
    s.save()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class UndoTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)
        self.boss = make_user("boss", "admin")
        self.save_visit(ra=0)
        self.report = self.visit()
        self.client.force_login(self.boss)

    def delete_report(self):
        return self.client.post(reverse("evaluation_delete", args=[self.report.pk]), follow=True)

    def undo(self, client=None):
        return (client or self.client).post(reverse("undo"), {"next": reverse("list")}, follow=True)

    def test_a_deleted_report_comes_back(self):
        page = self.delete_report()
        self.assertContains(page, "تراجع</button>")
        self.assertContains(page, 'data-seconds="7"')
        self.assertFalse(Evaluation.objects.exists())
        self.assertNotContains(self.client.get(reverse("list")), "تراجع</button>")   # shown once
        self.assertRedirects(self.undo(), reverse("list"))
        self.assertTrue(Evaluation.objects.filter(pk=self.report.pk).exists())

    def test_not_after_the_time_is_over(self):
        self.delete_report()
        with mock.patch.object(undo.time, "time", return_value=undo.time.time() + 7 + undo.LATE + 5):
            self.undo()
        self.assertFalse(Evaluation.objects.exists())

    def test_only_who_deleted_it(self):
        self.delete_report()
        self.client.force_login(self.qm)
        self.undo()
        self.assertFalse(Evaluation.objects.exists())

    def test_the_day_was_taken_meanwhile(self):
        self.delete_report()
        Evaluation.objects.create(branch=self.branch, date=self.report.date, night=self.report.night)
        self.assertContains(self.undo(), "مينفعش يرجع")

    def test_a_setting_comes_back_with_its_record_gone(self):
        product = Product.objects.create(name="منتج التجربة")
        self.client.post(reverse("supplier_data"), {"tab": "products", "action": "delete", "pk": product.pk})
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())
        self.client.get(reverse("list"))
        self.undo()
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())
        self.assertFalse(DeletedRecord.objects.filter(user=self.boss).exists())   # no longer in «المحذوفات»

    def test_a_reports_photo_comes_back_and_is_logged(self):
        line = self.report.lines.get(item=self.a)
        photo = LinePhoto.objects.create(line=line, image=_jpeg("two.jpg"))
        self.client.force_login(self.insp)
        self.client.post(reverse("line_photo_delete", args=[photo.pk]))
        self.assertEqual(line.photos.count(), 1)
        self.undo()
        self.assertEqual(line.photos.count(), 2)
        self.assertTrue(any(d["kind"] == "photos_added" for h in self.report.changes.all() for d in h.details))

    def test_a_complaints_photo_comes_back_and_is_documented_again(self):
        c = Complaint.objects.create(branch=self.branch, date=self.date, details="ناقص", created_by=self.boss)
        photo = ComplaintPhoto.objects.create(complaint=c, image=_jpeg(), size_bytes=1)
        c.refresh_documented()
        self.client.post(reverse("complaint_photo_delete", args=[photo.pk]))
        self.undo()
        c.refresh_from_db()
        self.assertEqual((c.photos.count(), c.documented), (1, True))

    def test_the_settings_change_it(self):
        switch(undo_seconds=20)
        self.assertContains(self.delete_report(), 'data-seconds="20"')
        self.undo()
        url = reverse("detail", args=[self.report.pk])
        self.assertNotContains(self.client.get(url), "هيختفي من التقييمات")   # deletes at the first tap
        switch(easy_undo=False)
        self.assertContains(self.client.get(url), "هيختفي من التقييمات")   # asks
        self.assertNotContains(self.delete_report(), "تراجع</button>")
