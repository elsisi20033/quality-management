"""Who sees what in lists, counts and alerts, and what is refused when a report is saved or deleted."""
import datetime
import json

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .. import tracking
from ..builder import saved
from ..claims.common import may_confirm
from ..models import (
    Branch, Claim, Evaluation, LocationPing, SavedReport, SecuritySettings, Shift,
)
from ..permissions import hide_unapproved, unapproved_hidden
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401


class VisibilityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.here = Branch.objects.create(name="هنا")
        self.there = Branch.objects.create(name="هناك")
        self.today = timezone.localdate()

    def user(self, name, *caps, role="viewer", branches=None, **more):
        u = make_user(name, role, caps=list(caps), **more)
        u.profile.branches.set(branches or [self.here])
        return u

    def report(self, by, kind="quality", status="pending", branch=None):
        return Evaluation.objects.create(branch=branch or self.here, date=self.today, created_by=by, kind=kind, status=status)

    def test_unapproved_is_decided_per_report_type(self):
        u = self.user("a", "report.maintenance.view", "report.maintenance.approve", "report.quality.view")
        quality, maintenance = self.report(u), self.report(u, "maintenance")
        self.assertIn("quality", unapproved_hidden(u))
        self.assertNotIn("maintenance", unapproved_hidden(u))
        self.assertEqual(list(hide_unapproved(u, Evaluation.objects.all())), [maintenance])
        self.assertNotIn(quality, hide_unapproved(u, Evaluation.objects.all()))

    def test_shared_report_hides_the_owners_filter(self):
        owner = make_user("owner", "admin")
        SavedReport.objects.create(owner=owner, name="x", source="complaints", everyone=True,
                                   query="data=complaints&run=1&fk=phone&fo=eq&fv=01000000001")
        reader = self.user("reader", "builder.view", "complaint.view")
        self.assertNotIn("01000000001", saved.visible(reader)[0].query)
        self.assertIn("01000000001", saved.visible(owner)[0].query)

    def test_future_report_refused(self):
        u = make_user("boss", "admin")
        self.client.force_login(u)
        self.client.post(reverse("entry"), {"branch": self.here.pk, "date": self.today + datetime.timedelta(days=1)})
        self.assertFalse(Evaluation.objects.exists())

    def test_approved_report_is_not_deleted_by_who_cannot_approve(self):
        u = self.user("d", "report.quality.view", "report.quality.edit", "report.quality.delete")
        e = self.report(u, status="closed")
        self.client.force_login(u)
        self.client.post(reverse("evaluation_delete", args=[e.pk]))
        self.assertEqual(Evaluation.objects.filter(pk=e.pk).exists(), e.locked)

    def test_far_alert_only_to_who_sees_the_branch(self):
        author = self.user("author", "report.quality.edit")
        near = self.user("near", "geo.view")
        far = self.user("far", "geo.view", branches=[self.there])
        told = tracking.place_watchers(author, self.here)
        self.assertIn(near, told)
        self.assertNotIn(far, told)

    def test_opener_from_the_department_does_not_confirm(self):
        from unittest import mock
        worker = self.user("w", "claim.view", "claim.edit")
        claim = Claim(branch=self.here, opened_by=worker, state="fixed")
        with mock.patch("quality.claims.common.may_work", return_value=True):
            self.assertFalse(may_confirm(worker, claim))
        with mock.patch("quality.claims.common.may_work", return_value=False):
            self.assertTrue(may_confirm(worker, claim))


class ShiftPlaceTests(TestCase):
    def setUp(self):
        self.user = make_user("walker", "inspector", caps=["shift"])
        self.client.force_login(self.user)

    def test_no_locations_in_a_past_day(self):
        old = (timezone.now() - datetime.timedelta(days=3)).timestamp() * 1000
        self.client.post(reverse("shift_start"), {"geo_lat": "30.1", "geo_lng": "31.2", "geo_acc": "10", "geo_at": old})
        ping = LocationPing.objects.get()
        self.assertEqual(timezone.localdate(ping.at), timezone.localdate())
        self.assertTrue(Shift.objects.filter(user=self.user, ended_at=None).exists())

    def test_endless_accuracy(self):
        point = tracking.parse_point({"geo_lat": "30.1", "geo_lng": "31.2", "geo_acc": "inf"})
        self.assertIsNone(point["accuracy"])
        json.dumps({"acc": point["accuracy"]}, allow_nan=False)


class RequestTests(TestCase):
    def test_waiting_upload_of_another_account_is_refused(self):
        self.client.force_login(make_user("one", "admin"))
        r = self.client.post(reverse("entry"), {}, HTTP_X_ENTRY_SYNC="1", HTTP_X_SAVED_BY="999999")
        self.assertEqual(r.status_code, 409)

    def test_big_upload_only_after_signing_in(self):
        body = {"username": "x" * (1024 * 1024 + 10)}
        self.assertEqual(self.client.post(reverse("login"), body).status_code, 413)

    def test_a_header_does_not_hide_a_program(self):
        cache.clear()
        s = SecuritySettings.get()
        s.hidden_pages_min, s.bot_guard = 30, True
        s.save()
        self.client.force_login(make_user("bot", "quality_manager"))
        codes = [self.client.get(reverse("notifications"), HTTP_SEC_FETCH_SITE="cross-site").status_code
                 for _ in range(35)]
        self.assertEqual(codes[0], 200)
        self.assertIn(429, codes)
