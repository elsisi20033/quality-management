"""The corrective action «بند بند»: saving one item, one photo, the owner and date of all items, the list of what
is left after «إرسال», and the two settings that shape the page."""
import datetime

from django.urls import reverse

from ..models import ApprovalPolicy, Evaluation
from .helpers import ApprovalSetup, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_approval import ApprovalTests


class CapaStepsTests(ApprovalSetup):
    save_visit = ApprovalTests.save_visit
    approve = ApprovalTests.approve
    write_capa = ApprovalTests.write_capa

    def approved(self, ra=0, rb=1):
        self.save_visit(ra=ra, rb=rb)
        e = Evaluation.objects.get(date=self.date)
        self.approve(e)
        e.refresh_from_db()
        self.client.force_login(self.bm)
        return e

    def page(self, e, query=""):
        return self.client.get(reverse("capa", args=[e.pk]) + query).content.decode()

    def set_policy(self, **values):
        from .. import workflow
        workflow.policy("quality")   # makes the row if there is none yet
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def test_one_item_is_saved_alone(self):
        e = self.approved()
        a, b = e.actions.order_by("pk")
        r = self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]),
                             {f"cause_{a.pk}": "الثلاجة محتاجة صيانة", f"immediate_{a.pk}": "اتنقلت المنتجات",
                              f"cause_{b.pk}": "مش المفروض يتحفظ"})
        self.assertEqual(r.status_code, 200)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual(a.cause, "الثلاجة محتاجة صيانة")
        self.assertEqual(b.cause, "")   # only the item that was sent
        self.assertEqual(r.json()["state"], "part")
        self.assertIn("الإجراء الوقائي", r.json()["missing"])

    def test_only_the_writer_saves(self):
        e = self.approved()
        a = e.actions.first()
        self.client.force_login(self.insp)
        r = self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"cause_{a.pk}": "x"})
        self.assertEqual(r.status_code, 403)

    def test_a_photo_goes_up_alone_and_can_be_taken_away(self):
        e = self.approved()
        a = e.actions.first()
        r = self.client.post(reverse("capa_photo_add", args=[e.pk, a.pk]), {"photo": _jpeg()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(a.photos.count(), 1)
        photo_id = r.json()["photo"]["id"]
        self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"del_aphoto_{a.pk}": str(photo_id)})
        self.assertEqual(a.photos.count(), 0)

    def test_no_more_photos_than_the_settings_allow(self):
        from ..models import GeneralSettings
        GeneralSettings.objects.update_or_create(pk=1, defaults={"photos_action": 1})
        e = self.approved()
        a = e.actions.first()
        self.client.post(reverse("capa_photo_add", args=[e.pk, a.pk]), {"photo": _jpeg()})
        r = self.client.post(reverse("capa_photo_add", args=[e.pk, a.pk]), {"photo": _jpeg()})
        self.assertEqual(r.status_code, 422)
        self.assertIn("أقصى عدد 1 صور", r.json()["errors"][0])
        self.assertEqual(a.photos.count(), 1)

    def test_owner_and_date_for_all_items(self):
        e = self.approved()
        a, b = e.actions.order_by("pk")
        due = (self.date + datetime.timedelta(days=2)).isoformat()
        self.client.post(reverse("capa_shared", args=[e.pk]), {"owner": "مدير الوردية", "due": due})
        self.assertEqual(set(e.actions.values_list("owner", flat=True)), {"مدير الوردية"})
        # one item changed on its own keeps its own when the shared one changes
        self.client.post(reverse("capa_item_save", args=[e.pk, b.pk]), {f"owner_{b.pk}": "الشيف"})
        self.client.post(reverse("capa_shared", args=[e.pk]), {"owner": "المشرف", "due": due,
                                                               "old_owner": "مدير الوردية", "old_due": due})
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.owner, b.owner), ("المشرف", "الشيف"))
        self.assertEqual(str(a.due), due)

    def test_sending_with_something_missing_lists_what_is_left(self):
        e = self.approved()
        r = self.client.post(reverse("capa", args=[e.pk]), {"action": "submit"})
        self.assertRedirects(r, reverse("capa", args=[e.pk]) + "?left=1", fetch_redirect_response=False)
        html = self.page(e, "?left=1")
        self.assertIn('id="capaLeft" aria-labelledby="capaLeftTitle" data-show', html)
        self.assertIn("لسه فاضل 2 بند", html)            # one message for all, not one per item
        self.assertEqual(html.count('class="toast error"'), 1)
        self.assertIn("روح لأول بند ناقص", html)

    def test_same_preventive_as_last_time_is_listed_as_missing(self):
        from .test_capa import CapaFormTests
        CapaFormTests.cycle(self, self.date - datetime.timedelta(days=9), preventive="جدول تنظيف يومي")
        e = self.approved(rb=2)
        self.write_capa(e, preventive="جدول تنظيف يومي")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertIn("إجراء وقائي مختلف عن المرة اللي فاتت", self.page(e, "?left=1"))

    def test_steps_setting_changes_the_page(self):
        e = self.approved()
        html = self.page(e)
        self.assertIn('id="capaForm" data-steps', html)
        self.assertIn('class="capa-row st-todo"', html)
        self.set_policy(capa_steps=False)
        html = self.page(e)
        self.assertNotIn("data-steps", html)
        self.assertNotIn('class="capa-row st-', html)      # every item on one page, as before

    def test_shared_setting_changes_the_page(self):
        e = self.approved()
        self.assertIn("المسؤول والموعد لكل البنود", self.page(e))
        self.set_policy(capa_shared=False)
        self.assertNotIn("المسؤول والموعد لكل البنود", self.page(e))
        r = self.client.post(reverse("capa_shared", args=[e.pk]), {"owner": "x"})
        self.assertEqual(r.status_code, 403)

    def test_counts_and_send_label_can_follow_the_items(self):
        """The page marks the numbers capa.js keeps in step with the items while they are written."""
        e = self.approved()
        html = self.page(e)
        for key in ("done", "part", "todo", "disp", "left"):
            self.assertIn(f'data-count="{key}"', html)
        self.assertIn('data-meter="done"', html)
        self.assertIn('<small data-left-label>', html)            # two items missing: shown
        self.write_capa(e, action="save")
        self.assertIn('<small data-left-label hidden>', self.page(e))   # nothing missing: hidden

    def rejected_back(self):
        """A visit whose action was sent, then the reviewer sent item a back with a reason."""
        e = self.approved()
        self.write_capa(e)
        a, b = e.actions.order_by("pk")
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "reject", f"bad_{a.pk}": "1",
                                                         f"why_{a.pk}": "الإجراء الوقائي مش واضح"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_returned")
        self.client.force_login(self.bm)
        return e, a, b

    def test_a_rejected_item_is_not_shown_as_done(self):
        e, a, b = self.rejected_back()
        html = self.page(e)
        self.assertIn('class="capa-row st-part"', html)               # the rejected one
        self.assertIn("سبب الرفض: الإجراء الوقائي مش واضح", html)       # its reason, in the list
        self.assertIn("تعديل حسب سبب الرفض", html)
        self.assertIn('class="capa-row st-done"', html)               # the other one stays done
        # sending it back unchanged isn't allowed
        self.client.post(reverse("capa", args=[e.pk]), {"action": "submit"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_returned")

    def test_saving_the_same_answers_is_not_a_change(self):
        e, a, b = self.rejected_back()
        r = self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"preventive_{a.pk}": a.preventive})
        self.assertIn("تعديل حسب سبب الرفض", r.json()["missing"])
        r = self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]),
                             {f"preventive_{a.pk}": "مراجعة يومية من المشرف وتوقيعه في الدفتر"})
        self.assertEqual(r.json()["state"], "done")
        self.client.post(reverse("capa", args=[e.pk]), {"action": "submit"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_a_new_photo_counts_as_a_change(self):
        e, a, b = self.rejected_back()
        r = self.client.post(reverse("capa_photo_add", args=[e.pk, a.pk]), {"photo": _jpeg()})
        self.assertEqual(r.json()["state"], "done")

    def test_a_full_send_still_works(self):
        e = self.approved()
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
