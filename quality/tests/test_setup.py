"""«الفروع والبنود»: branches, items, short names, rating scales and shared buildings."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class SetupTests(LoggedIn):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin", "", "x"))

    def test_requires_staff(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("setup")).status_code, 302)

    def paste(self, type_, text, **extra):
        return self.client.post(reverse("setup"), {"kind": "items", "type": type_, "text": text, **extra}, follow=True)

    def test_paste_items_from_excel(self):
        text = "نظافة\t5\tالنظافة\nحرارة الثلاجات\t10,5\tسلامة الغذاء\nبند بدون درجة\n"
        self.paste("sales", text)
        scores = [sc.max_score for sc in ItemScope.objects.order_by("item__order")]
        self.assertEqual(scores, [Decimal("5"), Decimal("10.5"), Decimal("1")])
        self.assertEqual(Item.objects.get(name="حرارة الثلاجات").section, "سلامة الغذاء")

    def test_paste_accepts_section_before_score(self):
        self.paste("sales", "بند\tالنظافة\t6\n")
        sc = ItemScope.objects.get()
        self.assertEqual((sc.item.section, sc.max_score), ("النظافة", Decimal("6")))

    def test_same_item_in_second_type_becomes_shared(self):
        self.paste("sales", "مشترك\t3\tقسم\nفرع بس\t6\tقسم\n")
        r = self.paste("production", "مشترك \t3\tقسم \nإنتاج بس\t9\tقسم\n")
        self.assertContains(r, "1 بند جديد")
        self.assertContains(r, "1 بند موجود اتربط")
        self.assertEqual(Item.objects.count(), 3)
        shared = Item.objects.get(name="مشترك")
        self.assertEqual(sorted(shared.scopes.values_list("location_type", flat=True)), ["production", "sales"])

    def test_replace_unlinks_only_that_type(self):
        self.paste("sales", "أ\t1\nب\t1\n")
        self.paste("production", "أ\t1\nب\t1\n")
        self.paste("production", "أ\t2\n", replace="on")
        self.assertEqual(list(ItemScope.objects.filter(location_type="production").values_list("item__name", "max_score")),
                         [("أ", Decimal("2"))])
        self.assertEqual(ItemScope.objects.filter(location_type="sales").count(), 2)

    def test_paste_requires_type(self):
        r = self.paste("", "أ\t1\n")
        self.assertContains(r, "اختار النوع")
        self.assertFalse(Item.objects.exists())

    def test_bad_score_saves_nothing(self):
        self.paste("sales", "أ\t5\nب\tكتير\tقسم\n")
        self.assertFalse(Item.objects.exists())

    def test_matrix_links_unlinks_and_rescores(self):
        a = make_item("أ", 3, types=("sales",))
        self.client.post(reverse("setup"), {"kind": "matrix", "ids": [a.pk], f"s_{a.pk}_sales": "",
                                            f"s_{a.pk}_production": "4.5", f"s_{a.pk}_bakery": "2"})
        self.assertEqual(dict(a.scopes.values_list("location_type", "max_score")),
                         {"production": Decimal("4.5"), "bakery": Decimal("2")})

    def test_branch_type_editable(self):
        b = Branch.objects.create(name="الإنتاج")
        self.act(kind="branch_edit", id=b.pk, name="الإنتاج", type="production")
        self.assertEqual(Branch.objects.get(pk=b.pk).type, "production")
        self.act(kind="branch_add", name="المخبز", type="bakery")
        self.assertEqual(Branch.objects.get(name="المخبز").type, "bakery")

    def act(self, **data):
        return self.client.post(reverse("setup"), data, follow=True)

    def test_add_branch_appends_and_rejects_duplicate(self):
        self.act(kind="branch_add", name="  البستان ")
        self.act(kind="branch_add", name="النخيل")
        r = self.act(kind="branch_add", name="البستان")
        self.assertContains(r, "بالفعل")
        self.assertEqual(list(Branch.objects.values_list("name", "order")), [("البستان", 1), ("النخيل", 2)])

    def test_rename_and_reorder(self):
        b = Branch.objects.create(name="الجامعه", order=1)
        Branch.objects.create(name="الشروق", order=2)
        self.act(kind="branch_edit", id=b.pk, name="البحر", order="5")
        b.refresh_from_db()
        self.assertEqual((b.name, b.order), ("البحر", 5))
        self.assertEqual(Branch.objects.first().name, "الشروق")
        r = self.act(kind="branch_edit", id=b.pk, name="الشروق")
        self.assertContains(r, "بالفعل")

    def test_toggle_hides_from_entry(self):
        b = Branch.objects.create(name="المخزن")
        make_item("أ")
        self.act(kind="branch_toggle", id=b.pk)
        self.assertFalse(Branch.objects.get(pk=b.pk).active)
        self.assertNotContains(self.client.get(reverse("entry")), "المخزن")

    def test_delete_only_without_evaluations(self):
        free = Branch.objects.create(name="المخبز")
        used = Branch.objects.create(name="الإنتاج")
        Evaluation.objects.create(branch=used, date=datetime.date(2026, 11, 1))
        self.act(kind="branch_delete", id=free.pk)
        r = self.act(kind="branch_delete", id=used.pk)
        self.assertContains(r, "مينفعش تمسح")
        self.assertEqual(list(Branch.objects.values_list("name", flat=True)), ["الإنتاج"])


class ShortNameTests(LoggedIn):
    def test_matrix_saves_short_name(self):
        it = make_item("هل يتم الالتزام بنظافة البالوعات يوميا ؟", 3)
        self.client.post(reverse("setup"), {"kind": "matrix", "ids": [it.pk], f"s_{it.pk}_sales": "3",
                                            f"short_{it.pk}": "  نظافة البالوعات "})
        it.refresh_from_db()
        self.assertEqual((it.short_name, it.label), ("نظافة البالوعات", "نظافة البالوعات"))

    def test_auto_label_when_blank(self):
        self.assertEqual(make_item("هل يتم الالتزام بزمن التوصيل ؟").label, "زمن التوصيل")


class ItemEditDeleteTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")
        self.a = make_item("هل الأرضية نظيفة ؟", 4, "النظافة", 1)
        self.b = make_item("هل يوجد صابون ؟", 2, "النظافة", 2)

    def matrix(self, **extra):
        data = {"kind": "matrix", "ids": [self.a.pk, self.b.pk],
                f"s_{self.a.pk}_sales": "4", f"s_{self.b.pk}_sales": "2"}
        data.update(extra)
        return self.client.post(reverse("setup"), data, follow=True)

    def test_edit_name_and_section(self):
        self.matrix(**{f"name_{self.a.pk}": " هل الأرضيات نظيفة ؟ ", f"section_{self.a.pk}": "النظافة العامة"})
        self.a.refresh_from_db()
        self.assertEqual((self.a.name, self.a.section), ("هل الأرضيات نظيفة ؟", "النظافة العامة"))

    def test_empty_name_rejected(self):
        r = self.matrix(**{f"name_{self.a.pk}": "  "})
        self.assertContains(r, "نص بند فاضي")
        self.a.refresh_from_db()
        self.assertEqual(self.a.name, "هل الأرضية نظيفة ؟")

    def test_delete_hides_item_but_keeps_history(self):
        url = reverse("entry")
        self.client.post(url, {"branch": self.branch.pk, "date": "2026-11-20",
                               f"item_{self.a.pk}": "2", f"item_{self.b.pk}": "0", f"note_{self.b.pk}": "ملاحظة"})
        e = Evaluation.objects.get()
        before = e.totals()
        r = self.matrix(**{f"del_{self.b.pk}": "on"})
        self.assertContains(r, "اتحذف 1 بند")
        self.b.refresh_from_db()
        self.assertFalse(self.b.active)
        self.assertFalse(self.b.scopes.exists())
        self.assertNotContains(self.client.get(url, {"branch": self.branch.pk}), "يوجد صابون")
        # old evaluation unchanged, even after re-saving it
        self.assertEqual(Evaluation.objects.get().totals(), before)
        self.client.post(url, {"branch": self.branch.pk, "date": "2026-11-20", f"item_{self.a.pk}": "2"})
        self.assertEqual(e.lines.count(), 2)
        # still listed in the old evaluation's detail page
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "يوجد صابون")

    def test_repasting_deleted_item_restores_it(self):
        self.matrix(**{f"del_{self.b.pk}": "on"})
        self.client.post(reverse("setup"), {"kind": "items", "type": "sales", "text": "هل يوجد صابون ؟\t2\tالنظافة"})
        self.b.refresh_from_db()
        self.assertTrue(self.b.active)
        self.assertTrue(self.b.scopes.filter(location_type="sales").exists())


    def test_new_item_joins_its_existing_group(self):
        make_item("هل الإضاءة كافية ؟", 2, "المبنى", 3)
        self.client.post(reverse("setup"), {"kind": "items", "type": "sales", "text": "هل يوجد مناديل ؟\t2\tالنظافة"})
        html = self.client.get(reverse("setup")).content.decode()
        self.assertEqual(html.count('data-key="النظافة"'), 1)
        self.assertLess(html.index("يوجد مناديل"), html.index('data-key="المبنى"'))
        entry = self.client.get(reverse("entry"), {"branch": self.branch.pk}).content.decode()
        self.assertLess(entry.index("يوجد مناديل"), entry.index("الإضاءة كافية"))

    def test_drag_reorder_and_move_to_other_group(self):
        c = make_item("هل الإضاءة كافية ؟", 2, "المبنى", 3)
        r = self.client.post(reverse("setup"), {
            "kind": "matrix", "ids": [self.b.pk, c.pk, self.a.pk], "reordered": "1",
            f"s_{self.a.pk}_sales": "4", f"s_{self.b.pk}_sales": "2", f"s_{c.pk}_sales": "2",
            f"section_{self.a.pk}": "المبنى", f"section_{self.b.pk}": "النظافة", f"section_{c.pk}": "المبنى",
        }, follow=True)
        self.assertContains(r, "تم حفظ")
        self.assertEqual(list(Item.objects.order_by("order").values_list("pk", flat=True)), [self.b.pk, c.pk, self.a.pk])
        self.a.refresh_from_db()
        self.assertEqual(self.a.section, "المبنى")


class SharedBuildingTests(LoggedIn):
    """Two branches in one building (the factory and the warehouse): a location there names both."""

    def test_place_name_joins_branches_at_the_same_place(self):
        from ..models import LocationPing, Shift
        from ..tracking import day_rows, place_name
        prod = Branch.objects.create(name="الإنتاج", latitude=Decimal("30.048201"), longitude=Decimal("31.277636"))
        store = Branch.objects.create(name="المخزن", latitude=Decimal("30.048201"), longitude=Decimal("31.277636"))
        bakery = Branch.objects.create(name="المخبز", latitude=Decimal("30.018154"), longitude=Decimal("31.250914"))
        self.assertEqual(place_name(prod), "الإنتاج / المخزن")
        self.assertEqual(place_name(store), "المخزن / الإنتاج")
        self.assertEqual(place_name(bakery), "المخبز")
        sup = User.objects.create_user("sup", password="x", first_name="مشرف")
        Profile.objects.create(user=sup, role="inspector")
        self.client.force_login(sup)
        self.client.post(reverse("shift_start"), {"geo_lat": "30.048200", "geo_lng": "31.277630", "geo_acc": "10"})
        self.assertTrue(Shift.objects.filter(user=sup, ended_at__isnull=True).exists())
        row = day_rows([sup], timezone.localdate())[0]
        self.assertIn(row["last"]["branch"], ("الإنتاج / المخزن", "المخزن / الإنتاج"))
        self.assertTrue(row["last"]["inside"])
        self.assertEqual(LocationPing.objects.get(user=sup).source, "start")


class RatingScaleTests(LoggedIn):
    """Each item is rated on a scale set from «الفروع والبنود»: its options, labels and which ones are problems."""

    def setUp(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.objects.update_or_create(kind="quality", defaults={"visit_approval": False, "capa": False, "require_photo": False})
        self.branch = Branch.objects.create(name="فرع س")
        self.a = make_item("بند عادي", "10", "س", 1)
        self.b = make_item("بند نعم ولا", "10", "س", 2)

    def make_scale(self, name, rows, default=False):
        data = {"kind": "scale_save", "report": "quality", "name": name}
        for n, (value, label, problem) in enumerate(rows):
            data.update({f"value_{n}": str(value), f"label_{n}": label})
            if problem:
                data[f"problem_{n}"] = "on"
        if default:
            data["default"] = "1"
        self.client.post(reverse("setup"), data)
        from ..models import RatingScale
        return RatingScale.objects.get(name=name)

    def save(self, ra, rb, **extra):   # quality approval is off here: a saved visit closes straight away
        return self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-01",
                                                   f"item_{self.a.pk}": str(ra), f"item_{self.b.pk}": str(rb),
                                                   **extra})

    def test_builtin_scales_exist(self):
        from ..models import default_scale
        self.assertEqual(default_scale("quality").values, [2, 1, 0])
        self.assertEqual(default_scale("visit").values, [3, 2, 1])

    def test_item_with_its_own_scale(self):
        yn = self.make_scale("نعم / لا", [(1, "نعم", False), (0, "لا", True)])
        self.client.post(reverse("setup"), {"kind": "matrix", "report": "quality", "ids": [self.a.pk, self.b.pk],
                                            f"s_{self.a.pk}_sales": "10", f"s_{self.b.pk}_sales": "10",
                                            f"scale_{self.b.pk}": str(yn.pk)})
        self.b.refresh_from_db()
        self.assertEqual(self.b.scale, yn)
        page = self.client.get(reverse("entry"), {"branch": self.branch.pk})
        self.assertContains(page, "نعم")
        self.assertEqual(self.save(2, 2).status_code, 200)   # 2 isn't an option of «نعم / لا»
        self.assertFalse(Evaluation.objects.exists())
        self.assertContains(self.save(2, 0), "محتاج ملاحظة")   # «لا» is a problem: needs a note
        self.save(2, 0, **{f"note_{self.b.pk}": "مفيش"})
        e = Evaluation.objects.get()
        line = e.lines.get(item=self.b)
        self.assertEqual((line.label, line.problem, line.out_of), ("لا", True, 1))
        self.assertEqual(e.totals()[2], Decimal("50.0"))
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-02",
                                            f"item_{self.a.pk}": "2", f"item_{self.b.pk}": "1"})
        self.assertEqual(Evaluation.objects.get(date="2026-11-02").totals()[2], Decimal("100.0"))

    def test_five_point_scale_scores_by_value(self):
        five = self.make_scale("من 1 لـ 5", [(5, "ممتاز", False), (4, "كويس", False), (3, "متوسط", False),
                                             (2, "ضعيف", True), (1, "سيء", True)], default=True)
        self.assertEqual(list(five.default_for), ["quality"])
        self.save(5, 4)
        e = Evaluation.objects.get()
        self.assertEqual(e.totals()[2], Decimal("90.0"))   # (10 + 8) / 20
        self.assertFalse(any(l.problem for l in e.lines.all()))
        r = self.client.get(reverse("detail", args=[e.pk]))
        self.assertContains(r, "كويس")

    def test_changing_a_scale_keeps_old_lines(self):
        from ..models import default_scale
        self.save(1, 2, **{f"note_{self.a.pk}": "ناقص"})
        scale = default_scale("quality")
        self.client.post(reverse("setup"), {"kind": "scale_save", "report": "quality", "id": scale.pk,
                                            "name": scale.name, "value_0": "2", "label_0": "تمام",
                                            "value_1": "1", "label_1": "نص نص", "problem_1": "on",
                                            "value_2": "0", "label_2": "وحش", "problem_2": "on"})
        self.assertEqual(default_scale("quality").label(1), "نص نص")
        line = Evaluation.objects.get().lines.get(item=self.a)
        self.assertEqual(line.label, "جزئي")

    def test_scale_validation_and_delete(self):
        from ..models import RatingScale, default_scale
        n = RatingScale.objects.count()
        self.client.post(reverse("setup"), {"kind": "scale_save", "report": "quality", "name": "غلط",
                                            "value_0": "1", "label_0": "أ", "value_1": "1", "label_1": "ب"})
        self.assertEqual(RatingScale.objects.count(), n)   # the same number twice
        self.client.post(reverse("setup"), {"kind": "scale_delete", "report": "quality",
                                            "id": default_scale("quality").pk})
        self.assertEqual(RatingScale.objects.count(), n)   # a report's default can't be deleted
        yn = self.make_scale("نعم / لا", [(1, "نعم", False), (0, "لا", True)])
        self.b.scale = yn
        self.b.save()
        self.client.post(reverse("setup"), {"kind": "scale_delete", "report": "quality", "id": yn.pk})
        self.b.refresh_from_db()
        self.assertIsNone(self.b.scale)   # back on the default

    def test_add_one_item(self):
        yn = self.make_scale("نعم / لا", [(1, "نعم", False), (0, "لا", True)])
        self.client.post(reverse("setup"), {"kind": "item_add", "report": "maintenance", "name": "التكييف شغال؟",
                                            "section": "تكييف", "scale": str(yn.pk), "score_sales": "5",
                                            "score_bakery": "3"})
        item = Item.objects.get(name="التكييف شغال؟")
        self.assertEqual((item.kind, item.scale, item.section), ("maintenance", yn, "تكييف"))
        self.assertEqual(dict(item.scopes.values_list("location_type", "max_score")),
                         {"sales": Decimal("5"), "bakery": Decimal("3")})
        self.client.post(reverse("setup"), {"kind": "item_add", "report": "quality", "name": "بند من غير درجة"})
        self.assertFalse(Item.objects.filter(name="بند من غير درجة").exists())
