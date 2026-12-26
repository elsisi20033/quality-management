"""The corrective action: objections, the form, to-do, reminders, the board and closing without one."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import (
    Evaluation,
    GeneralSettings,
    Profile,
)
from .helpers import ApprovalSetup, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_approval import ApprovalTests


class CapaDisputeTests(TestCase):
    """«اعتراض على التقييم»: the branch manager objects to an item's rating instead of writing its corrective
    action; the quality manager accepts (the rating and the score change) or rejects (back for the action)."""

    setUp = ApprovalTests.setUp
    user = ApprovalTests.user
    save_visit = ApprovalTests.save_visit
    notes = ApprovalTests.notes
    visit = ApprovalTests.visit
    approve = ApprovalTests.approve
    write_capa = ApprovalTests.write_capa

    def approved(self, **kw):
        self.save_visit(**kw)
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        return e

    def dispute(self, e, reason="الثلاجة كانت في الصيانة", rating="2", action="submit"):
        self.client.force_login(self.bm)
        a = e.actions.get()
        return self.client.post(reverse("capa", args=[e.pk]), {
            "action": action, f"dispute_set_{a.pk}": "1", f"dispute_{a.pk}": "1",
            f"dispute_reason_{a.pk}": reason, f"dispute_rating_{a.pk}": rating})

    def answer(self, e, ok, new="2", reply="", action="accept"):
        a = e.actions.get()
        self.client.force_login(self.qm)
        data = {"action": action, f"dispute_ok_{a.pk}": "1" if ok else "0", f"dispute_new_{a.pk}": new,
                f"dispute_reply_{a.pk}": reply}
        return self.client.post(reverse("capa", args=[e.pk]), data)

    def test_branch_manager_sees_dispute_box(self):
        e = self.approved()
        self.client.force_login(self.bm)
        r = self.client.get(reverse("capa", args=[e.pk]))
        self.assertContains(r, 'value="dispute"')

    def test_dispute_needs_reason(self):
        e = self.approved()
        self.dispute(e, reason="")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertEqual(e.actions.get().dispute, "open")   # kept as a draft

    def test_dispute_goes_to_reviewer_without_action(self):
        e = self.approved()
        self.dispute(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        a = e.actions.get()
        self.assertEqual((a.dispute, a.dispute_rating, a.dispute_by), ("open", 2, self.bm))
        self.assertTrue(any("اعتراض" in t for t in self.notes(self.qm)))
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("capa", args=[e.pk])), "مدير الفرع معترض على التقييم")

    def test_accepted_dispute_changes_score_and_closes(self):
        e = self.approved()
        before = e.totals()[2]
        self.dispute(e)
        e.refresh_from_db()
        self.answer(e, True, new="2")
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        line = e.lines.get(item=self.a)
        self.assertEqual((line.rating, line.problem, line.label), (2, False, "مطابق"))
        self.assertGreater(e.totals()[2], before)
        a = e.actions.get()   # the record stays though the item is no longer a problem
        self.assertEqual((a.dispute, a.dispute_old, a.dispute_decided_by), ("accepted", 0, self.qm))
        log = e.changes.filter(details__0__new="disputes_settled").get()
        self.assertEqual(log.old_percent, before)
        self.assertTrue(any(d["kind"] == "rating" and d["old"] == 0 and d["new"] == 2 for d in log.details))
        told = [t for t in self.notes(self.insp) if "اعتراض" in t]   # the supervisor hears their rating changed
        self.assertEqual(len(told), 1)
        self.assertIn("اتقبل", told[0])
        self.assertIn(f"{before}% ←", told[0])
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "قبول الاعتراض على")

    def test_accepted_but_still_problem_goes_back_for_action(self):
        e = self.approved()
        self.dispute(e, rating="1")
        e.refresh_from_db()
        self.answer(e, True, new="1")
        e.refresh_from_db()
        self.assertEqual((e.status, e.capa_rejects), ("capa_returned", 0))
        a = e.actions.get()
        self.assertEqual(a.dispute, "accepted")
        self.assertEqual(e.lines.get(item=self.a).rating, 1)
        # no second dispute; the action is now required
        self.client.force_login(self.bm)
        self.assertNotContains(self.client.get(reverse("capa", args=[e.pk])), 'value="dispute"')
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_rejected_dispute_needs_reply_then_returns(self):
        e = self.approved()
        self.dispute(e)
        e.refresh_from_db()
        self.answer(e, False, reply="")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")   # a reason is required
        self.answer(e, False, reply="الصورة واضحة إن الثلاجة متسخة", action="reject")
        e.refresh_from_db()
        self.assertEqual((e.status, e.capa_rejects), ("capa_returned", 0))
        a = e.actions.get()
        self.assertEqual((a.dispute, a.review), ("rejected", "rejected"))
        self.assertEqual(e.lines.get(item=self.a).rating, 0)   # score unchanged
        self.assertTrue(any("اعتراضك على التقييم اترفض" in t for t in self.notes(self.bm)))
        told = [t for t in self.notes(self.insp) if "اعتراض" in t]
        self.assertEqual(len(told), 1)
        self.assertIn("اترفض", told[0])
        self.assertNotIn("النسبة", told[0])   # score unchanged: not mentioned
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_reviewer_must_answer_every_dispute(self):
        e = self.approved()
        self.dispute(e)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_open_dispute_is_never_auto_accepted(self):
        from ..models import ApprovalPolicy
        from ..workflow import sweep
        ApprovalPolicy.objects.create(auto_accept=True)
        e = self.approved()
        self.dispute(e)
        e.refresh_from_db()
        sweep(now=e.deadline + datetime.timedelta(hours=1))
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_dispute_reaches_reviewer_even_when_review_is_off(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.objects.create(capa_review=False)
        e = self.approved()
        self.dispute(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_without_dispute_box_no_dispute(self):
        from ..permissions import role_caps
        Profile.objects.filter(user=self.bm).update(
            caps=sorted(role_caps("branch_manager") - {"report.quality.dispute"}))
        e = self.approved()
        self.client.force_login(self.bm)
        self.assertNotContains(self.client.get(reverse("capa", args=[e.pk])), 'value="dispute"')
        self.dispute(e)
        e.refresh_from_db()
        self.assertEqual(e.actions.get().dispute, "")
        self.assertEqual(e.status, "capa")


class CapaFormTests(ApprovalSetup):
    """The corrective action form box by box («الإجراء بصورة ودوسة» switched off: test_ready_answers.py has it on): ready
    texts from earlier actions on the same item, and the photo from the camera or from the files."""

    def setUp(self):
        super().setUp()
        settings = GeneralSettings.get()
        settings.easy_answers = False
        settings.save()
        self.addCleanup(general.forget)

    def cycle(self, date, cause="مفيش جدول تنظيف", preventive="جدول تنظيف يومي موقّع من الوردية", review="accepted"):
        """A visit on `date` with item a at 0, approved, its action written and then reviewed."""
        from ..models import CorrectiveAction
        self.save_visit(date=date)
        e = Evaluation.objects.get(date=date)
        self.approve(e)
        e.refresh_from_db()
        CorrectiveAction.objects.filter(evaluation=e).update(cause=cause, immediate="اتنضفت", preventive=preventive,
                                                             review=review)
        return e

    def page(self, e):
        self.client.force_login(self.bm)
        return self.client.get(reverse("capa", args=[e.pk])).content.decode()

    def test_earlier_answers_are_offered(self):
        self.cycle(self.date - datetime.timedelta(days=9), cause="العامل مش متدرب على التنظيف")
        self.cycle(self.date - datetime.timedelta(days=8), cause="مكنش فيه مطهر", review="rejected")
        self.save_visit()
        e = self.visit()
        self.approve(e)
        html = self.page(e)
        self.assertIn('class="tip">العامل مش متدرب على التنظيف<', html)
        self.assertNotIn("مكنش فيه مطهر", html)   # a rejected answer is never offered

    def test_recurring_problem_does_not_offer_last_preventive_action(self):
        self.cycle(self.date - datetime.timedelta(days=20), preventive="مراجعة أسبوعية من المشرف")
        self.cycle(self.date - datetime.timedelta(days=9), preventive="جدول تنظيف يومي")
        self.save_visit()
        e = self.visit()
        self.approve(e)
        html = self.page(e)
        self.assertIn('class="tip">مراجعة أسبوعية من المشرف<', html)
        self.assertNotIn('class="tip">جدول تنظيف يومي<', html)   # last time's: it has to be different now

    def test_photo_from_camera_or_files(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        html = self.page(e)
        a = e.actions.get()
        # the picker: the camera and the files, added to each other in the one field that is sent
        self.assertIn('capture="environment" data-pick', html)
        self.assertIn('multiple data-pick', html)
        self.assertIn(f'name="aphoto_{a.pk}" accept="image/*" multiple hidden data-picked', html)
        # several in one go are kept
        self.client.post(reverse("capa", args=[e.pk]), {"action": "save", f"aphoto_{a.pk}": [_jpeg("a.jpg"), _jpeg("b.jpg")]})
        self.assertEqual(a.photos.count(), 2)


class CapaTodoTests(ApprovalSetup):
    """«مطلوب منك»: the branch manager sees the corrective actions waiting on them, with the time left, on any page."""

    def bar(self, user):
        self.client.force_login(user)
        html = self.client.get(reverse("notifications")).content.decode()
        return html.split('class="todo-bar"')[1].split("</section>")[0] if 'class="todo-bar"' in html else ""

    def test_branch_manager_sees_what_waits_with_time_left(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        bar = self.bar(self.bm)
        self.assertIn(reverse("capa", args=[e.pk]), bar)
        self.assertIn("البستان", bar)
        self.assertIn("1 من 1 بند", bar)
        self.assertIn("فاضل", bar)
        for other in (self.insp, self.qm, self.ops):   # only who writes it
            self.assertEqual(self.bar(other), "")

    def test_gone_once_sent_and_back_when_rejected(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.write_capa(e)
        self.assertEqual(self.bar(self.bm), "")
        self.client.force_login(self.qm)
        a = e.actions.get()
        self.client.post(reverse("capa", args=[e.pk]), {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": "مش واضح"})
        self.assertIn("اترفض ومحتاج تعديل", self.bar(self.bm))

    def other_branch(self, e):
        """Move visit `e` to a second branch of the branch manager's."""
        from ..models import Branch
        from ..models import Evaluation as Ev
        b = Branch.objects.create(name="فرع تاني")
        self.bm.profile.branches.add(b)
        Ev.objects.filter(pk=e.pk).update(branch=b)

    def test_late_one_shows_first_and_in_red(self):
        from ..models import Evaluation as Ev
        self.save_visit()
        old = self.visit()
        self.approve(old)
        self.save_visit(date=self.date - datetime.timedelta(days=3))
        late = Ev.objects.exclude(pk=old.pk).get()
        self.other_branch(late)   # same branch: the newer visit would close it (test_capa_newer.py)
        self.approve(late)
        Ev.objects.filter(pk=late.pk).update(deadline=timezone.now() - datetime.timedelta(hours=1))
        bar = self.bar(self.bm)
        self.assertLess(bar.index(reverse("capa", args=[late.pk])), bar.index(reverse("capa", args=[old.pk])))
        self.assertIn("todo-item late", bar)
        self.assertIn("المدة خلصت", bar)


class CapaReminderTests(ApprovalSetup):
    """A reminder to the branch manager `capa_remind_hours` before the corrective action's deadline, once."""

    def setUp(self):
        super().setUp()
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get("quality")
        pol.working_days = False   # the same any day of the week
        pol.save()
        self.save_visit()
        self.e = self.visit()
        self.approve(self.e)
        self.e.refresh_from_db()

    def at(self, hours_left, stage_hours=24):
        now = timezone.now()
        Evaluation.objects.filter(pk=self.e.pk).update(deadline=now + datetime.timedelta(hours=hours_left),
                                                       stage_at=now - datetime.timedelta(hours=stage_hours - hours_left))
        from .. import workflow
        workflow.sweep(now)

    def reminders(self):
        return [t for t in self.notes(self.bm) if "على ميعاد الإجراء التصحيحي" in t]

    def test_sent_once_a_few_hours_before(self):
        self.at(10)
        self.assertEqual(self.reminders(), [])          # too early
        self.at(3)
        self.assertEqual(len(self.reminders()), 1)
        self.assertIn("فاضل 3 ساعة", self.reminders()[0])
        self.assertIn("لسه 1 من 1 بند", self.reminders()[0])
        self.at(1)
        self.assertEqual(len(self.reminders()), 1)      # once per deadline
        self.assertEqual(self.notes(self.qm).count(self.reminders()[0]), 0)

    def test_again_for_the_new_deadline_after_a_rejection(self):
        self.at(3)
        self.write_capa(self.e)
        self.client.force_login(self.qm)
        a = self.e.actions.get()
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": "x"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.status, "capa_returned")
        self.assertFalse(self.e.capa_reminded)
        self.at(3)
        self.assertEqual(len(self.reminders()), 2)

    def test_on_the_settings_page(self):
        self.client.force_login(self.qm)
        html = self.client.get(reverse("approval_settings")).content.decode()
        self.assertIn('name="capa_remind_hours"', html)

    def test_off_or_step_too_short(self):
        from ..models import ApprovalPolicy
        self.at(3, stage_hours=4)                        # the whole step is 4 hours: no reminder at its start
        self.assertEqual(self.reminders(), [])
        ApprovalPolicy.objects.filter(kind="quality").update(capa_remind_hours=0)
        self.at(3)
        self.assertEqual(self.reminders(), [])


class CapaBoardTests(ApprovalSetup):
    """«متابعة الإجراء التصحيحي»: on time / late per branch and per branch manager, for the quality manager and
    operations, not for the branch manager."""

    def board(self, user, period="month"):
        self.client.force_login(user)
        r = self.client.get(reverse("approvals") + f"?period={period}")
        return r.context["board"], r.content.decode()

    def test_on_time_late_and_still_late(self):
        from ..models import Evaluation as Ev
        self.save_visit()
        sent = self.visit()
        self.approve(sent)
        self.write_capa(sent)                          # in time, with a cause and a photo
        self.save_visit(date=self.date - datetime.timedelta(days=1))
        open_late = Ev.objects.exclude(pk=sent.pk).get()
        self.approve(open_late)
        Ev.objects.filter(pk=open_late.pk).update(approved_at=timezone.now() - datetime.timedelta(days=10))
        board, html = self.board(self.qm, "30")
        row = board["branches"][0]
        self.assertEqual((row["total"], row["on_time"], row["late"], row["open_late"]), (2, 1, 0, 1))
        self.assertEqual(row["pct"], 50)
        self.assertEqual(row["complete_pct"], 100)
        self.assertEqual(row["managers"], "bm")
        self.assertEqual(board["managers"][0]["name"], "bm")
        self.assertIn("متابعة الإجراء التصحيحي", html)

    def test_sent_late_counts_as_late(self):
        from ..models import Evaluation as Ev
        self.save_visit()
        e = self.visit()
        self.approve(e)
        Ev.objects.filter(pk=e.pk).update(approved_at=timezone.now() - datetime.timedelta(days=9))
        self.write_capa(e)
        row = self.board(self.qm, "30")[0]["branches"][0]
        self.assertEqual((row["on_time"], row["late"], row["pct"]), (0, 1, 0))

    def test_who_sees_it(self):
        self.assertIsNotNone(self.board(self.ops)[0])
        self.assertIsNotNone(self.board(self.qm)[0])
        self.assertIsNone(self.board(self.bm)[0])   # the page is everyone's; the board isn't the branch manager's
        self.assertIsNone(self.board(self.insp)[0])


class CapaMissedTests(ApprovalSetup):
    """`capa_close_hours`: nobody sent the corrective action in time → the report closes with its items as they
    are, counts as approved, and is counted against the branch manager."""

    def setUp(self):
        super().setUp()
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get("quality")
        pol.working_days = False
        pol.capa_close_hours = 48
        pol.save()
        self.save_visit()
        self.e = self.visit()
        self.approve(self.e)
        self.e.refresh_from_db()

    def ago(self, hours, field="approved_at"):
        from .. import workflow
        Evaluation.objects.filter(pk=self.e.pk).update(**{field: timezone.now() - datetime.timedelta(hours=hours)})
        workflow.sweep()
        self.e.refresh_from_db()

    def test_closes_after_the_last_deadline(self):
        before = list(self.e.lines.values_list("item_id", "rating"))
        self.ago(30)
        self.assertEqual(self.e.status, "capa")            # past the 24 h, not yet the 48
        self.ago(49)
        self.assertEqual(self.e.status, "closed")
        self.assertTrue(self.e.capa_missed)
        self.assertEqual(self.e.status_label, "اتقفلت من غير إجراء تصحيحي")
        self.assertIsNone(self.e.capa_submitted_at)
        self.assertEqual(list(self.e.lines.values_list("item_id", "rating")), before)   # items as they are
        self.assertTrue(any("اتسجلت على مدير الفرع" in t for t in self.notes(self.bm)))
        self.assertTrue(any("اتسجلت على مدير الفرع" in t for t in self.notes(self.ops)))
        self.assertTrue(any(d.get("new") == "capa_missed" for c in self.e.changes.all() for d in c.details))
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("detail", args=[self.e.pk])), "من غير إجراء تصحيحي")

    def test_off_by_default(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.objects.filter(kind="quality").update(capa_close_hours=0)
        self.ago(500)
        self.assertEqual(self.e.status, "capa")
        self.assertFalse(self.e.capa_missed)

    def test_a_rejected_action_counts_from_the_rejection(self):
        self.write_capa(self.e)
        self.client.force_login(self.qm)
        a = self.e.actions.get()
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": "x"})
        self.ago(100)                                       # long since the approval …
        self.assertEqual(self.e.status, "capa_returned")    # … but the clock restarted at the rejection
        # written before the rejection, and not touched since
        self.e.actions.update(updated_at=timezone.now() - datetime.timedelta(hours=60))
        self.ago(49, "stage_at")
        self.assertEqual(self.e.status, "closed")
        self.assertTrue(self.e.capa_missed)

    def test_on_the_board_against_the_branch_manager(self):
        self.ago(49)
        self.client.force_login(self.qm)
        r = self.client.get(reverse("approvals") + "?period=30")
        row = r.context["board"]["branches"][0]
        self.assertEqual((row["total"], row["missed"], row["open_late"], row["on_time"], row["pct"]), (1, 1, 0, 0, 0))
        self.assertEqual(r.context["board"]["managers"][0]["missed"], 1)
        self.assertContains(r, "اتقفلت من غيره")

    def test_the_branch_manager_is_warned_on_the_form(self):
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("capa", args=[self.e.pk])), "والناقص هيتقفل من غير إجراء")

    def test_settings_must_be_longer_than_the_capa_step(self):
        from ..approval import PolicyForm
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get("quality")
        data = {k: getattr(pol, k) for k in PolicyForm(instance=pol).fields}
        data.update(capa_hours=24, capa_close_hours=12)
        self.assertIn("capa_close_hours", PolicyForm(data, instance=pol).errors)
        data.update(capa_close_hours="")
        self.assertNotIn("capa_close_hours", PolicyForm(data, instance=pol).errors)
