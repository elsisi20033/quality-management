"""A claim that affects more than one item (quality/claims/charge.py), what the quality team's form shows
(charge_form.py) and the items it suggests first (suggest.py)."""
from django.urls import reverse

from .. import claims, deleted, owned
from ..api_more import data_claims
from ..claims.charge_form import charge_form
from ..claims.suggest import NONE, roots
from ..models import Branch, Claim, ClaimSettings, DeletedRecord, Item, ItemScope
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401
from .test_claims_charge import ChargeSetup


class ManyItemsTests(ChargeSetup):
    def both(self, claim, **data):
        return self.decide(claim, item=[self.b.pk, self.a.pk], charge=self.store.pk, **data)

    def test_every_item_is_kept_in_the_order_chosen(self):
        c = self.make_claim()
        self.both(c)
        self.assertEqual((c.items, c.item), ([self.b, self.a], self.b))
        self.assertIn("البنود: درجة الحرارة، نظافة الثلاجة", c.events.last().text + "".join(e.text for e in c.events.all()))
        page = self.client.get(reverse("claim_detail", args=[c.pk]))
        self.assertContains(page, "البنود المتأثرة:")
        self.assertEqual(page.context["charge_form"]["chosen"], {self.a.pk, self.b.pk})

    def test_choosing_again_replaces_them(self):
        c = self.make_claim()
        self.both(c)
        self.decide(c, item=self.a.pk)
        self.assertEqual(Claim.objects.get(pk=c.pk).items, [self.a])
        self.both(c)
        self.decide(c, item="none")
        self.assertEqual(Claim.objects.get(pk=c.pk).items, [])

    def test_an_item_the_branch_no_longer_has_is_refused(self):
        c = self.make_claim()
        Item.objects.filter(pk=self.a.pk).update(active=False)
        self.both(c)
        self.assertEqual(c.charge, "")

    def test_one_item_only_when_the_setting_is_off(self):
        ClaimSettings.objects.update(many_items=False)
        c = self.make_claim()
        self.client.force_login(self.qm)
        self.assertNotContains(self.client.get(reverse("claim_detail", args=[c.pk])), 'type="checkbox" name="item"')
        self.both(c)
        self.assertEqual(c.charge, "")
        self.decide(c, item=self.b.pk)
        self.assertEqual(c.items, [self.b])

    def test_the_score_of_each_one_moves_in_the_visit(self):
        c = self.make_claim()
        self.both(c)
        self.save_visit(ra=0, rb=0, **{f"claim_{i.pk}": str(c.pk) for i in (self.a, self.b)})
        lines = list(self.visit().lines.all())
        self.assertEqual({(l.claim, l.department) for l in lines}, {(c, self.store)})
        row = owned.moved_items(lines, self.qm)[0]["rows"][0]
        self.assertEqual(row["visits"], 1)   # two items of one visit, not two visits
        self.assertIn("نظافة الثلاجة", row["name"])
        self.assertIn("درجة الحرارة", row["name"])

    def test_it_counts_in_the_report_of_each_item(self):
        other = make_item("أبواب الثلاجات", "5", "الصيانات", 3)
        Item.objects.filter(pk=other.pk).update(kind="maintenance")
        ClaimSettings.objects.update(kinds=["quality", "maintenance"])
        c = self.make_claim()
        self.decide(c, item=[self.a.pk, other.pk], charge=self.store.pk)
        self.assertEqual(c.items, [self.a, other])
        start = claims.visit_start(None, self.date)
        for kind in ("quality", "maintenance"):
            found = claims.covering(self.branch, kind, start)
            self.assertEqual(found, [c], kind)
            self.assertEqual(set(claims.by_item(found)), {self.a.pk, other.pk})

    def test_the_api_and_the_same_problem_warning_know_them_all(self):
        c = self.make_claim()
        self.both(c)
        out = data_claims(Branch.objects.all(), user=self.qm)["results"][0]
        self.assertEqual((out["item"], out["items"]), (self.b.name, [self.b.name, self.a.name]))
        ClaimSettings.objects.update(quality_decides=False)
        self.assertContains(self.post_claim(equipment="حاجة تانية"), "فيه بلاغ مفتوح لنفس الحاجة")   # item a

    def test_deleted_and_restored_with_all_its_items(self):
        c = self.make_claim()
        self.both(c)
        Claim.objects.get(pk=c.pk).delete()
        self.assertEqual(deleted.restore(DeletedRecord.objects.latest("pk"), self.user("root1", "admin")), "")
        self.assertEqual(Claim.objects.get(pk=c.pk).items, [self.b, self.a])


class FormTests(ChargeSetup):
    def test_the_department_that_has_it_and_the_branch_come_first(self):
        c = self.make_claim()
        form = charge_form(c)
        self.assertEqual([w["name"] for w in form["usual"]], ["الصيانة", "الفرع"])
        self.assertEqual({w["name"] for w in form["others"]} & {"المخازن", "المشتريات"}, {"المخازن", "المشتريات"})
        self.assertEqual({w["name"]: w["moves"] for w in form["usual"]}, {"الصيانة": None, "الفرع": None})

    def test_it_says_where_the_claim_would_move(self):
        c = self.make_claim()
        moves = lambda: {w["name"]: w["moves"] for w in charge_form(c)["others"] + charge_form(c)["usual"]}
        self.assertEqual(moves()["المشتريات"], self.buying)
        self.decide(c, charge=self.buying.pk)
        self.assertEqual((moves()["المشتريات"], moves()["الفرع"], moves()["الصيانة"]), (None, self.dept, self.dept))
        ClaimSettings.objects.update(charge_moves=False)
        self.assertEqual(set(moves().values()), {None})

    def test_a_maintenance_claim_opens_on_the_maintenance_items(self):
        other = make_item("أبواب الثلاجات", "5", "الصيانات", 3)
        Item.objects.filter(pk=other.pk).update(kind="maintenance")
        ClaimSettings.objects.update(kinds=["quality", "maintenance"])
        self.assertEqual([r["type"].key for r in charge_form(self.make_claim())["reports"]], ["maintenance", "quality"])
        self.assertEqual([r["type"].key for r in charge_form(self.make_routed())["reports"]], ["quality", "maintenance"])


class SuggestTests(ChargeSetup):
    def suggested(self, claim):
        return [pk for pk in charge_form(claim)["suggested"].split(",") if pk]

    def test_a_word_is_the_same_however_it_is_written(self):
        for one, other in (("تلاجة", "بالثلاجات"), ("البلاعات", "بالوعات"), ("مصيده", "المصائد"), ("الهود", "الاهواد")):
            self.assertEqual(roots(one), roots(other), one)

    def test_the_words_of_the_claim(self):
        c = self.make_claim(equipment="تلاجة العصير")
        self.assertEqual(self.suggested(c), [str(self.a.pk)])

    def test_what_was_chosen_for_a_claim_like_it(self):
        old = self.make_claim(equipment="فلاير الفارم")
        new = self.make_claim(equipment="الفلاير")
        Claim.objects.update(problem="مش شغال")
        self.assertEqual(self.suggested(new), [])
        self.decide(old, item=self.b.pk)
        self.assertEqual(self.suggested(new), [str(self.b.pk)])
        self.decide(old, item="none")
        self.assertEqual(self.suggested(new), [NONE])

    def test_the_setting_says_how_many(self):
        ItemScope.objects.filter(item=self.b).update(max_score=5)
        Item.objects.filter(pk=self.b.pk).update(name="حرارة الثلاجة")
        c = self.make_claim()
        for most in (2, 1, 0):
            ClaimSettings.objects.update(suggest_items=most)
            self.assertEqual(len(self.suggested(c)), most)
