"""The groups of «لاست المنتجات» (quality/stockouts/products.py): the products are shown under them, and both change from the
settings page."""
from importlib import import_module

from django.apps import apps
from django.urls import reverse

from .. import api_more
from ..models import DeletedRecord, MenuProduct, ProductGroup
from ..permissions import allowed_branches
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_stockouts import StockoutSetup


class GroupTests(StockoutSetup):
    def setUp(self):
        super().setUp()
        self.bread = ProductGroup.objects.get(name="العيش")
        self.basic = ProductGroup.objects.get(name="الأساسي")

    def post(self, **data):
        self.client.force_login(self.qm)
        return self.client.post(reverse("stockout_settings"), data, follow=True)

    def shown(self):
        """[(group's name, its products' names)] in the form."""
        self.client.force_login(self.bm)
        groups = self.client.get(reverse("stockouts")).context["form_products"]
        return [(group["name"], [p.name for p in group["products"]]) for group in groups]

    def test_products_show_under_their_group(self):
        self.assertEqual(self.shown(), [("من غير مجموعة", ["كفتة", "أرز"])])
        self.post(action="save", pk=self.kofta.pk, name="كفتة", order="1", active="1", group=self.basic.pk)
        self.post(action="add", names="عيش شامي\nعيش فينو", group=self.bread.pk)
        self.assertEqual(self.shown(), [("الأساسي", ["كفتة"]), ("العيش", ["عيش شامي", "عيش فينو"]),
                                        ("من غير مجموعة", ["أرز"])])
        self.post(action="group_save", pk=self.bread.pk, name="المخبوزات", order="0")   # renamed and put first
        self.assertEqual([name for name, _ in self.shown()], ["المخبوزات", "الأساسي", "من غير مجموعة"])
        listed = api_more.data_stockouts(allowed_branches(self.qm), user=self.qm)["product_list"]
        self.assertIn({"name": "عيش شامي", "group": "المخبوزات", "active": True}, listed)

    def test_groups_are_added_and_deleted(self):
        self.post(action="group_add", name="الحلو")
        self.post(action="group_add", name="الحلو")   # the name is taken
        sweets = ProductGroup.objects.get(name="الحلو")
        self.assertEqual(list(ProductGroup.objects.all())[-1], sweets)
        MenuProduct.objects.filter(pk=self.rice.pk).update(group=sweets)
        self.post(action="group_delete", pk=sweets.pk)
        self.rice.refresh_from_db()
        self.assertIsNone(self.rice.group)   # the product stays
        self.assertTrue(DeletedRecord.objects.filter(object_label="الحلو").exists())

    def test_the_starting_groups(self):
        for name in ("سجق", "شاورما فراخ", "عيش حبه كامله", "رايب بلوبيري", "V Cola"):
            MenuProduct.objects.create(name=name)
        MenuProduct.objects.filter(pk=self.rice.pk).update(group=self.bread)   # chosen already: it stays
        import_module("quality.migrations.0141_product_groups_start").start(apps, None)
        self.assertEqual(dict(MenuProduct.objects.values_list("name", "group__name")), {
            "كفتة": "الأساسي", "سجق": "الأساسي", "أرز": "العيش", "شاورما فراخ": "الشاورما", "عيش حبه كامله": "العيش",
            "رايب بلوبيري": "المشروبات", "V Cola": "المشروبات"})
        self.assertEqual(ProductGroup.objects.count(), 4)
