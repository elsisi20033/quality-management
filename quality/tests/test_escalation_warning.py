"""«إعدادات الاعتماد» warns about an escalation step that can't be sent because the report closes by itself first."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import workflow
from ..models import ApprovalPolicy, Evaluation
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after the tests)

WARNING = "مش هيلحق يتبعت"


class EscalationWarningTests(ApprovalSetup):

    def setUp(self):
        super().setUp()
        self.set_policy(24, [24, 48])

    def set_policy(self, close, hours):
        ApprovalPolicy.objects.filter(kind="quality").delete()
        pol = ApprovalPolicy.get("quality")
        pol.working_days, pol.capa_hours, pol.capa_close_hours = False, 12, close
        pol.escalations = [{"hours": h, "to": ["sector"]} for h in hours]
        pol.save()

    def late(self):
        return [st["hours"] for st in ApprovalPolicy.get("quality").steps_after_close()]

    def page(self):
        self.client.force_login(self.qm)
        return self.client.get(reverse("approval_settings"))

    def save(self, first_step):
        """Sends the settings form with one escalation step."""
        self.client.force_login(self.qm)
        data = {f: getattr(ApprovalPolicy(), f) for f in ApprovalPolicy.HOURS}
        data.update({"enabled": "on", "visit_approval": "on", "capa": "on", "capa_review": "on", "sector_rejects": 2,
                     "capa_hours": 12, "capa_close_hours": 24, "routing": "1",
                     "esc_hours_0": str(first_step), "esc_to_0": ["ops"]})
        r = self.client.post(reverse("approval_settings"), data, follow=True)
        self.assertEqual([st["hours"] for st in ApprovalPolicy.get("quality").steps()], [first_step])   # saved
        return [str(m) for m in r.context["messages"]]

    def test_which_steps_come_too_late(self):
        self.assertEqual(self.late(), [24, 48])   # at the same hour, the closing wins
        self.set_policy(24, [8, 16, 30])
        self.assertEqual(self.late(), [30])
        self.set_policy(0, [24, 48])   # never closes by itself
        self.assertEqual(self.late(), [])

    def test_the_page_warns(self):
        self.assertContains(self.page(), WARNING)
        self.set_policy(24, [8, 16])
        self.assertNotContains(self.page(), WARNING)

    def test_saving_warns_but_saves(self):
        self.assertTrue(any(WARNING in m for m in self.save(24)))
        self.assertFalse(any(WARNING in m for m in self.save(8)))

    def told_after(self, hours):
        """Whether the sector manager got an escalation of a visit approved `hours` ago with no corrective action."""
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.sector.notifications.all().delete()
        Evaluation.objects.filter(pk=e.pk).update(approved_at=timezone.now() - datetime.timedelta(hours=hours))
        workflow.sweep()
        return any("تصعيد" in t for t in self.notes(self.sector))

    def test_the_warning_is_true(self):
        self.assertFalse(self.told_after(25))

    def test_an_earlier_step_is_sent(self):
        self.set_policy(24, [8])
        self.assertTrue(self.told_after(9))
