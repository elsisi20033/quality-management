"""Filling in a report: ratings, notes, photos, required notes, and saving offline."""
import datetime
import io
import shutil
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    LinePhoto,
    Profile,
    ReportType,
)
from ..permissions import report_choices
from .helpers import (  # noqa: F401  (run before / after this file's tests)
    TMP_MEDIA,
    LoggedIn,
    big_photo,
    make_item,
    setUpModule,
    tearDownModule,
)


class EntryTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="فرع 1")
        self.a = make_item("بند أ", "10", "س1", 1)
        self.b = make_item("بند ب", "4", "س1", 2)
        self.c = make_item("بند ج", "6", "س2", 3)
        self.date = datetime.date(2026, 11, 30)

    def post(self, ra, rb, rc, **extra):
        data = {"branch": self.branch.pk, "date": self.date.isoformat(), **extra}
        for item, r in ((self.a, ra), (self.b, rb), (self.c, rc)):
            if r is not None:
                data[f"item_{item.pk}"] = str(r)
                if r < 2:
                    data.setdefault(f"note_{item.pk}", "ملاحظة")   # a rating below 2 needs a note
        return self.client.post(reverse("entry"), data)

    def test_scoring_full_half_zero(self):
        self.post(2, 1, 0)
        e = Evaluation.objects.get()
        score, max_total, pct = e.totals()
        self.assertEqual(score, Decimal("12"))  # 10 + 2 + 0
        self.assertEqual(max_total, Decimal("20"))
        self.assertEqual(pct, Decimal("60.0"))

    def test_missing_item_rejected(self):
        r = self.post(2, None, 2)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Evaluation.objects.exists())
        self.assertContains(r, "من غير تقييم")

    def test_resubmit_same_branch_date_updates(self):
        self.post(0, 0, 0)
        self.post(2, 2, 2)
        e = Evaluation.objects.get()
        self.assertEqual(e.lines.count(), 3)
        self.assertEqual(e.totals()[2], Decimal("100.0"))

    def test_preload_existing(self):
        self.post(2, 1, 0)
        r = self.client.get(reverse("entry"), {"branch": self.branch.pk, "date": self.date.isoformat()})
        self.assertContains(r, f'id="i{self.b.pk}_1" name="item_{self.b.pk}" value="1" checked')

    def test_snapshot_survives_item_change(self):
        self.post(2, 2, 2)
        ItemScope.objects.filter(item=self.a).update(max_score=100)
        self.assertEqual(Evaluation.objects.get().totals()[1], Decimal("20"))

    def test_pages_render(self):
        self.post(2, 1, 0)
        e = Evaluation.objects.get()
        self.assertEqual(self.client.get(reverse("list")).status_code, 200)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "60.0%")


class BranchTypeEntryTests(LoggedIn):
    def setUp(self):
        self.sales = Branch.objects.create(name="البستان", type="sales")
        self.prod = Branch.objects.create(name="الإنتاج", type="production")
        self.shared = make_item("مشترك", 3, types=("sales", "production"))
        self.sales_only = make_item("خدمة العملاء", 6, types=("sales",))
        Item.objects.filter(pk=self.shared.pk).update(order=1)

    def test_production_sees_only_its_items(self):
        r = self.client.get(reverse("entry"), {"branch": self.prod.pk, "date": "2026-11-30"})
        self.assertContains(r, "مشترك")
        self.assertNotContains(r, "خدمة العملاء")
        r = self.client.get(reverse("entry"), {"branch": self.sales.pk, "date": "2026-11-30"})
        self.assertContains(r, "خدمة العملاء")

    def test_production_evaluation_scored_on_its_items(self):
        self.client.post(reverse("entry"), {"branch": self.prod.pk, "date": "2026-11-30",
                                            f"item_{self.shared.pk}": "2"})
        e = Evaluation.objects.get()
        self.assertEqual(e.lines.count(), 1)
        self.assertEqual(e.totals()[2], Decimal("100.0"))

    def test_type_without_items_shows_message(self):
        bakery = Branch.objects.create(name="المخبز", type="bakery")
        r = self.client.get(reverse("entry"), {"branch": bakery.pk})
        self.assertContains(r, "مفيش بنود")

    def test_no_branch_shows_prompt(self):
        self.assertContains(self.client.get(reverse("entry")), "اختار الفرع")


class DecimalRenderTests(LoggedIn):
    def test_fractional_max_score_uses_dot(self):
        b = Branch.objects.create(name="ف")
        make_item("أ", "10.5")
        r = self.client.get(reverse("entry"), {"branch": b.pk})
        self.assertContains(r, 'data-max="10.50"')
        self.assertContains(r, "الدرجة العظمى: 10.50")


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class NotesAndPhotosTests(LoggedIn):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.branch = Branch.objects.create(name="فرع")
        self.a = make_item("أ", 5, order=1)
        self.b = make_item("ب", 5, order=2)
        self.date = "2026-11-30"

    def post(self, **extra):
        data = {"branch": self.branch.pk, "date": self.date, f"item_{self.a.pk}": "2", f"item_{self.b.pk}": "1",
                f"note_{self.b.pk}": "ملاحظة"}
        data.update(extra)
        return self.client.post(reverse("entry"), data)

    def test_note_and_photo_saved_and_shrunk(self):
        upload = big_photo()
        original = upload.size
        upload.seek(0)
        r = self.post(**{f"note_{self.a.pk}": "الأرضية مش نضيفة", f"photo_{self.a.pk}": [upload]})
        self.assertEqual(r.status_code, 302)
        line = Evaluation.objects.get().lines.get(item=self.a)
        self.assertEqual(line.note, "الأرضية مش نضيفة")
        photo = line.photos.get()
        self.assertTrue(Path(photo.image.path).exists())
        self.assertTrue(photo.image.name.endswith(".jpg"))
        self.assertEqual((photo.width, photo.height), (1600, 1200))
        self.assertLess(photo.size_bytes, original)
        self.assertEqual(photo.original_bytes, original)
        detail = self.client.get(reverse("detail", args=[line.evaluation_id]))
        self.assertContains(detail, "الأرضية مش نضيفة")
        self.assertContains(detail, photo.image.url)

    def test_edit_keeps_photos_and_can_delete(self):
        self.post(**{f"photo_{self.a.pk}": [big_photo(size=(800, 600))]})
        photo = LinePhoto.objects.get()
        path = Path(photo.image.path)
        self.post()  # re-save without touching photos
        self.assertTrue(LinePhoto.objects.filter(pk=photo.pk).exists())
        with self.captureOnCommitCallbacks(execute=True):   # the file goes only once the save is final
            self.post(del_photo=[str(photo.pk)])
        self.assertFalse(LinePhoto.objects.exists())
        self.assertFalse(path.exists())

    def test_reject_non_image(self):
        bad = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        r = self.post(**{f"photo_{self.a.pk}": [bad]})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "مش صورة صالحة")
        self.assertFalse(Evaluation.objects.exists())

    def test_accepts_heic_photo(self):
        import pillow_heif
        from PIL import Image

        buf = io.BytesIO()
        pillow_heif.from_pillow(Image.new("RGB", (400, 300), "red")).save(buf, format="HEIF")
        heic = SimpleUploadedFile("1000349296.heic", buf.getvalue(), content_type="image/heic")
        self.post(**{f"photo_{self.a.pk}": [heic]})
        photo = LinePhoto.objects.get()
        self.assertTrue(photo.image.name.endswith(".jpg"))

    def test_max_photos_per_item(self):
        files = [big_photo(f"{i}.png", (200, 200)) for i in range(6)]
        r = self.post(**{f"photo_{self.a.pk}": files})
        self.assertContains(r, "أقصى عدد")
        self.assertFalse(LinePhoto.objects.exists())

    def test_deleting_evaluation_removes_files(self):
        self.post(**{f"photo_{self.a.pk}": [big_photo(size=(300, 300))]})
        path = Path(LinePhoto.objects.get().image.path)
        with self.captureOnCommitCallbacks(execute=True):
            Evaluation.objects.get().delete()
        self.assertFalse(path.exists())

    def test_note_preloaded_on_edit(self):
        self.post(**{f"note_{self.b.pk}": "ملاحظة قديمة"})
        r = self.client.get(reverse("entry"), {"branch": self.branch.pk, "date": self.date})
        self.assertContains(r, "ملاحظة قديمة")


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class OfflineSyncTests(LoggedIn):
    """Saving from the page script (online or a draft uploaded later), duplicates, and the service worker."""

    def setUp(self):
        self.branch = Branch.objects.create(name="فرع")
        self.a = make_item("أ", 5, order=1)
        self.b = make_item("ب", 5, order=2)

    def send(self, client_id="abc123", offline=False, **extra):
        data = {"branch": self.branch.pk, "date": "2026-11-30", f"item_{self.a.pk}": "2",
                f"item_{self.b.pk}": "1", f"note_{self.b.pk}": "ملاحظة", f"note_{self.a.pk}": "ملاحظة",
                "client_id": client_id, **extra}
        if offline:
            data["offline"] = "1"
        return self.client.post(reverse("entry"), data, HTTP_X_ENTRY_SYNC="1")

    def test_json_save_and_duplicate_upload_is_ignored(self):
        from ..models import SubmissionReceipt
        r = self.send(**{f"photo_{self.a.pk}": [big_photo(size=(300, 300))]})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        ev = Evaluation.objects.get()
        self.assertEqual((data["ok"], data["id"], data["url"], data["created"]), (True, ev.pk, reverse("detail", args=[ev.pk]), True))
        # same draft sent again (answer lost on a weak connection): nothing applied twice
        r = self.send(**{f"photo_{self.a.pk}": [big_photo("p2.png", size=(300, 300))]}, **{f"item_{self.a.pk}": "0"})
        self.assertTrue(r.json()["duplicate"])
        self.assertEqual(LinePhoto.objects.count(), 1)
        self.assertEqual(ev.lines.get(item=self.a).rating, 2)
        self.assertEqual(SubmissionReceipt.objects.count(), 1)
        # a new submission (new id) updates normally
        self.send(client_id="def456", **{f"item_{self.a.pk}": "0"})
        self.assertEqual(ev.lines.get(item=self.a).rating, 0)

    def test_json_errors(self):
        r = self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-30",
                                                f"item_{self.a.pk}": "2", "client_id": "x1"}, HTTP_X_ENTRY_SYNC="1")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["missing"], [self.b.pk])
        self.assertFalse(Evaluation.objects.exists())

    def test_background_upload_marked_and_quiet(self):
        from ..models import SubmissionReceipt
        self.send(offline=True)
        self.assertTrue(SubmissionReceipt.objects.get().offline)
        # no "saved" message waiting to pop up on the next page
        r = self.client.get(reverse("list"))
        self.assertNotContains(r, "تم حفظ التقييم")
        self.send(client_id="online1")
        self.assertContains(self.client.get(reverse("list")), "تم تحديث تقييم")

    def test_plain_form_post_still_works(self):
        r = self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-30",
                                                f"item_{self.a.pk}": "2", f"item_{self.b.pk}": "2"})
        self.assertRedirects(r, reverse("detail", args=[Evaluation.objects.get().pk]))

    def test_blank_form_has_no_saved_data(self):
        self.send()
        url = reverse("entry")
        full = self.client.get(url, {"branch": self.branch.pk, "date": "2026-11-30"})
        self.assertContains(full, "checked")
        blank = self.client.get(url, {"branch": self.branch.pk, "date": "2026-11-30", "blank": "1"})
        self.assertNotContains(blank, 'value="2" checked')
        self.assertNotContains(blank, "فيه تقييم محفوظ")

    def test_service_worker_served_to_everyone(self):
        from ..pwa import asset_url
        self.client.logout()
        r = self.client.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r["Content-Type"])
        self.assertEqual(r["Cache-Control"], "no-cache")
        body = r.content.decode()
        self.assertNotIn("__VERSION__", body)
        self.assertIn(asset_url("entry.js"), body)
        self.assertNotIn('data-user=', self.client.get(reverse("login")).content.decode())

    def test_pages_load_offline_script_with_same_versions(self):
        from ..pwa import asset_url
        html = self.client.get(reverse("entry"), {"branch": self.branch.pk}).content.decode()
        for name in ("base.css", "pages.css", "features.css", "offline.js", "entry.js", "entry-photos.js",
                     "entry-save.js"):
            self.assertIn(asset_url(name), html)
        self.assertIn(f'data-user="{self.admin_user.pk}"', html)
        self.assertIn('id="syncBar"', html)


class OfflineFormsListTests(TestCase):
    """Pages tell the phone which branch forms to keep for offline use (only for people who evaluate)."""

    def test_a_new_report_and_the_pages_limit_reach_the_phone(self):
        from ..models import SecuritySettings
        self.client.force_login(User.objects.create_superuser("boss", "", "x"))
        Branch.objects.create(name="البستان")
        ReportType.objects.create(key="r77", name="فتح الفرع", order=9)
        s = SecuritySettings.get()
        s.hidden_pages_min = 60
        s.save()
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'data-reports="quality,maintenance,visit,r77"')
        self.assertContains(page, 'data-pages-min="60"')
        ReportType.objects.filter(key="r77").first().delete()
        self.assertNotContains(self.client.get(reverse("dashboard")), "r77")

    def test_forms_list_per_role(self):
        gom = Branch.objects.create(name="البستان")
        Branch.objects.create(name="مقفول", active=False)
        u = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=u, role="inspector").branches.set([gom])
        self.client.force_login(u)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, f'data-forms="{gom.pk}"')
        self.assertContains(page, f'data-reports="{",".join(report_choices(u))}"')
        v = User.objects.create_user("view", password="x")
        Profile.objects.create(user=v, role="viewer")
        self.client.force_login(v)
        self.assertNotContains(self.client.get(reverse("dashboard")), "data-forms=")


class NoteRequiredTests(LoggedIn):
    """A rating below 2 (partial / non-compliant) can't be saved without a note on that item: quality and maintenance."""

    def setUp(self):
        self.branch = Branch.objects.create(name="البستان", type="sales")
        self.a = make_item("أ", 2, "س", 1)
        self.b = make_item("ب", 2, "س", 2)
        self.m = Item.objects.create(name="صيانة", kind="maintenance")
        ItemScope.objects.create(item=self.m, location_type="sales", max_score=Decimal("5"))

    def test_quality_needs_note_below_two(self):
        data = {"branch": self.branch.pk, "date": "2026-11-20", f"item_{self.a.pk}": "1", f"item_{self.b.pk}": "2"}
        r = self.client.post(reverse("entry"), data)
        self.assertContains(r, "تقييمه محتاج ملاحظة ومن غير ملاحظة")
        self.assertFalse(Evaluation.objects.exists())
        r = self.client.post(reverse("entry"), data, HTTP_X_ENTRY_SYNC="1")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["missing"], [self.a.pk])
        data[f"note_{self.a.pk}"] = "   "
        self.client.post(reverse("entry"), data)
        self.assertFalse(Evaluation.objects.exists())   # spaces only isn't a note
        data[f"note_{self.a.pk}"] = "الأرضية مش نضيفة"
        self.client.post(reverse("entry"), data)
        self.assertEqual(Evaluation.objects.get().lines.get(item=self.a).note, "الأرضية مش نضيفة")

    def test_maintenance_needs_note_below_two(self):
        data = {"report": "maintenance", "branch": self.branch.pk, "date": "2026-11-20", f"item_{self.m.pk}": "0"}
        self.client.post(reverse("entry"), data)
        self.assertFalse(Evaluation.objects.exists())
        data[f"note_{self.m.pk}"] = "التكييف عطلان"
        self.client.post(reverse("entry"), data)
        self.assertEqual(Evaluation.objects.get().kind, "maintenance")
