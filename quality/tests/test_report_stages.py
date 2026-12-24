"""The stages bar on a report's page: what each stage looks like in every status, and that a stage switched off in
«إعدادات الاعتماد» isn't shown."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import workflow
from ..approval import stages
from ..models import ApprovalPolicy, Evaluation, EvaluationLine
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ReportStagesTests(ApprovalSetup):
    def set_policy(self, **values):
        workflow.policy("quality")   # makes the row if there is none yet
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def bar(self):
        """[(name, state)] of the visit's stages now."""
        e = self.visit()
        return [(s["name"], s["state"]) for s in stages(e, list(e.actions.all()))]

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("detail", args=[self.visit().pk]))

    def test_the_whole_cycle(self):
        self.save_visit(ra=0)
        self.assertEqual(self.bar(), [("اتبعت", "done"), ("الاعتماد", "wait"), ("الإجراء", "next"),
                                      ("المراجعة والقفل", "next")])
        self.approve(self.visit())
        self.assertEqual([s for _, s in self.bar()], ["done", "done", "todo", "next"])
        self.write_capa(self.visit())
        self.assertEqual([s for _, s in self.bar()], ["done", "done", "done", "wait"])
        workflow.reject_capa(self.visit(), self.qm, {a.pk: "مش واضح" for a in self.visit().actions.all()})
        self.assertEqual([s for _, s in self.bar()], ["done", "done", "back", "next"])
        self.write_capa(self.visit(), preventive="مراجعة كل وردية من المدير")
        workflow.accept_capa(self.visit(), self.qm)
        self.assertEqual(self.bar(), [("اتبعت", "done"), ("الاعتماد", "done"), ("الإجراء", "done"),
                                      ("المراجعة والقفل", "done")])
        self.assertContains(self.page(self.qm), "خلص في")

    def test_a_rejected_visit_goes_back(self):
        self.save_visit(ra=0)
        workflow.reject_visit(self.visit(), self.qm, "صورة ناقصة")
        self.assertEqual([s for _, s in self.bar()], ["done", "back", "next", "next"])
        page = self.page(self.insp)
        self.assertContains(page, "رجع للتعديل")
        self.assertContains(page, "صورة ناقصة")

    def test_a_visit_without_problems_has_no_action(self):
        self.save_visit(ra=2)
        self.assertEqual(self.bar(), [("اتبعت", "done"), ("الاعتماد", "wait"), ("القفل", "next")])
        self.approve(self.visit())
        self.assertEqual(self.bar(), [("اتبعت", "done"), ("الاعتماد", "done"), ("القفل", "done")])

    def test_stages_follow_the_settings(self):
        self.save_visit(ra=0)
        self.set_policy(ops_review=True, capa_review=False)
        self.assertEqual([n for n, _ in self.bar()], ["اتبعت", "الاعتماد", "الإجراء", "التشغيل", "القفل"])
        self.set_policy(capa=False)
        self.assertEqual([n for n, _ in self.bar()], ["اتبعت", "الاعتماد", "القفل"])

    def test_visit_approval_switched_off(self):
        self.set_policy(visit_approval=False)
        self.save_visit(ra=0)
        self.assertEqual(self.bar(), [("اتبعت", "done"), ("الإجراء", "todo"), ("المراجعة والقفل", "next")])

    def test_operations_stage_and_its_time(self):
        self.set_policy(ops_review=True)
        self.save_visit(ra=0)
        self.approve(self.visit())
        self.write_capa(self.visit())
        self.assertEqual(self.bar()[3], ("التشغيل", "wait"))
        workflow.ops_decide(self.visit(), self.ops, {})
        e = self.visit()
        ops = stages(e, list(e.actions.all()))[3]
        self.assertEqual((ops["name"], ops["state"]), ("التشغيل", "done"))
        self.assertIsNotNone(ops["at"])
        # switching the step off later doesn't take it out of a report that went through it
        self.set_policy(ops_review=False)
        self.assertEqual(self.bar()[3], ("التشغيل", "done"))

    def test_an_action_never_sent_shows_as_missed(self):
        self.save_visit(ra=0)
        self.approve(self.visit())
        Evaluation.objects.filter(pk=self.visit().pk).update(status="closed", capa_missed=True,
                                                            closed_at=timezone.now())
        self.assertEqual(self.bar()[2:], [("الإجراء", "missed"), ("القفل", "done")])
        self.assertContains(self.page(self.qm), "ماتبعتش")

    def test_an_action_settled_by_a_newer_visit(self):
        self.save_visit(ra=0)
        self.approve(self.visit())
        old = self.visit()
        self.save_visit(ra=2, date=self.date + datetime.timedelta(days=1))
        self.approve(Evaluation.objects.get(date=self.date + datetime.timedelta(days=1)))
        old.refresh_from_db()
        self.assertEqual(old.status, "closed")
        self.assertContains(self.page(self.qm), "قفلته زيارة أحدث")

    def test_buttons_only_for_whoever_may_act(self):
        self.save_visit(ra=0)
        page = self.page(self.qm)
        self.assertContains(page, 'value="approve"')
        self.assertContains(page, 'id="rejectBtn"')
        self.assertContains(page, 'aria-current="step"', count=1)
        page = self.page(self.insp)
        self.assertNotContains(page, 'value="approve"')
        self.assertNotContains(page, 'id="rejectBtn"')

    def test_no_bar_for_a_report_outside_the_cycle(self):
        self.set_policy(enabled=False)
        self.save_visit(ra=0)
        self.assertTrue(EvaluationLine.objects.exists())
        self.assertNotContains(self.page(self.qm), 'class="stages"')
