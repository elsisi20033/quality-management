"""«كتبت ومابعتش»: the reminder to a branch manager who wrote in the corrective action and never sent it
(workflow/unsent.py), and the line on the page that says so."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import workflow
from ..models import CorrectiveAction, Evaluation
from .test_capa_ready_items import _TwoItems
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class UnsentTests(_TwoItems):

    def wait(self, hours):
        """`hours` pass since the approval and since the last thing written."""
        ago = datetime.timedelta(hours=hours)
        Evaluation.objects.filter(pk=self.e.pk).update(stage_at=timezone.now() - ago - datetime.timedelta(hours=1))
        CorrectiveAction.objects.filter(evaluation=self.e, updated_at__isnull=False).update(
            updated_at=timezone.now() - ago)
        workflow.sweep()

    def told(self):
        return [t for t in self.notes(self.bm) if "مابعتش" in t]

    def test_told_once_after_the_hours_of_the_setting(self):
        self.send(self.first, action="save")
        self.wait(1)
        self.assertEqual(self.told(), [])
        self.wait(3)
        self.assertEqual(len(self.told()), 1)
        self.assertIn("1 جاهز للإرسال", self.told()[0])
        workflow.sweep()
        self.assertEqual(len(self.told()), 1)

    def test_nothing_written_or_all_sent_no_reminder(self):
        self.wait(3)
        self.send(self.first)
        self.wait(3)
        self.assertEqual(self.told(), [])

    def test_the_setting_changes_it(self):
        self.set_policy(capa_unsent_hours=0)
        self.send(self.first, action="save")
        self.wait(5)
        self.assertEqual(self.told(), [])
        self.set_policy(capa_unsent_hours=4)
        workflow.sweep()
        self.assertEqual(len(self.told()), 1)

    def test_the_page_says_what_is_ready_and_not_sent(self):
        self.assertRegex(self.page(self.bm).content.decode(), r'data-unsent="ready" hidden')
        self.send(self.first, action="save")
        page = self.page(self.bm)
        self.assertNotRegex(page.content.decode(), r'data-unsent="ready" hidden')
        self.assertContains(page, "بند جاهز ولسه مااتبعتش")

    def test_on_the_settings_page(self):
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("approval_settings")), 'name="capa_unsent_hours"')
