"""Jobs, the organisation chart, my team, who is online and the permissions table."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Profile,
)
from .helpers import LoggedIn, legacy, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class JobsAndOrgTests(LoggedIn):
    """Jobs (roles) live in the database, sit in an organisation chart, and the chart gives managers
    sight of the branches below them and their notifications."""

    def setUp(self):
        from ..models import Role
        self.b1 = Branch.objects.create(name="فرع أ")
        self.b2 = Branch.objects.create(name="فرع ب")
        self.Role = Role

    def make_user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def test_builtin_jobs_seeded_in_chart(self):
        from ..permissions import ancestors, role_caps
        self.assertEqual(set(self.Role.objects.values_list("code", flat=True)),
                         {"admin", "quality_manager", "inspector", "branch_manager", "viewer",
                          "cs_manager", "cs_supervisor",              # the customer-service jobs: migration 0049
                          "delivery_manager", "delivery_supervisor",  # the delivery jobs: migration 0050
                          "cs_feedback"})                              # the follow-up call: migration 0052
        self.assertEqual(ancestors("inspector"), ["quality_manager", "admin"])
        self.assertEqual(ancestors("cs_supervisor"), ["cs_manager", "admin"])
        self.assertEqual(ancestors("delivery_supervisor"), ["delivery_manager", "admin"])
        self.assertIn("report.quality.edit", role_caps("inspector"))

    def test_create_job_and_give_it_to_user(self):
        qm = self.Role.objects.get(code="quality_manager")
        r = self.client.post(reverse("job_new"), {"name": "مدير منطقة", "help": "بيتابع فروع منطقته",
                                                   "parent": qm.pk, "caps": ["audit.view"], "home": "analysis"})
        self.assertRedirects(r, reverse("org"))
        job = self.Role.objects.get(name="مدير منطقة")
        self.assertEqual((job.parent, job.caps, job.builtin, job.home), (qm, ["audit.view"], False, "analysis"))
        self.assertContains(self.client.get(reverse("org")), "مدير منطقة")
        self.client.post(reverse("user_new"), {"full_name": "حسن", "username": "hassan", "role": job.code,
                                               "caps_sent": "1", "caps": ["audit.view"], "branches": [self.b1.pk],
                                               "password": "Very-Strong-9x"})
        from ..permissions import can, role_of
        u = User.objects.get(username="hassan")
        self.assertEqual(role_of(u), job.code)
        self.assertIsNone(u.profile.caps)   # follows the job
        self.assertTrue(can(u, "audit.view"))
        job.caps = ["audit.view", "report.quality.edit"]
        job.save()
        self.assertTrue(can(User.objects.get(username="hassan"), "report.quality.edit"))   # job change applies

    def test_manager_sees_branches_below_but_evaluates_only_own(self):
        from ..permissions import allowed_branches, own_branches
        area = self.Role.objects.create(code="area", name="مدير منطقة", caps=[])
        self.Role.objects.filter(code="branch_manager").update(parent=area)
        boss = self.make_user("boss2", "area", [self.b1])
        self.make_user("bm", "branch_manager", [self.b2])
        self.assertEqual(set(allowed_branches(boss)), {self.b1, self.b2})
        self.assertEqual(set(own_branches(boss)), {self.b1})

    def test_cycle_not_offered_and_builtin_not_deleted(self):
        qm = self.Role.objects.get(code="quality_manager")
        page = self.client.get(reverse("job_edit", args=[qm.pk]))
        insp = self.Role.objects.get(code="inspector")
        parents = page.content.decode().split('name="parent"')[1].split("</select>")[0]   # the «تتبع مين» list only
        self.assertNotIn(f'<option value="{insp.pk}"', parents)   # can't go under its own child
        self.client.post(reverse("job_delete", args=[qm.pk]))
        self.assertTrue(self.Role.objects.filter(pk=qm.pk).exists())

    def test_job_with_people_not_deleted_then_deleted(self):
        job = self.Role.objects.create(code="x1", name="وظيفة", caps=[])
        u = self.make_user("w", "x1", [self.b1])
        self.client.post(reverse("job_delete", args=[job.pk]))
        self.assertTrue(self.Role.objects.filter(pk=job.pk).exists())
        u.profile.delete()
        self.client.post(reverse("job_delete", args=[job.pk]))
        self.assertFalse(self.Role.objects.filter(pk=job.pk).exists())

    def test_delete_notification_goes_up_to_manager(self):
        from ..models import Notification
        item = make_item("بند", 2)
        insp = self.make_user("insp", "inspector", [self.b1])
        qm = self.make_user("qm1", "quality_manager")
        # an inspector job that may delete: their manager (QM) and the admin are told
        insp.profile.caps = ["report.quality.view", "report.quality.edit", "report.quality.delete", "pending.view"]
        insp.profile.save()
        self.client.post(reverse("entry"), {"branch": self.b1.pk, "date": "2026-11-20", f"item_{item.pk}": "2"})
        Evaluation.objects.update(status="pending")   # an approved one is deleted only by who may approve it
        e = Evaluation.objects.get()
        self.client.force_login(insp)
        self.client.post(reverse("evaluation_delete", args=[e.pk]))
        self.assertEqual(set(Notification.objects.values_list("user__username", flat=True)), {"boss", "qm1"})
        self.assertEqual(Notification.objects.get(user=qm).url, "")


class PresenceTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")
        Profile.objects.create(user=self.admin_user, role="admin")

    def test_page_visit_and_heartbeat_mark_online_with_activity(self):
        from ..presence import is_online
        self.client.get(reverse("dashboard"))
        p = Profile.objects.get(user=self.admin_user)
        self.assertTrue(is_online(p))
        self.assertEqual(p.activity, "على اللوحة")
        self.client.post(reverse("presence"), {"page": f"/evaluate/?branch={self.branch.pk}"})
        self.assertEqual(Profile.objects.get(user=self.admin_user).activity, "بيقيّم «البستان»")

    def test_users_page_shows_online_and_filters(self):
        other = User.objects.create_user("sara", password="x", first_name="سارة")
        Profile.objects.create(user=other, role="inspector").branches.set([self.branch])
        self.client.post(reverse("presence"), {"page": "/dashboard/"})
        page = self.client.get(reverse("users"))
        self.assertContains(page, "متصل دلوقتي · <b>على اللوحة</b>")
        online = self.client.get(reverse("users") + "?online=1")
        self.assertNotContains(online, "@sara")
        by_role = self.client.get(reverse("users") + "?role=inspector")
        self.assertContains(by_role, "@sara")
        self.assertNotContains(by_role, "@boss")
        by_branch = self.client.get(reverse("users") + f"?branch={self.branch.pk}")
        self.assertContains(by_branch, "@sara")

    def test_logout_clears_presence(self):
        self.client.get(reverse("dashboard"))
        self.client.post(reverse("logout"))
        self.assertIsNone(Profile.objects.get(user=self.admin_user).last_seen)


class TeamTests(TestCase):
    """«فريقي»: a manager sees who is under them in the chart, online or not, and what they're doing."""

    def setUp(self):
        from ..models import Role
        self.branch = Branch.objects.create(name="البستان")
        ops = Role.objects.create(code="ops", name="مدير التشغيل", caps=legacy(["view_all"], "ops", has_team=True),
                                  parent=Role.objects.get(code="admin"))
        Role.objects.filter(code="branch_manager").update(parent=ops)
        self.boss = self.user("ops_boss", "ops")
        self.bm = self.user("bm1", "branch_manager", [self.branch])
        self.insp = self.user("insp1", "inspector", [self.branch])

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def test_manager_sees_team_with_activity(self):
        self.client.force_login(self.bm)
        self.client.get(reverse("dashboard"))   # bm is online, on the dashboard
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("dashboard")), reverse("team"))   # menu link
        page = self.client.get(reverse("team"))
        self.assertContains(page, "bm1")
        self.assertContains(page, "على اللوحة")
        self.assertNotContains(page, "insp1")   # not under the operations manager
        self.assertContains(page, '<b class="num">1</b> متصل من <b class="num">1</b>')

    def test_no_team_no_page(self):
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("team")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("dashboard")), reverse("team"))


class TeamWeekTests(TestCase):
    """«فريقي»: under each quality inspector, how many evaluations and maintenance reports they did this week per branch."""

    def test_week_counts_per_branch(self):
        from django.utils import timezone

        from ..models import Role, week_start
        Role.objects.filter(code="inspector").update(parent=Role.objects.get(code="admin"))
        boss = User.objects.create_superuser("boss2", "", "x")
        Profile.objects.create(user=boss, role="admin")
        insp = User.objects.create_user("insp", password="x", first_name="مشرف")
        gom, shorouk = Branch.objects.create(name="البستان"), Branch.objects.create(name="الشروق")
        Profile.objects.create(user=insp, role="inspector").branches.set([gom, shorouk])
        today = timezone.localdate()
        week = week_start(today)
        Evaluation.objects.create(branch=gom, date=week, created_by=insp)
        Evaluation.objects.create(branch=gom, date=today, created_by=insp) if today != week else \
            Evaluation.objects.create(branch=gom, date=week + datetime.timedelta(days=1), created_by=insp)
        Evaluation.objects.create(branch=gom, date=week, kind="maintenance", created_by=insp)
        Evaluation.objects.create(branch=shorouk, date=week - datetime.timedelta(days=1), created_by=insp)   # last week
        self.client.force_login(boss)
        page = self.client.get(reverse("team"))
        self.assertContains(page, '<b class="num">2</b> تقييم جودة · <b class="num">1</b> تقرير صيانة')
        self.assertContains(page, 'البستان · ✅ <b class="num">2</b> · 🛠 <b class="num">1</b>')
        self.assertNotContains(page, "الشروق ·")


class PermissionMatrixTests(LoggedIn):
    """Every part of the system has «يشوف / يعدّل / يمسح» per job (and per user); each report type has its own row
    with «يعتمد / إجراء تصحيحي»; the old permission lists are converted so nobody's access changes."""

    def setUp(self):
        from ..permissions import forget_roles
        forget_roles()
        self.branch = Branch.objects.create(name="البستان", type="sales")

    def user(self, name, role, caps=None, home=""):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role, caps=caps, home=home).branches.set([self.branch])
        return u

    def test_old_lists_convert_to_the_same_access(self):
        import importlib
        convert = importlib.import_module("quality.migrations.0029_permission_matrix").convert
        types = {"quality": ("branch", "evaluate", []), "maintenance": ("branch", "evaluate", []),
                 "visit": ("chain", "visit", []), "r4": ("branch", "roles", ["ops"])}
        ctx = {"types": types, "has_team": {"quality_manager", "ops"},
               "approver_roles": {"maintenance": ["ops"]}, "capa_roles": {}}
        qm = set(convert(["evaluate", "view_all", "settings", "delete_eval", "audit", "change_date", "approve",
                          "geo", "due_watch"], "quality_manager", ctx))
        self.assertTrue({"report.quality.edit", "report.quality.approve", "report.quality.delete",
                         "report.visit.view", "pending.view", "items.delete", "branches.edit", "visit_date.edit",
                         "team_map.view", "approval_settings.edit", "digest.edit", "plan.edit"} <= qm)
        self.assertNotIn("report.maintenance.approve", qm)   # the maintenance approvers were chosen: ops
        self.assertNotIn("users.view", qm)
        bm = set(convert(["visit", "capa"], "branch_manager", ctx))
        self.assertTrue({"report.visit.edit", "report.quality.capa", "report.quality.view", "plan.view"} <= bm)
        self.assertFalse({"pending.view", "report.quality.edit", "plan.edit", "team.view"} & bm)
        ops = set(convert(["view_all"], "ops", ctx))
        self.assertTrue({"report.r4.edit", "report.maintenance.approve", "report.visit.approve", "team.view",
                         "pending.view"} <= ops)
        self.assertNotIn("team_map.view", ops)

    def test_view_only_settings(self):
        u = self.user("look", "viewer", caps=["branches.view", "items.view"])
        self.client.force_login(u)
        page = self.client.get(reverse("setup"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "+ إضافة فرع")
        self.assertEqual(self.client.post(reverse("setup"), {"kind": "branch_add", "name": "جديد",
                                                             "type": "sales"}).status_code, 403)
        self.assertFalse(Branch.objects.filter(name="جديد").exists())
        u.profile.caps = ["branches.view", "branches.edit"]
        u.profile.save()
        self.client.post(reverse("setup"), {"kind": "branch_add", "name": "جديد", "type": "sales"})
        b = Branch.objects.get(name="جديد")
        self.assertEqual(self.client.post(reverse("setup"), {"kind": "branch_delete", "id": b.pk}).status_code, 403)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)

    def test_report_view_box_hides_the_report_type(self):
        item = make_item("بند", 2)
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-20", f"item_{item.pk}": "2"})
        e = Evaluation.objects.get()
        Evaluation.objects.filter(pk=e.pk).update(status="closed")
        v = self.user("v", "viewer")
        self.client.force_login(v)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 200)
        v.profile.caps = ["view_all", "report.maintenance.view"]   # quality unticked
        v.profile.save()
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("report_xlsx")).status_code, 403)

    def test_delete_box_per_report_type(self):
        item = make_item("بند", 2)
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-20", f"item_{item.pk}": "2"})
        e = Evaluation.objects.get()
        u = self.user("d", "quality_manager", caps=["view_all", "pending.view", "report.quality.view",
                                                   "report.maintenance.delete"])
        self.client.force_login(u)
        self.assertNotContains(self.client.get(reverse("detail", args=[e.pk])), "evaluation_delete")
        self.assertEqual(self.client.post(reverse("evaluation_delete", args=[e.pk])).status_code, 403)
        u.profile.caps = u.profile.caps + ["report.quality.delete", "report.quality.approve"]
        u.profile.save()
        self.client.post(reverse("evaluation_delete", args=[e.pk]))
        self.assertFalse(Evaluation.objects.filter(pk=e.pk).exists())

    def test_landing_page_from_user_then_job(self):
        from ..models import Role
        from ..permissions import forget_roles
        u = self.user("l", "branch_manager", home="plan")
        self.client.force_login(u)
        self.assertRedirects(self.client.get("/"), reverse("plan"))
        Profile.objects.filter(user=u).update(home="")
        Role.objects.filter(code="branch_manager").update(home="analysis")
        forget_roles()
        self.assertRedirects(self.client.get("/"), reverse("analysis"))
        Profile.objects.filter(user=u).update(home="team")      # no team under them: the dashboard
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))

    def test_job_page_shows_the_matrix_and_saves_home(self):
        from ..models import Role
        bm = Role.objects.get(code="branch_manager")
        page = self.client.get(reverse("job_edit", args=[bm.pk]))
        self.assertContains(page, 'value="report.quality.capa"')
        self.assertContains(page, 'value="branches.delete"')
        self.assertContains(page, "الصفحة الأساسية")
        self.client.post(reverse("job_edit", args=[bm.pk]), {"name": bm.name, "help": bm.help,
                                                              "parent": bm.parent_id or "",
                                                              "caps": bm.caps, "home": "list"})
        bm.refresh_from_db()
        self.assertEqual(bm.home, "list")

    def test_approval_settings_no_longer_choose_jobs(self):
        page = self.client.get(reverse("approval_settings"))
        self.assertNotContains(page, 'name="approver_roles"')
        self.assertNotContains(page, 'name="capa_roles"')
        self.assertContains(page, "مدير الجودة")   # who approves: from the jobs' boxes

    def test_missing_permissions_hide_their_buttons(self):
        item = make_item("بند", 2)
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-11-20", f"item_{item.pk}": "2"})
        e = Evaluation.objects.get()
        Evaluation.objects.filter(pk=e.pk).update(status="closed")
        u = self.user("h", "viewer")
        self.client.force_login(u)
        self.assertContains(self.client.get(reverse("list")), reverse("report_xlsx"))
        self.assertContains(self.client.get(reverse("dashboard")), reverse("analysis"))
        u.profile.caps = ["view_all", "report.quality.view", "approvals.view"]   # no export, no analysis
        u.profile.save()
        page = self.client.get(reverse("list"))
        self.assertNotContains(page, reverse("report_xlsx"))
        self.assertNotContains(page, reverse("report_pdf"))
        self.assertNotContains(self.client.get(reverse("detail", args=[e.pk])), reverse("report_pdf"))
        self.assertNotContains(self.client.get(reverse("dashboard")), reverse("analysis"))
        # the dashboard only offers the reports they may see
        self.assertEqual([t.key for t in self.client.get(reverse("dashboard")).context["tab_types"]], ["quality"])
        # trash: may restore but not delete for good
        u.profile.caps = ["view_all", "report.quality.view", "trash.view", "trash.edit"]
        u.profile.save()
        Evaluation.all_objects.filter(pk=e.pk).update(deleted_at=timezone.now())
        page = self.client.get(reverse("trash"))
        self.assertContains(page, reverse("evaluation_restore", args=[e.pk]))
        self.assertNotContains(page, reverse("evaluation_purge", args=[e.pk]))
