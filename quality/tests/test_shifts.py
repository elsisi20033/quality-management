"""Shifts, location tracking and where a report was saved."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Item,
    Profile,
)
from .helpers import ApprovalSetup, legacy, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ShiftTrackingTests(TestCase):
    """Shifts, locations during a shift, where a report was saved, and the team map."""

    HERE = {"geo_lat": "30.044400", "geo_lng": "31.235700", "geo_acc": "20"}
    FAR = {"geo_lat": "30.100000", "geo_lng": "31.300000", "geo_acc": "20"}   # ~8.6 km away

    def setUp(self):
        Item.objects.filter(kind="maintenance").delete()
        self.branch = Branch.objects.create(name="الفرع", latitude=Decimal("30.044420"), longitude=Decimal("31.235712"))
        self.item = make_item("بند", 2)
        self.sup = User.objects.create_user("sup", password="x", first_name="سامي")
        Profile.objects.create(user=self.sup, role="inspector", all_branches=True)
        self.boss = User.objects.create_user("qm", password="x", first_name="منى")
        Profile.objects.create(user=self.boss, role="quality_manager")
        self.client.force_login(self.sup)

    def evaluate(self, **geo):
        return self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-12-01",
                                                   f"item_{self.item.pk}": "2", **geo})

    def test_distance(self):
        from ..tracking import distance_m
        self.assertAlmostEqual(distance_m(30.0444, 31.2357, 30.1, 31.3), 8640, delta=150)

    def test_start_ping_end(self):
        from ..models import LocationPing, Shift
        r = self.client.post(reverse("shift_start"), {**self.HERE, "next": "/evaluations/"})
        self.assertRedirects(r, "/evaluations/", fetch_redirect_response=False)
        shift = Shift.objects.get(user=self.sup, ended_at__isnull=True)
        start = LocationPing.objects.get(source="start")
        self.assertTrue(start.inside)
        self.assertEqual(start.branch, self.branch)
        self.assertContains(self.client.get(reverse("list")), "إنهاء الشيفت")
        # a ping right after the start is skipped (several tabs); a later one is stored
        later = str(int((timezone.now() + datetime.timedelta(minutes=3)).timestamp() * 1000))
        r = self.client.post(reverse("shift_ping"), {**self.FAR, "geo_at": later})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["inside"])   # not stored: answers with the last stored place (the start)
        self.assertEqual(LocationPing.objects.filter(source="beat").count(), 0)   # geo_at in the future → now
        Shift.objects.filter(pk=shift.pk).update(started_at=timezone.now() - datetime.timedelta(hours=1))
        LocationPing.objects.update(at=timezone.now() - datetime.timedelta(hours=1))
        r = self.client.post(reverse("shift_ping"), self.FAR)
        self.assertFalse(r.json()["inside"])
        self.assertEqual(LocationPing.objects.filter(source="beat").count(), 1)
        self.client.post(reverse("shift_end"), self.HERE)
        shift.refresh_from_db()
        self.assertIsNotNone(shift.ended_at)
        self.assertEqual(self.client.post(reverse("shift_ping"), self.HERE).status_code, 409)

    def test_one_open_shift_and_needs_evaluate(self):
        from ..models import Shift
        self.client.post(reverse("shift_start"), self.HERE)
        self.client.post(reverse("shift_start"), self.HERE)
        self.assertEqual(Shift.objects.filter(user=self.sup).count(), 1)
        viewer = User.objects.create_user("v", password="x")
        Profile.objects.create(user=viewer, role="viewer")
        self.client.force_login(viewer)
        self.assertEqual(self.client.post(reverse("shift_start"), self.HERE).status_code, 403)
        self.assertNotContains(self.client.get(reverse("list")), "ابدأ الشيفت")

    def test_start_without_location(self):
        from ..models import LocationPing, Shift
        r = self.client.post(reverse("shift_start"), {"geo_error": "denied"}, follow=True)
        self.assertTrue(Shift.objects.filter(user=self.sup, ended_at__isnull=True).exists())
        self.assertFalse(LocationPing.objects.exists())
        self.assertContains(r, "إذن الموقع")

    def test_long_shift_closes_itself(self):
        from ..models import Shift
        from ..tracking import open_shift
        Shift.objects.create(user=self.sup, started_at=timezone.now() - datetime.timedelta(hours=20))
        self.assertIsNone(open_shift(self.sup))
        self.assertTrue(Shift.objects.get(user=self.sup).ended_auto)

    def test_report_saved_in_branch(self):
        from ..models import Notification
        self.evaluate(**self.HERE)
        e = Evaluation.objects.get()
        self.assertLess(e.geo_distance_m, 50)
        self.assertFalse(Notification.objects.filter(user=self.boss, text__contains="على بعد").exists())
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "اتحفظ وهو في الفرع")

    def test_report_saved_far_away_tells_the_manager(self):
        from ..models import Notification
        self.evaluate(**self.FAR)
        e = Evaluation.objects.get()
        self.assertGreater(e.geo_distance_m, 8000)
        # (the quality manager is also told the visit waits for approval)
        n = Notification.objects.get(user=self.boss, text__contains="على بعد")
        self.assertIn("على بعد", n.text)
        self.evaluate(**self.FAR)   # saved again from the same place: not told twice
        self.assertEqual(Notification.objects.filter(user=self.boss, text__contains="على بعد").count(), 1)
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "من الفرع")

    def test_report_without_location(self):
        self.evaluate()
        e = Evaluation.objects.get()
        self.assertIsNone(e.geo_lat)
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "من غير موقع")

    def test_place_needs_the_geo_permission(self):
        """Where a report was saved shows only to the system admin, the quality manager and whoever is given «geo»."""
        from ..api import data_evaluation
        from ..models import Notification
        from ..permissions import allowed_branches, can
        self.evaluate(**self.FAR)
        e = Evaluation.objects.get()
        admin = User.objects.create_user("adm", password="x")
        Profile.objects.create(user=admin, role="admin")
        self.assertTrue(can(admin, "geo.view") and can(self.boss, "geo.view"))
        self.assertFalse(can(self.sup, "geo.view"))
        self.assertNotContains(self.client.get(reverse("detail", args=[e.pk])), "من الفرع")   # the supervisor
        self.assertIsNone(data_evaluation(allowed_branches(self.sup), e.pk, lambda p: p.pk, user=self.sup)["place"])
        self.assertEqual(data_evaluation(allowed_branches(self.boss), e.pk, lambda p: p.pk, user=self.boss)["place"]["status"],
                         "outside")
        self.assertEqual(data_evaluation(allowed_branches(admin), e.pk, lambda p: p.pk)["place"]["status"], "outside")
        # given one by one to a supervisor
        self.sup.profile.caps = legacy(["evaluate", "shift", "geo"])
        self.sup.profile.save()
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "من الفرع")
        # a manager without it is not told; the quality manager / admin are instead
        self.sup.profile.caps = legacy(["evaluate", "shift"])
        self.sup.profile.save()
        self.boss.profile.caps = legacy(["evaluate", "view_all"])
        self.boss.profile.save()
        Notification.objects.all().delete()
        Evaluation.objects.filter(pk=e.pk).update(geo_lat=None, geo_distance_m=None)
        self.evaluate(**self.FAR)
        self.assertFalse(Notification.objects.filter(user=self.boss, text__contains="على بعد").exists())
        self.assertTrue(Notification.objects.filter(user=admin, text__contains="على بعد").exists())

    def test_offline_upload_keeps_phone_time(self):
        from ..models import LocationPing
        taken = timezone.now() - datetime.timedelta(hours=3)
        self.evaluate(**self.HERE, geo_at=str(int(taken.timestamp() * 1000)))
        self.assertAlmostEqual(Evaluation.objects.get().geo_at.timestamp(), taken.timestamp(), delta=1)
        self.assertEqual(LocationPing.objects.get().source, "evaluation")

    def test_bad_coordinates_ignored(self):
        from ..tracking import parse_point
        self.assertIsNone(parse_point({"geo_lat": "200", "geo_lng": "31"}))
        self.assertIsNone(parse_point({"geo_lat": "abc", "geo_lng": "31"}))
        self.assertIsNone(parse_point({"geo_lat": "0", "geo_lng": "0"}))
        self.assertIsNone(parse_point({}))

    def test_map_for_managers_only(self):
        self.client.post(reverse("shift_start"), self.HERE)
        self.assertEqual(self.client.get(reverse("live_map")).status_code, 403)
        self.assertEqual(self.client.get(reverse("live_data")).status_code, 403)
        self.client.force_login(self.boss)
        self.assertEqual(self.client.get(reverse("live_map")).status_code, 200)
        data = self.client.get(reverse("live_data")).json()
        self.assertEqual([p["name"] for p in data["people"]], ["سامي"])
        p = data["people"][0]
        self.assertTrue(p["on_shift"])
        self.assertTrue(p["last"]["inside"])
        self.assertEqual(p["visits"][0]["branch"], "الفرع")
        self.assertEqual(data["branches"][0]["name"], "الفرع")

    def test_old_locations_deleted(self):
        from ..models import LocationPing
        from ..tracking import purge_old
        LocationPing.objects.create(user=self.sup, lat=30, lng=31, at=timezone.now() - datetime.timedelta(days=400))
        LocationPing.objects.create(user=self.sup, lat=30, lng=31)
        purge_old(today=datetime.date(1999, 1, 1))
        self.assertEqual(LocationPing.objects.count(), 1)

    def test_branch_location_from_setup(self):
        from ..views import _parse_place
        self.assertEqual(_parse_place("30.0444, 31.2357", "200"),
                         {"radius_m": 200, "latitude": Decimal("30.044400"), "longitude": Decimal("31.235700")})
        self.assertEqual(_parse_place("https://www.google.com/maps/@30.0444,31.2357,17z", "")["longitude"],
                         Decimal("31.235700"))
        self.assertEqual(_parse_place("", "")["latitude"], None)
        self.assertEqual(_parse_place("مش موقع", ""), "bad")
        admin = User.objects.create_superuser("root", "", "x")
        self.client.force_login(admin)
        self.client.post(reverse("setup"), {"kind": "branch_edit", "id": self.branch.pk, "name": "الفرع",
                                            "location": "29.9, 31.1", "radius": "250"})
        self.branch.refresh_from_db()
        self.assertEqual((self.branch.latitude, self.branch.radius_m), (Decimal("29.900000"), 250))


class ShiftPermissionTests(TestCase):
    """The shift bar is a per-user permission: supervisors by default, never automatic for a system admin."""

    def make(self, username, role, caps=None):
        u = User.objects.create_user(username, password="x")
        Profile.objects.create(user=u, role=role, all_branches=True, caps=caps)
        return u

    def test_defaults(self):
        from ..permissions import can
        self.assertTrue(can(self.make("i", "inspector"), "shift"))
        self.assertFalse(can(self.make("q", "quality_manager"), "shift"))
        self.assertFalse(can(User.objects.create_superuser("root", "", "x"), "shift"))
        self.assertFalse(can(self.make("c", "inspector", caps=legacy(["evaluate"])), "shift"))
        self.assertTrue(can(self.make("m", "branch_manager", caps=["shift"]), "shift"))

    def test_bar_follows_the_permission(self):
        u = self.make("q", "quality_manager")
        self.client.force_login(u)
        self.assertNotContains(self.client.get(reverse("list")), "ابدأ الشيفت")
        self.assertEqual(self.client.post(reverse("shift_start")).status_code, 403)
        u.profile.caps = legacy(["evaluate", "view_all", "shift"])
        u.profile.save()
        self.assertContains(self.client.get(reverse("list")), "ابدأ الشيفت")

    def test_ticked_on_the_user_page(self):
        admin = User.objects.create_superuser("root", "", "x")
        self.client.force_login(admin)
        page = self.client.get(reverse("user_new"))
        self.assertContains(page, "شريط الشيفت")
        u = self.make("q", "quality_manager")
        self.client.post(reverse("user_edit", args=[u.pk]), {
            "full_name": "منى", "username": "q", "role": "quality_manager", "caps_sent": "1",
            "caps": legacy(["evaluate", "view_all", "settings", "delete_eval", "audit", "change_date", "shift"])})
        u.profile.refresh_from_db()
        self.assertIn("shift", u.profile.caps)


class VisitPlaceTests(ApprovalSetup):
    """Where the phone was when the form was opened and when it was saved; no location → why, and the approver
    is warned."""

    def setUp(self):
        super().setUp()
        self.branch.latitude, self.branch.longitude = Decimal("31.040000"), Decimal("31.380000")
        self.branch.save()
        self.ms = int(timezone.now().timestamp() * 1000)

    def geo(self, lat, mins_ago, prefix="geo_"):
        return {prefix + "lat": str(lat), prefix + "lng": "31.380000", prefix + "acc": "10",
                prefix + "at": str(self.ms - mins_ago * 60000)}

    def test_start_and_save_both_kept(self):
        self.save_visit(**self.geo(31.040000, 25, "geo_start_"), **self.geo(31.040100, 0))
        e = self.visit()
        self.assertEqual(e.start_distance_m, 0)
        self.assertIsNotNone(e.start_at)
        from ..tracking import evaluation_place
        place = evaluation_place(e)
        self.assertEqual(place["start"]["status"], "inside")
        self.assertEqual(place["minutes"], 25)
        # saved again later from somewhere else: the start stays the first one
        self.save_visit(**self.geo(31.100000, 5, "geo_start_"), **self.geo(31.040100, 0))
        e.refresh_from_db()
        self.assertEqual(e.start_distance_m, 0)
        self.client.force_login(self.qm)
        html = self.client.get(reverse("detail", args=[e.pk])).content.decode()
        self.assertIn("اتفتح وهو في الفرع", html)
        self.assertIn("دقيقة", html)

    def test_no_location_reason_and_warning(self):
        self.save_visit(geo_error="denied")
        e = self.visit()
        self.assertEqual(e.geo_error, "denied")
        self.assertEqual(e.status, "pending")
        self.client.force_login(self.qm)
        html = self.client.get(reverse("detail", args=[e.pk])).content.decode()
        self.assertIn("اتحفظت من غير موقع", html)
        self.assertIn("إذن الموقع مقفول", html)
        self.assertContains(self.client.get(reverse("approvals")), "من غير موقع")
        # a later save with a location clears it
        self.save_visit(**self.geo(31.040000, 0))
        e.refresh_from_db()
        self.assertEqual(e.geo_error, "")

    def test_form_has_the_help_and_start_fields(self):
        self.client.force_login(self.insp)
        html = self.client.get(reverse("entry") + f"?branch={self.branch.pk}").content.decode()
        self.assertIn('id="geoHelp"', html)
        self.assertIn('name="geo_start_lat"', html)


class GeoHelpReportsTests(ApprovalSetup):
    """The «no location» help shows on the quality and maintenance forms only."""

    def test_only_quality_and_maintenance(self):
        admin = self.user("adm", "admin", [self.branch])
        for kind in ("maintenance", "visit"):
            Item.objects.filter(pk=make_item(f"بند {kind}", "10", "عام", 9).pk).update(kind=kind)
        self.client.force_login(admin)
        url = reverse("entry") + f"?branch={self.branch.pk}"
        for report, shown in (("quality", True), ("maintenance", True), ("visit", False)):
            r = self.client.get(url + f"&report={report}")
            self.assertEqual(r.context["report"], report)
            self.assertEqual('id="geoHelp"' in r.content.decode(), shown, report)

    def test_hidden_box_stays_hidden(self):
        # the box has display:grid, which beats the `hidden` attribute unless the CSS says otherwise: without this
        # rule it showed (empty) even when the phone gave its location
        from pathlib import Path
        static = Path(__file__).resolve().parent.parent / "static" / "quality"
        css = "".join((static / name).read_text(encoding="utf-8") for name in ("base.css", "pages.css", "features.css"))
        self.assertIn(".geo-help[hidden]{display:none}", css)
