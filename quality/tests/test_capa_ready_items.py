"""Sending the corrective action item by item, the last deadline with some items finished, and the after-fix photo that
waits for the fix date (workflow/ready_items.py)."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import capa_follow, workflow
from ..models import ApprovalPolicy, Evaluation
from .helpers import ApprovalSetup, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _TwoItems(ApprovalSetup):
    """An approved visit with two problems; the report closes 48 hours after the approval."""

    def setUp(self):
        super().setUp()
        workflow.policy("quality")
        self.set_policy(working_days=False, capa_close_hours=48, capa_photo=True)
        self.save_visit(ra=0, rb=0)
        self.e = self.visit()
        self.approve(self.e)
        self.reload()

    def set_policy(self, **values):
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def reload(self):
        self.e = Evaluation.objects.get(pk=self.e.pk)
        self.first, self.second = self.e.actions.order_by("line__item__order", "pk")

    def send(self, *actions, due_in=-1, photo=True, action="submit"):
        """The branch manager writes these items and presses «إرسال»."""
        self.client.force_login(self.bm)
        data = {"action": action}
        due = timezone.localdate() + datetime.timedelta(days=due_in)
        for a in actions:
            data.update({f"cause_{a.pk}": "مفيش جدول", f"immediate_{a.pk}": "اتنضفت", f"owner_{a.pk}": "مشرف الوردية",
                         f"preventive_{a.pk}": "جدول يومي موقّع", f"due_{a.pk}": due.isoformat()})
            if photo:
                data[f"aphoto_{a.pk}"] = _jpeg()
        r = self.client.post(reverse("capa", args=[self.e.pk]), data)
        self.reload()
        return r

    def time_out(self, field="approved_at"):
        """49 hours pass: past the last deadline."""
        Evaluation.objects.filter(pk=self.e.pk).update(**{field: timezone.now() - datetime.timedelta(hours=49)})
        workflow.sweep()
        self.reload()

    def page(self, who):
        self.client.force_login(who)
        return self.client.get(reverse("capa", args=[self.e.pk]))


class ItemByItemTests(_TwoItems):

    def test_the_finished_item_is_sent_and_the_other_stays(self):
        self.send(self.first)
        self.assertEqual(self.e.status, "capa")
        self.assertIsNotNone(self.first.sent_at)
        self.assertIsNone(self.second.sent_at)
        self.assertContains(self.page(self.bm), "اتبعت ✓")

    def test_the_review_starts_when_the_last_item_is_sent(self):
        self.send(self.first)
        self.send(self.second)
        self.assertEqual(self.e.status, "capa_review")
        self.assertIsNotNone(self.second.sent_at)

    def test_switched_off_nothing_goes_until_all_are_finished(self):
        self.set_policy(send_ready=False)
        self.send(self.first)
        self.assertEqual(self.e.status, "capa")
        self.assertIsNone(self.first.sent_at)
        self.time_out()
        self.assertEqual((self.e.status, self.e.capa_missed), ("closed", True))

    def test_a_rejected_item_must_be_sent_again(self):
        self.send(self.first, self.second)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[self.e.pk]), {
            "action": "reject", f"bad_{self.first.pk}": "1", f"why_{self.first.pk}": "عام"})
        self.reload()
        self.assertIsNone(self.first.sent_at)
        self.assertIsNotNone(self.second.sent_at)


class LastDeadlineTests(_TwoItems):

    def test_finished_items_are_reviewed_and_the_others_close(self):
        self.send(self.first)
        self.time_out()
        self.assertEqual((self.e.status, self.e.capa_missed), ("capa_review", False))
        self.assertEqual((self.first.unanswered, self.second.unanswered), (False, True))
        self.assertTrue(any("راحوا للمراجعة" in n for n in self.notes(self.bm)))
        self.assertTrue(any("راحوا للمراجعة" in n for n in self.notes(self.ops)))
        self.assertContains(self.page(self.qm), "اتقفل من غير إجراء تصحيحي كامل")
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": "accept"})
        self.reload()
        self.assertEqual((self.e.status, self.first.review, self.second.review), ("closed", "accepted", ""))

    def test_a_finished_item_only_saved_counts_too(self):
        self.send(self.first, action="save")
        self.time_out()
        self.assertEqual(self.e.status, "capa_review")

    def test_nothing_finished_closes_as_missed(self):
        self.time_out()
        self.assertEqual((self.e.status, self.e.capa_missed), ("closed", True))

    def test_only_items_accepted_before_a_rejection_do_not_count(self):
        self.send(self.first, self.second)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[self.e.pk]), {
            "action": "reject", f"bad_{self.first.pk}": "1", f"why_{self.first.pk}": "عام"})
        # written before the rejection, and not touched since
        self.e.actions.update(updated_at=timezone.now() - datetime.timedelta(hours=60))
        self.time_out("stage_at")
        self.assertEqual((self.e.status, self.e.capa_missed), ("closed", True))

    def test_follow_up_counts_it_as_partial_not_missed(self):
        self.send(self.first)
        self.time_out()
        today = timezone.localdate()
        t = capa_follow.follow([self.branch.pk], today - datetime.timedelta(days=30), today, "quality")["total"]
        self.assertEqual((t["partial"], t["missed"], t["on_time"], t["answered"]), (1, 0, 0, 1))

    def test_follow_up_tells_written_but_not_sent(self):
        self.client.force_login(self.bm)
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": "save", f"cause_{self.first.pk}": "مفيش جدول"})
        self.time_out()
        today = timezone.localdate()
        t = capa_follow.follow([self.branch.pk], today - datetime.timedelta(days=30), today, "quality")["total"]
        self.assertEqual((t["missed"], t["missed_started"]), (1, 1))


class LatePhotoTests(_TwoItems):

    def due_day(self):
        """The fix date comes (today, as the sweep sees it)."""
        self.e.actions.update(due=timezone.localdate())
        workflow.sweep()
        self.reload()

    def asked(self):
        return [n for n in self.notes(self.bm) if "ضيف صورة بعد التصحيح" in n]

    def add_photo(self, who, a):
        self.client.force_login(who)
        r = self.client.post(reverse("capa_late_photo", args=[self.e.pk, a.pk]), {f"late_{a.pk}": _jpeg()})
        self.reload()
        return r

    def test_a_coming_fix_date_is_sent_without_its_photo(self):
        self.send(self.first, self.second, due_in=5, photo=False)
        self.assertEqual(self.e.status, "capa_review")
        self.assertTrue(self.first.photo_owed)

    def test_a_past_date_or_one_too_far_needs_the_photo_now(self):
        self.send(self.first, self.second, due_in=0, photo=False)
        self.assertEqual(self.e.status, "capa")
        self.send(self.first, self.second, due_in=31, photo=False)
        self.assertEqual(self.e.status, "capa")

    def test_the_setting_changes_it(self):
        self.set_policy(photo_later_days=0)
        self.send(self.first, self.second, due_in=5, photo=False)
        self.assertEqual(self.e.status, "capa")

    def test_asked_once_on_the_day_and_added_after_the_close(self):
        self.send(self.first, self.second, due_in=5, photo=False)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": "accept"})
        workflow.sweep()
        self.assertEqual(self.asked(), [])
        self.due_day()
        workflow.sweep()
        self.assertEqual(len(self.asked()), 2)   # one per item, once
        self.assertEqual(self.e.status, "closed")
        self.assertContains(self.page(self.bm), reverse("capa_late_photo", args=[self.e.pk, self.first.pk]))
        self.add_photo(self.bm, self.first)
        self.assertFalse(self.first.photo_owed)
        self.assertEqual(len(self.first.fix_photos), 1)
        self.assertTrue(self.second.photo_owed)

    def test_only_who_writes_the_action_adds_it(self):
        self.send(self.first, self.second, due_in=5, photo=False)
        self.assertEqual(self.add_photo(self.insp, self.first).status_code, 403)
        self.assertTrue(self.first.photo_owed)
