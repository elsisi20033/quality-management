"""The alerts' settings of the whole app (quality/alerts/): every alert the code sends is listed in its part, the
page with all of them, and switching an alert off / changing its text / its people changes what is sent, in each
part (approval, security, the visit plan, reports)."""
import re
from pathlib import Path

from django.contrib.auth.models import User
from django.urls import reverse

from .. import alerts
from ..models import AlertSetting, ApprovalPolicy, Department, Notification, Profile
from ..workflow import route
from .helpers import ApprovalSetup, LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after)

APP = Path(__file__).resolve().parent.parent   # quality/


class AlertListTests(LoggedIn):
    def test_every_alert_sent_is_listed(self):
        """Each key the code sends («part.code», or a workflow / complaint code) is an alert of its part."""
        sent = set()
        for path in APP.rglob("*.py"):
            if {"tests", "migrations", "alerts"} & set(path.parts[:-1]):   # alerts/: the engine itself
                continue
            src = path.read_text(encoding="utf-8")
            sent |= set(re.findall(r'alerts\.(?:text|who|is_on)\("([a-z_]+\.[a-z_]+)"', src))
            sent |= set(re.findall(r'_alert\("([a-z_]+\.[a-z_]+)"', src))
            if path.parent.name == "workflow":
                sent |= {f"workflow.{c}" for c in re.findall(r'\balert\("([a-z_]+)"', src)}
            if path.parent.name == "complaints":
                sent |= {f"complaints.{c}" for c in re.findall(r'alerts\.send\("([a-z_]+)"', src)}
        self.assertGreater(len(sent), 30)
        for key in sent:
            alerts.alert(key)   # KeyError when it isn't listed

    def test_keys_are_unique_and_defaults_have_their_fields(self):
        keys = [a.key for p in alerts.parts() for a in p["alerts"]]
        self.assertEqual(len(keys), len(set(keys)))
        for p in alerts.parts():
            for a in p["alerts"]:
                used = set(re.findall(r"{([^{}]+)}", a.text))
                self.assertLessEqual(used, {f for f, _ in a.fields}, a.key)

    def test_page_shows_every_part(self):
        r = self.client.get(reverse("alert_settings"))
        for p in alerts.parts():
            self.assertContains(r, p["title"])
        r = self.client.get(reverse("alert_settings") + "?part=security")
        self.assertContains(r, alerts.alert("security.stopped").name)
        self.assertContains(self.client.get(reverse("settings")), reverse("alert_settings"))

    def test_fill_leaves_unknown_fields(self):
        self.assertEqual(alerts.fill("{أ} و {ب}", {"أ": 1}), "1 و {ب}")

    def test_save_off_text_and_reset(self):
        key = "plan.added"
        self.client.post(reverse("alert_save"), {"key": key, "action": "save", "text": "جديد {التقرير}",
                                                 "next": reverse("plan")})
        self.assertEqual(alerts.setting(key)["on"], False)
        self.assertEqual(alerts.text(key, التقرير="س"), "")
        self.client.post(reverse("alert_save"), {"key": key, "action": "save", "on": "1", "text": "جديد {التقرير}"})
        self.assertEqual(alerts.text(key, التقرير="س"), "جديد س")
        self.client.post(reverse("alert_save"), {"key": key, "action": "reset"})
        self.assertFalse(AlertSetting.objects.filter(key=key).exists())

    def test_people_of_a_fixed_alert_cant_be_changed(self):
        self.client.post(reverse("alert_save"), {"key": "plan.added", "action": "save", "on": "1",
                                                 "to": ["role:admin"]})
        self.assertIsNone(alerts.setting("plan.added")["to"])

    def test_unknown_alert_and_outside_link(self):
        self.assertEqual(self.client.post(reverse("alert_save"), {"key": "nope.x"}).status_code, 403)
        r = self.client.post(reverse("alert_save"), {"key": "plan.added", "action": "reset",
                                                     "next": "https://evil.example/"})
        self.assertTrue(r["Location"].startswith("/"))

    def test_security_alerts_only_for_system_admins(self):
        qm = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=qm, role="quality_manager")
        self.client.force_login(qm)
        self.assertEqual(self.client.post(reverse("alert_save"), {"key": "security.stopped", "action": "save"})
                         .status_code, 403)

    def test_security_alert_to_a_job(self):
        from ..auto_use import stop
        qm = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=qm, role="quality_manager")
        victim = User.objects.create_user("v", password="x")
        Profile.objects.create(user=victim, role="inspector")
        alerts.save("security.stopped", True, ["role:quality_manager"], "اتوقف {الاسم}")
        stop(victim, "سبب")
        self.assertEqual(list(qm.notifications.values_list("text", flat=True)), ["اتوقف v"])
        self.assertFalse(Notification.objects.filter(user=self.admin_user).exists())


class WorkflowAlertTests(ApprovalSetup):
    def test_defaults_unchanged(self):
        self.save_visit()
        self.assertTrue(any(t.startswith("زيارة جديدة بانتظار اعتمادك") for t in self.notes(self.qm)))

    def test_switched_off_and_new_text(self):
        alerts.save("workflow.submitted", False, [], "")
        self.save_visit()
        self.assertEqual(self.notes(self.qm), [])
        self.assertEqual(self.visit().status, "pending")   # the cycle goes on, only the alert is off
        alerts.save("workflow.capa_asked", True, [], "صلّح {الزيارة} في {الساعات} ساعة")
        self.approve(self.visit())
        self.assertTrue(any(t.startswith("صلّح ") and t.endswith(" ساعة") for t in self.notes(self.bm)))

    def test_approval_page_shows_its_alerts(self):
        self.client.force_login(User.objects.create_superuser("root", "", "x"))
        r = self.client.get(reverse("approval_settings"))
        self.assertContains(r, alerts.alert("workflow.critical").name)
        self.assertContains(r, "al-workflow-critical")


class WhoIsToldTests(ApprovalSetup):
    """«مين يتبلغ» is in one place: the alert's settings, for all the reports or for one that needs other people."""

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("root", "", "x")
        self.maintenance = ApprovalPolicy.get("maintenance")
        self.maintenance.enabled = True
        self.maintenance.save()

    def save_card(self, code, **data):
        self.client.force_login(self.admin)
        a = alerts.alert(f"workflow.{code}")
        return self.client.post(reverse("alert_save"), {"key": a.key, "action": "save", "on": "1", "text": a.text, **data})

    def routes(self, kind):
        return ApprovalPolicy.objects.get(kind=kind).routes

    def test_the_choice_changes_who_is_told(self):
        self.save_visit()
        self.assertEqual(self.notes(self.ops), [])
        quality = Department.objects.get(name="الجودة")
        self.save_card("approved", to=["sector", f"dept:{quality.pk}"])
        self.approve(self.visit())
        self.assertEqual([t for t in self.notes(self.ops) if "اتعمدت" in t], [])   # not chosen any more
        self.assertTrue(any("اتعمدت" in t for t in self.notes(self.sector)))
        self.assertTrue(any("اتعمدت" in t for t in self.notes(self.insp)))   # everyone in the department
        self.assertTrue(any("مطلوب إجراء تصحيحي" in t for t in self.notes(self.bm)))   # who acts: always

    def test_a_report_with_its_own_people(self):
        self.save_card("closed", to=["ops"], own_report="maintenance")
        self.assertEqual(self.routes("maintenance"), {"closed": ["ops"]})   # starts as the others, then it is changed
        self.save_card("closed", to=["ops"], has_maintenance="1", to_maintenance=["sector", "nope"])
        self.assertEqual(route(ApprovalPolicy.get("maintenance"), "closed"), ["sector"])
        self.assertEqual(route(ApprovalPolicy.get("quality"), "closed"), ["ops"])
        page = self.client.get(reverse("alert_settings") + "?part=workflow")
        self.assertContains(page, 'name="to_maintenance"')
        self.save_card("closed", to=["ops"], has_maintenance="1", same_maintenance="1")
        self.assertEqual(self.routes("maintenance"), {})
        self.save_card("closed", to=["ops"], own_report="maintenance")
        self.client.post(reverse("alert_save"), {"key": "workflow.closed", "action": "reset"})
        self.assertEqual(self.routes("maintenance"), {})
        self.assertEqual(route(ApprovalPolicy.get("maintenance"), "closed"), alerts.alert("workflow.closed").to)

    def test_saving_the_approval_steps_keeps_the_choices(self):
        self.save_card("closed", to=["ops"], own_report="quality")
        pol = ApprovalPolicy.get()
        data = {f: getattr(pol, f) for f in ApprovalPolicy.HOURS}
        self.client.post(reverse("approval_settings"), {**data, "sector_rejects": 4, "routing": "1"})
        self.assertEqual(ApprovalPolicy.get().sector_rejects, 4)
        self.assertEqual(self.routes("quality"), {"closed": ["ops"]})

    def test_alerts_chosen_elsewhere_say_where(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("alert_settings") + "?part=workflow")
        self.assertContains(page, reverse("approval_settings") + "#escalation")
        for part, name in (("weekly", "digests"), ("monthly", "monthly")):
            self.assertContains(self.client.get(reverse("alert_settings") + f"?part={part}"),
                                f'<a href="{reverse(name)}">اختارهم')
