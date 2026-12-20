"""«يرفض الاعتراض»: someone with the report's box (the operations manager) rejects the branch manager's objection
to a rating — the item was rated right — and the item goes back to the branch manager for its corrective action."""
from django.test import TestCase
from django.urls import reverse

from ..models import Role
from ..permissions import forget_roles
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from . import test_capa   # the module, so its tests don't run twice from here


class CounterTests(TestCase):
    setUp = test_capa.CapaDisputeTests.setUp
    user = test_capa.CapaDisputeTests.user
    save_visit = test_capa.CapaDisputeTests.save_visit
    notes = test_capa.CapaDisputeTests.notes
    visit = test_capa.CapaDisputeTests.visit
    approve = test_capa.CapaDisputeTests.approve
    write_capa = test_capa.CapaDisputeTests.write_capa
    approved = test_capa.CapaDisputeTests.approved
    dispute = test_capa.CapaDisputeTests.dispute

    def give_counter(self):
        role = Role.objects.get(code="ops")
        role.caps = list(role.caps) + ["report.quality.counter"]
        role.save()
        forget_roles()

    def disputed(self):
        e = self.approved()
        self.dispute(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        return e

    def counter(self, e, why="البند سليم والصورة واضحة"):
        a = e.actions.get()
        self.client.force_login(self.ops)
        return self.client.post(reverse("capa", args=[e.pk]), {
            "action": "counter", f"counter_{a.pk}": "1", f"counter_why_{a.pk}": why})

    def test_box_in_the_permission_table(self):
        from ..permissions import REPORT_ACTIONS, all_caps
        self.assertIn("counter", REPORT_ACTIONS)
        self.assertIn("report.quality.counter", all_caps())

    def test_operations_rejects_the_objection(self):
        self.give_counter()
        e = self.disputed()
        self.client.force_login(self.ops)
        self.assertContains(self.client.get(reverse("capa", args=[e.pk])), "أرفض الاعتراض")
        self.counter(e)
        e.refresh_from_db()
        a = e.actions.get()
        self.assertEqual((a.dispute, a.countered_by, a.dispute_reply), ("rejected", self.ops, "البند سليم والصورة واضحة"))
        self.assertEqual((e.status, e.capa_rejects, a.review), ("capa_returned", 0, "rejected"))
        self.assertTrue(any("التشغيل رفض اعتراضك" in t for t in self.notes(self.bm)))
        self.assertTrue(any("التشغيل رفض اعتراض مدير الفرع" in t for t in self.notes(self.insp)))
        # the branch manager writes the action now, and it goes to the reviewer as usual
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("capa", args=[e.pk])), "اترفض من التشغيل")

    def test_reason_required(self):
        self.give_counter()
        e = self.disputed()
        self.counter(e, why="")
        e.refresh_from_db()
        self.assertEqual((e.status, e.actions.get().dispute), ("capa_review", "open"))

    def test_without_the_box(self):
        e = self.disputed()
        self.client.force_login(self.ops)
        self.assertNotContains(self.client.get(reverse("capa", args=[e.pk])), "أرفض الاعتراض")
        self.assertEqual(self.counter(e).status_code, 403)
        self.assertEqual(e.actions.get().dispute, "open")
