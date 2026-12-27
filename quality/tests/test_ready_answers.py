"""«الإجراء بصورة ودوسة»: which whole answers are offered for an item of the corrective action (accepted ones only, the
most accepted first), which are left out, when the boxes start open, and the settings that change it."""
import datetime
import re

from django.urls import reverse

from .. import general, workflow
from ..models import ApprovalPolicy, Branch, CauseType, CorrectiveAction, Evaluation, EvaluationLine, GeneralSettings
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

DAILY = ("مفيش جدول تنظيف", "الثلاجة اتنضفت", "جدول تنظيف يومي موقّع")
WEEKLY = ("العامل مش متدرب", "اتنضفت قدامه", "تدريب كل أسبوع")


class ReadyAnswersTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="الشاطئ")

    def written(self, texts, days, branch=None, review="accepted", **values):
        """An earlier closed visit (`days` before today's one) where item a had this corrective action."""
        e = Evaluation.objects.create(branch=branch or self.other, date=self.date - datetime.timedelta(days=days),
                                      status="closed", capa_submitted_at=datetime.datetime.now(datetime.UTC))
        line = EvaluationLine.objects.create(evaluation=e, item=self.a, item_name=self.a.name, max_score=10, rating=0,
                                             problem=True)
        return CorrectiveAction.objects.create(evaluation=e, line=line, answer="action", review=review,
                                               **dict(zip(workflow.SUGGEST_FIELDS, texts, strict=True)), **values)

    def page(self):
        """The corrective action page of today's visit, as the branch manager opens it."""
        if not Evaluation.objects.filter(date=self.date).exists():
            self.save_visit()
            self.approve(self.visit())
        self.client.force_login(self.bm)
        return self.client.get(reverse("capa", args=[self.visit().pk]))

    def offered(self):
        """[(the preventive action, how many times it was accepted)] offered for item a."""
        return [(w["preventive"], w["times"]) for w in self.page().context["rows"][0]["answers"]]

    def settings(self, **values):
        row = GeneralSettings.get()
        for name, value in values.items():
            setattr(row, name, value)
        row.save()
        self.addCleanup(general.forget)

    def test_the_most_accepted_first(self):
        for days in (30, 20, 10):
            self.written(DAILY if days < 30 else [f"  {t} " for t in DAILY], days)   # the same words, spaced otherwise
        self.written(WEEKLY, 5)
        self.written(("سبب", "اتعمل", "مرفوض قبل كده"), 4, review="rejected")
        self.written(("سبب", "اتعمل", "لسه مسودة"), 3, review="")
        self.written(("سبب", "اتعمل", ""), 2)   # not a whole answer
        self.assertEqual(self.offered(), [(DAILY[2], 3), (WEEKLY[2], 1)])
        html = self.page().content.decode()
        self.assertIn('اتقبلت <bdi class="num">3</bdi> مرات', html)
        self.assertIn("اتقبلت مرة<", html)
        self.assertNotIn("مرفوض قبل كده", html)
        self.assertNotIn("لسه مسودة", html)

    def test_what_did_not_work_here_is_not_offered(self):
        """The page refuses the preventive action of last time (and those of a problem that keeps coming back)."""
        self.written(DAILY, 40)
        self.written(WEEKLY, 41)
        self.written(DAILY, 9, branch=self.branch)
        self.assertEqual(self.offered(), [(WEEKLY[2], 1)])
        ApprovalPolicy.objects.filter(kind="quality").update(root_after=2)
        self.written(WEEKLY, 12, branch=self.branch)
        self.assertEqual(self.offered(), [])

    def test_how_many_are_offered_is_a_setting(self):
        self.written(DAILY, 10)
        self.written(WEEKLY, 5)
        self.settings(capa_suggestions=1)
        self.assertEqual(self.offered(), [(WEEKLY[2], 1)])
        self.settings(capa_suggestions=0)
        self.assertEqual(self.offered(), [])

    def test_the_boxes_open_only_when_needed(self):
        self.assertTrue(self.page().context["rows"][0]["write_open"])   # nothing to pick from
        self.written(DAILY, 10)
        action = self.visit().actions.get()
        for texts, review, is_open in (({}, "", False), ({"cause": "كتبت السبب بس"}, "", True),
                                       (dict(zip(workflow.SUGGEST_FIELDS, DAILY, strict=True)), "", False),
                                       ({}, "rejected", True)):
            CorrectiveAction.objects.filter(pk=action.pk).update(
                **{"cause": "", "immediate": "", "preventive": "", **texts}, review=review)
            self.assertEqual(self.page().context["rows"][0]["write_open"], is_open, (texts, review))

    def test_an_item_nobody_touched_stays_untouched(self):
        """The page starts on «إجراء تصحيحي» without picking it, so saving the others doesn't mark this one as begun."""
        html = self.page().content.decode()
        action = self.visit().actions.get()
        picked = re.search(rf'name="answer_{action.pk}" value="action" ?(checked)?', html)
        self.assertIsNone(picked.group(1))
        self.client.post(reverse("capa", args=[self.visit().pk]), {"action": "save", f"cause_{action.pk}": ""})
        self.assertEqual(self.page().context["rows"][0]["state"], "todo")

    def test_the_photos_before_and_after(self):
        html = self.page().content.decode()
        photo = self.visit().lines.get(item=self.a).photos.get().image.url
        self.assertIn(f'<a href="{photo}"><img src="{photo}?small=1" alt="قبل التصحيح: نظافة الثلاجة"', html)
        self.assertEqual(html.count(photo), 2)   # once, beside the one after: not in the problem's text too

    def test_the_answer_brings_its_cause_type(self):
        kind = CauseType.objects.create(name="العمالة")
        self.written(DAILY, 10, cause_type=kind)
        page = self.page()
        self.assertContains(page, f'data-type="{kind.pk}"')
        self.assertContains(page, f'name="cause_type_{self.visit().actions.get().pk}"')

    def test_switched_off_the_boxes_are_back(self):
        self.written(DAILY, 10)
        self.assertContains(self.page(), "capa-whole")
        self.settings(easy_answers=False)
        page = self.page()
        self.assertNotContains(page, "capa-whole")
        self.assertNotContains(page, "capa-answers.js")
        self.assertContains(page, f'class="tip">{DAILY[0]}<')
        self.assertContains(page, "٤. صورة بعد التصحيح")
