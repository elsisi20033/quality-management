"""«المحذوفات» for everything that isn't a report (quality/deleted/): every model is either kept when deleted or
says why not, and a deleted complaint, user, branch or supplier shows on the trash page and comes back."""
from pathlib import Path

from django.apps import apps
from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django.db.models.signals import pre_delete
from django.test import override_settings
from django.urls import reverse

from ..deleted import KEPT, NOT_KEPT
from ..models import AuditEntry, Branch, DeletedRecord, Evaluation, LinePhoto, Profile, Supplier, SupplierReport
from .helpers import TMP_MEDIA, LoggedIn, _jpeg, big_photo, make_item, setUpModule, tearDownModule  # noqa: F401


def app_models():
    """Every model of the app (and the users), without Django's own many-to-many link tables."""
    return {m._meta.label for m in apps.get_models()
            if m._meta.app_label in ("quality", "auth") and not m._meta.auto_created}


class EveryModelIsListedTests(LoggedIn):
    def test_every_model_is_kept_or_says_why_not(self):
        """A new model must be added to KEPT (its deletes show in «المحذوفات») or to NOT_KEPT with the reason, in
        quality/deleted/registry.py. Otherwise deleting it would leave nothing for a system admin to see."""
        missing = sorted(app_models() - set(KEPT) - set(NOT_KEPT))
        self.assertEqual(missing, [], "add these models to KEPT or NOT_KEPT in quality/deleted/registry.py")

    def test_lists_dont_overlap_or_name_old_models(self):
        self.assertEqual(set(KEPT) & set(NOT_KEPT), set())
        self.assertEqual(sorted((set(KEPT) | set(NOT_KEPT)) - app_models()), [])

    def test_every_kept_model_is_watched(self):
        for label in KEPT:
            self.assertTrue(pre_delete.has_listeners(apps.get_model(label)), label)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class DeletedThingsTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البحر")

    def make_complaint(self):
        from ..models import Complaint, ComplaintPhoto
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000055", "customer": "علا", "branch": self.branch.pk, "channel": "Hotline",
            "order_time": "23:39", "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع",
            "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس", "action": "إرسال النواقص",
            "reply": "تقبل الاعتذار", "compensated": "0"})
        c = Complaint.objects.get()
        photo = ComplaintPhoto.objects.create(complaint=c, image=_jpeg(), size_bytes=1)
        return c, photo

    def test_deleted_complaint_shows_and_comes_back_with_its_photo(self):
        from ..models import Complaint, ComplaintPhoto
        c, photo = self.make_complaint()
        name, path = photo.image.name, Path(photo.image.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("complaint_delete", args=[c.pk]))
        self.assertFalse(Complaint.objects.exists())
        self.assertFalse(path.exists())
        record = DeletedRecord.objects.get()   # the complaint and its photo: one thing to restore
        self.assertEqual((record.model, record.parts, record.branch_id), ("شكوى عميل", {"صورة شكوى": 1},
                                                                          self.branch.pk))
        page = self.client.get(reverse("trash"))
        self.assertContains(page, "شكوى عميل")
        self.assertContains(page, "صورة شكوى")
        r = self.client.post(reverse("deleted_restore", args=[record.pk]), follow=True)
        self.assertContains(r, "رجع شكوى عميل")
        self.assertEqual(Complaint.objects.get().pk, c.pk)
        self.assertEqual(ComplaintPhoto.objects.get().image.name, name)
        self.assertTrue(path.exists())
        self.assertFalse(DeletedRecord.objects.exists())
        self.assertFalse(default_storage.exists(record.files[0]["kept"]))
        self.assertTrue(AuditEntry.objects.filter(area="trash", action="restore", model="شكوى عميل").exists())

    def test_deleted_user_comes_back_with_profile_and_branches(self):
        u = User.objects.create_user("ali", password="x", first_name="علي")
        Profile.objects.create(user=u, role="inspector").branches.set([self.branch])
        self.client.post(reverse("user_delete", args=[u.pk]))
        self.assertFalse(User.objects.filter(username="ali").exists())
        record = DeletedRecord.objects.get()
        self.assertEqual((record.model, record.object_label), ("مستخدم", "علي"))
        self.client.post(reverse("deleted_restore", args=[record.pk]))
        u = User.objects.get(username="ali")
        self.assertTrue(u.check_password("x"))
        self.assertEqual((u.profile.role, list(u.profile.branches.all())), ("inspector", [self.branch]))

    def test_deleted_branch_comes_back_with_the_links_to_it(self):
        u = User.objects.create_user("ali", password="x")
        Profile.objects.create(user=u, role="inspector").branches.set([self.branch])
        self.client.post(reverse("setup"), {"kind": "branch_delete", "id": self.branch.pk})
        self.assertFalse(Branch.objects.exists())
        self.assertFalse(u.profile.branches.exists())
        self.client.post(reverse("deleted_restore", args=[DeletedRecord.objects.get().pk]))
        self.assertEqual(list(u.profile.branches.all()), [Branch.objects.get(name="البحر")])

    def test_deleted_supplier_comes_back_on_its_reports(self):
        """Reports keep the supplier's name when it is deleted (the link is emptied); restoring links it again."""
        supplier = Supplier.objects.create(name="مورد الفراخ")
        report = SupplierReport.objects.create(supplier=supplier, supplier_name=supplier.name,
                                               product_name="فراخ", date="2026-12-01", total_qty=1)
        self.client.post(reverse("supplier_data"), {"tab": "suppliers", "action": "delete", "pk": supplier.pk})
        report.refresh_from_db()
        self.assertIsNone(report.supplier_id)
        self.assertContains(self.client.get(reverse("trash")), "مورد الفراخ")
        self.client.post(reverse("deleted_restore", args=[DeletedRecord.objects.get().pk]))
        report.refresh_from_db()
        self.assertEqual(report.supplier_id, supplier.pk)

    def test_restore_refused_when_the_name_is_taken_meanwhile(self):
        u = User.objects.create_user("ali", password="x")
        self.client.post(reverse("user_delete", args=[u.pk]))
        User.objects.create_user("ali", password="y")
        record = DeletedRecord.objects.get()
        r = self.client.post(reverse("deleted_restore", args=[record.pk]), follow=True)
        self.assertContains(r, "مينفعش يرجع")
        self.assertTrue(DeletedRecord.objects.filter(pk=record.pk).exists())
        self.assertTrue(User.objects.get(username="ali").check_password("y"))

    def test_purge_deletes_the_copy_and_its_files(self):
        c, _ = self.make_complaint()
        self.client.post(reverse("complaint_delete", args=[c.pk]))
        record = DeletedRecord.objects.get()
        kept = record.files[0]["kept"]
        self.assertTrue(default_storage.exists(kept))
        self.client.post(reverse("deleted_purge", args=[record.pk]))
        self.assertFalse(DeletedRecord.objects.exists())
        self.assertFalse(default_storage.exists(kept))

    def test_report_deleted_from_its_trash_keeps_nothing(self):
        item = make_item("بند", 2)
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-20", f"item_{item.pk}": "0",
                                            f"note_{item.pk}": "ملاحظة",
                                            f"photo_{item.pk}": [big_photo(size=(400, 300))]})
        e = Evaluation.objects.get()
        self.assertTrue(LinePhoto.objects.exists())
        self.client.post(reverse("evaluation_delete", args=[e.pk]))
        self.client.post(reverse("evaluation_purge", args=[e.pk]))
        self.assertFalse(Evaluation.all_objects.exists())
        self.assertFalse(DeletedRecord.objects.exists())

    def test_only_trash_cap_restores_and_branch_scope_hides_others(self):
        c, _ = self.make_complaint()
        self.client.post(reverse("complaint_delete", args=[c.pk]))
        record = DeletedRecord.objects.get()
        other = Branch.objects.create(name="الشروق")
        for role in ("quality_manager", "inspector"):
            u = User.objects.create_user(f"u_{role}", password="x")
            Profile.objects.create(user=u, role=role).branches.set([self.branch])
            self.client.force_login(u)
            self.assertEqual(self.client.post(reverse("deleted_restore", args=[record.pk])).status_code, 403, role)
            self.assertEqual(self.client.post(reverse("deleted_purge", args=[record.pk])).status_code, 403, role)
        self.assertTrue(DeletedRecord.objects.filter(pk=record.pk).exists())
        # someone with the trash who sees only another branch doesn't see it
        from ..deleted import visible
        u = User.objects.create_user("scoped", password="x")
        Profile.objects.create(user=u, role="inspector", caps=["trash.view", "trash.edit"]).branches.set([other])
        self.assertFalse(visible(u).exists())
        self.assertEqual(list(visible(self.admin_user)), [record])


class CorrectiveActionTests(LoggedIn):
    def test_empty_action_dropped_by_the_app_keeps_nothing_a_filled_one_is_kept(self):
        from django.utils import timezone

        from ..models import CorrectiveAction, EvaluationLine
        from ..workflow.capa_items import sync_actions
        e = Evaluation.objects.create(branch=Branch.objects.create(name="البحر"), date="2026-11-20")
        line = EvaluationLine.objects.create(evaluation=e, item=make_item("بند", 2), rating=2, max_score=2)
        CorrectiveAction.objects.create(evaluation=e, line=line)
        sync_actions(e)   # not a problem: the empty action goes, nothing is kept
        self.assertFalse(CorrectiveAction.objects.exists())
        self.assertFalse(DeletedRecord.objects.exists())
        CorrectiveAction.objects.create(evaluation=e, line=line, cause="الثلاجة عطلانة", updated_at=timezone.now())
        sync_actions(e)   # someone wrote in it: a copy is kept
        self.assertFalse(CorrectiveAction.objects.exists())
        self.assertEqual(DeletedRecord.objects.get().model, "إجراء تصحيحي")
