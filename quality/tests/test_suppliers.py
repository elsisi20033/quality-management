"""Receiving goods from suppliers."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse

from ..models import (
    Branch,
    Profile,
)
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class SupplierReportTests(LoggedIn):
    def setUp(self):
        from ..models import Product, Supplier
        self.branch = Branch.objects.create(name="فرع 1")
        self.product = Product.objects.create(name="فراخ", unit="كجم")
        self.supplier = Supplier.objects.create(name="مورد أ")
        # from the tests' made-up lists (starter_lists.py)
        self.safety = "درجة الحرارة مش مظبوطة"
        self.quality = "شكل المنتج مش سليم"
        self.accept = "الفاتورة مش موجودة"

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        p = Profile.objects.create(user=u, role=role)
        p.branches.set(branches)
        return u

    def post(self, pk=None, **extra):
        data = {"date": "2026-12-01", "product": self.product.pk, "supplier": self.supplier.pk,
                "total_qty": "100", **extra}
        url = reverse("supplier_edit", args=[pk]) if pk else reverse("supplier_new")
        return self.client.post(url, data)

    def photo(self, name="a.png"):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), "red").save(buf, "PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_reasons_by_group(self):
        from ..models import RejectReason
        groups = dict(RejectReason.objects.values_list("name", "group").filter(
            name__in=[self.safety, self.quality, self.accept]))
        self.assertEqual(groups, {self.safety: "safety", self.quality: "quality", self.accept: "accept"})
        # the same name may sit in two groups
        RejectReason.objects.create(group="quality", name=self.safety)
        self.assertEqual(RejectReason.objects.filter(name=self.safety).count(), 2)

    def test_defaults_quality_supervisors_and_manager(self):
        from ..permissions import role_caps
        qm, insp, bm = role_caps("quality_manager"), role_caps("inspector"), role_caps("branch_manager")
        self.assertTrue({"supplier.view", "supplier.edit", "supplier.delete", "supplier_data.edit"} <= qm)
        self.assertTrue({"supplier.view", "supplier.edit"} <= insp)
        self.assertNotIn("supplier.delete", insp)
        self.assertNotIn("supplier_data.edit", insp)
        self.assertFalse({c for c in bm if c.startswith("supplier")})

    def test_save_two_rejections_reasons_checks_and_photos(self):
        from ..models import SupplierReport
        r = self.post(rejected_safety="5", rejected_quality="7.5", safety_reasons=[self.safety, self.quality],
                      quality_reasons=[self.quality], other_reason="الكرتونة مبلولة", accept_checks=[self.accept],
                      acceptance_notes="الباقي سليم", photos=[self.photo(), self.photo("b.png")])
        rep = SupplierReport.objects.get()
        self.assertRedirects(r, reverse("supplier_detail", args=[rep.pk]))
        self.assertEqual(rep.safety_reasons, [self.safety])   # a quality reason can't be ticked as safety
        self.assertEqual(rep.quality_reasons, [self.quality])
        self.assertEqual(rep.accept_checks, [self.accept])
        self.assertEqual((rep.rejected_safety, rep.rejected_quality, rep.rejected_qty),
                         (Decimal("5"), Decimal("7.5"), Decimal("12.5")))
        self.assertEqual((rep.reject_percent, rep.safety_percent), (Decimal("12.5"), Decimal("5.0")))
        self.assertEqual(rep.photos.count(), 2)
        page = self.client.get(reverse("supplier_detail", args=[rep.pk]))
        for text in ("الكرتونة مبلولة", "الباقي سليم", self.accept, self.safety):
            self.assertContains(page, text)
        self.assertEqual(self.client.get(rep.photos.first().image.url).status_code, 200)
        self.product.name = "فراخ مجمدة"
        self.product.save()
        rep.refresh_from_db()
        self.assertEqual(rep.product_name, "فراخ")   # renaming the product doesn't change the report

    def test_validation(self):
        from ..models import SupplierReport
        self.assertContains(self.post(rejected_safety="5"), "لسلامة الغذاء: علّم السبب")
        self.assertContains(self.post(rejected_quality="5"), "للجودة: علّم السبب")
        self.assertContains(self.post(rejected_safety="60", rejected_quality="50", other_reason="x"),
                            "أكبر من الكمية الإجمالية")
        self.assertContains(self.post(total_qty="0"), "الكمية الإجمالية")
        self.assertContains(self.post(product=""), "اختار المنتج")
        self.assertFalse(SupplierReport.objects.exists())
        self.post(total_qty="٢٠٠", rejected_quality="١٠٫٥", quality_reasons=[self.quality])   # Arabic digits
        rep = SupplierReport.objects.get()
        self.assertEqual((rep.total_qty, rep.rejected_qty), (Decimal("200"), Decimal("10.5")))
        # an acceptance note alone, no rejection: fine
        self.post(accept_checks=[self.accept])
        self.assertEqual(SupplierReport.objects.count(), 2)

    def test_edit_removes_photos(self):
        from ..models import SupplierReport
        self.post(photos=[self.photo()])
        rep = SupplierReport.objects.get()
        ph = rep.photos.get()
        self.post(rep.pk, total_qty="80", remove_photo=[ph.pk])
        rep.refresh_from_db()
        self.assertEqual(rep.total_qty, Decimal("80"))
        self.assertFalse(rep.photos.exists())

    def test_list_summary_and_permissions(self):
        from ..models import SupplierReport
        self.post(rejected_safety="10", rejected_quality="10", safety_reasons=[self.safety],
                  quality_reasons=[self.quality])
        self.post(date="2026-12-02")
        self.post(date="2026-12-03", total_qty="50")
        page = self.client.get(reverse("suppliers"), {"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual(page.context["count"], 3)
        s = page.context["summary"][0]
        self.assertEqual((s["count"], s["rejected_count"], s["percent"], s["safety_pct"]),
                         (3, 1, Decimal("8.0"), Decimal("4.0")))
        self.assertEqual([g["key"] for g in page.context["reasons"]], ["safety", "quality"])
        self.assertEqual((page.context["safety_pct"], page.context["quality_pct"]), (Decimal("4.0"), Decimal("4.0")))
        self.assertEqual((s["safety_grade"], s["quality_grade"]), ("good", "good"))
        # a supervisor sees and fills them in, but may not delete
        self.client.force_login(self.user("m", "inspector", [self.branch]))
        page = self.client.get(reverse("suppliers"), {"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual(page.context["count"], 3)
        rep = SupplierReport.objects.first()
        self.assertEqual(self.client.post(reverse("supplier_delete", args=[rep.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("supplier_detail", args=[rep.pk])),
                               reverse("supplier_delete", args=[rep.pk]))
        # a branch manager has no access by default
        self.client.force_login(self.user("bm", "branch_manager", [self.branch]))
        self.assertEqual(self.client.get(reverse("suppliers")).status_code, 403)
        self.assertEqual(self.client.get(reverse("supplier_detail", args=[rep.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("dashboard")), reverse("suppliers"))

    def test_delete(self):
        from ..models import SupplierReport
        self.post(photos=[self.photo()])
        rep = SupplierReport.objects.get()
        self.client.post(reverse("supplier_delete", args=[rep.pk]))
        self.assertFalse(SupplierReport.objects.exists())

    def test_settings_lists_add_edit_delete(self):
        from ..models import Product, RejectReason, Supplier, SupplierReport
        url = reverse("supplier_data")
        self.client.post(url, {"tab": "products", "action": "add", "name": "لحمة", "unit": "كجم"})
        p = Product.objects.get(name="لحمة")
        self.client.post(url, {"tab": "products", "action": "save", "pk": p.pk, "name": "لحمة بلدي", "unit": "كجم",
                               "order": "3"})
        p.refresh_from_db()
        self.assertEqual((p.name, p.order, p.active), ("لحمة بلدي", 3, False))   # «نشط» unticked
        r = self.client.post(url, {"tab": "products", "action": "add", "name": "لحمة بلدي"}, follow=True)
        self.assertContains(r, "موجود قبل كده")
        self.client.post(url, {"tab": "suppliers", "action": "add", "name": "مورد ب", "phone": "0100"})
        self.assertTrue(Supplier.objects.filter(name="مورد ب", phone="0100").exists())
        # reasons: a group is chosen; acceptance notes are their own list
        self.client.post(url, {"tab": "reasons", "action": "add", "name": "سبب جديد", "group": "safety"})
        reason = RejectReason.objects.get(name="سبب جديد")
        self.assertEqual(reason.group, "safety")
        self.client.post(url, {"tab": "reasons", "action": "save", "pk": reason.pk, "name": "سبب جديد",
                               "group": "quality", "active": "1"})
        reason.refresh_from_db()
        self.assertEqual(reason.group, "quality")
        self.assertIn("سبب جديد", self.client.get(reverse("supplier_new")).context["choices"]["quality"])
        self.client.post(url, {"tab": "accept", "action": "add", "name": "ملاحظة جديدة", "group": "safety"})
        self.assertEqual(RejectReason.objects.get(name="ملاحظة جديدة").group, "accept")
        rows = self.client.get(url, {"tab": "reasons"}).context["rows"]
        self.assertNotIn("ملاحظة جديدة", [r.name for r, _ in rows])
        self.client.post(url, {"tab": "reasons", "action": "delete", "pk": reason.pk})
        self.assertFalse(RejectReason.objects.filter(name="سبب جديد").exists())
        # a product in a report can be deleted; the report keeps its name
        self.post()
        self.client.post(url, {"tab": "products", "action": "delete", "pk": self.product.pk})
        rep = SupplierReport.objects.get()
        self.assertEqual((rep.product_id, rep.product_name), (None, "فراخ"))
        self.assertEqual(self.client.get(reverse("supplier_detail", args=[rep.pk])).status_code, 200)
        # a supervisor can't change them
        self.client.force_login(self.user("m", "inspector", [self.branch]))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"tab": "products", "action": "add", "name": "x"}).status_code, 403)

    def test_settings_hub(self):
        page = self.client.get(reverse("settings"))
        for name in ("supplier_data", "setup", "approval_settings", "users", "org"):
            self.assertContains(page, reverse(name))
        self.client.force_login(self.user("m", "inspector", [self.branch]))
        self.assertEqual(self.client.get(reverse("settings")).status_code, 403)
        self.client.force_login(self.user("q", "quality_manager"))
        page = self.client.get(reverse("settings"))
        self.assertContains(page, reverse("supplier_data"))
        self.assertContains(page, reverse("setup"))

    def test_matrix_has_the_rows(self):
        from ..models import Role
        page = self.client.get(reverse("job_edit", args=[Role.objects.get(code="inspector").pk]))
        self.assertContains(page, 'value="supplier.edit"')
        self.assertContains(page, 'value="supplier_data.delete"')
