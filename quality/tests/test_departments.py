"""The company's departments (الإدارات): seeded with the four departments, added and edited from the organisation
chart, each job put in one from its page, and guarded by the jobs' permission."""
from django.contrib.auth.models import User
from django.urls import reverse

from ..models import Department, Profile, Role
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class DepartmentTests(LoggedIn):

    def test_four_departments_seeded_with_their_jobs(self):
        jobs = {d.name: set(d.jobs.values_list("code", flat=True)) for d in Department.objects.all()}
        self.assertEqual(jobs, {
            "الجودة": {"quality_manager", "inspector"},
            "التشغيل": {"branch_manager"},
            "الكول سنتر": {"cs_manager", "cs_supervisor", "cs_feedback"},
            "الدليفري": {"delivery_manager", "delivery_supervisor"},
            "إرضاء العملاء": set(),   # from the complaints' old list (migration 0083): its costs are counted alone
        })
        # the system admin is above every department
        self.assertIsNone(Role.objects.get(code="admin").department)

    def test_org_chart_lists_departments(self):
        r = self.client.get(reverse("org"))
        for name in ("الجودة", "التشغيل", "الكول سنتر", "الدليفري"):
            self.assertContains(r, name)

    def test_add_edit_and_delete_department(self):
        r = self.client.post(reverse("department_new"), {"name": "  الصيانة ", "icon": "🔧", "help": "", "active": "on",
                                                         "order": "5"})
        self.assertRedirects(r, reverse("org"))
        dept = Department.objects.get(name="الصيانة")
        self.assertContains(self.client.get(reverse("org")), "الصيانة")
        self.client.post(reverse("department_edit", args=[dept.pk]), {"name": "الصيانة والمشاريع", "icon": "🔧",
                                                                      "order": "5"})
        dept.refresh_from_db()
        self.assertEqual((dept.name, dept.active), ("الصيانة والمشاريع", False))
        # deleting it keeps its jobs, with no department
        job = Role.objects.create(code="job_maint", name="فني صيانة", department=dept)
        self.client.post(reverse("department_delete", args=[dept.pk]))
        self.assertFalse(Department.objects.filter(pk=dept.pk).exists())
        job.refresh_from_db()
        self.assertIsNone(job.department)

    def test_job_page_puts_job_in_department(self):
        delivery = Department.objects.get(name="الدليفري")
        r = self.client.post(reverse("job_new"), {"name": "طيار", "help": "", "parent": "", "department": delivery.pk,
                                                  "caps": [], "home": ""})
        self.assertRedirects(r, reverse("org"))
        job = Role.objects.get(name="طيار")
        self.assertEqual(job.department, delivery)
        self.assertIn(job, delivery.jobs.all())
        # moving it to another department from its page changes where the chart shows it
        quality = Department.objects.get(name="الجودة")
        self.client.post(reverse("job_edit", args=[job.pk]), {"name": "طيار", "parent": "", "department": quality.pk,
                                                              "caps": []})
        job.refresh_from_db()
        self.assertEqual(job.department, quality)

    def test_switched_off_department_not_offered_for_new_jobs(self):
        Department.objects.filter(name="الدليفري").update(active=False)
        r = self.client.get(reverse("job_new"))
        self.assertNotContains(r, "🛵 الدليفري</option>")
        # the job already in it keeps it in its list
        job = Role.objects.get(code="delivery_manager")
        self.assertContains(self.client.get(reverse("job_edit", args=[job.pk])), "🛵 الدليفري</option>")

    def test_needs_jobs_permission(self):
        u = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=u, role="inspector")
        self.client.force_login(u)
        dept = Department.objects.first()
        self.assertEqual(self.client.get(reverse("department_new")).status_code, 403)
        self.assertEqual(self.client.post(reverse("department_delete", args=[dept.pk])).status_code, 403)
        self.assertTrue(Department.objects.filter(pk=dept.pk).exists())


class DepartmentLinkTests(LoggedIn):
    """A whole department can be chosen where jobs are chosen (who a complaint goes to, who gets an alert): it means
    every job in it as it is now, so a job moved into it is included without changing those settings."""

    def setUp(self):
        from ..models import Branch
        self.bahr = Branch.objects.create(name="البحر")
        self.delivery = Department.objects.get(name="الدليفري")

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def test_department_expands_to_its_jobs_live(self):
        from ..permissions import expand_jobs
        token = f"dept:{self.delivery.pk}"
        self.assertEqual(set(expand_jobs([token])), {"delivery_manager", "delivery_supervisor"})
        Role.objects.create(code="rider_lead", name="مشرف طيارين", department=self.delivery)
        self.assertIn("rider_lead", expand_jobs([token, "inspector"]))
        self.assertIn("inspector", expand_jobs([token, "inspector"]))

    def test_new_delivery_job_hears_of_delivery_complaints(self):
        from ..models import Complaint, Notification
        Role.objects.create(code="rider_lead", name="مشرف طيارين", department=self.delivery,
                            caps=["view_all", "complaint.view"])
        lead = self.user("lead", "rider_lead")
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000055", "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
            "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الطيار", "driver": "أحمد",
            "details": "ناقص", "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0"})
        c = Complaint.objects.latest("id")
        self.assertEqual(c.department, "الدليفري")
        self.assertTrue(Notification.objects.filter(user=lead).exists())
        # moved out of the department, the next one doesn't reach them
        Role.objects.filter(code="rider_lead").update(department=None)
        from ..permissions import forget_roles
        forget_roles()
        Notification.objects.all().delete()
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000056", "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
            "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الطيار", "driver": "أحمد",
            "details": "ناقص", "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0"})
        self.assertFalse(Notification.objects.filter(user=lead).exists())

    def test_department_offered_in_alert_and_complaint_settings(self):
        html = self.client.get(reverse("complaint_settings") + "?tab=resp").content.decode()
        self.assertIn(f'value="dept:{self.delivery.pk}"', html)
        self.assertIn("كل إدارة الدليفري", html)

    def test_alert_sent_to_a_department(self):
        from .. import alerts
        dm = self.user("dm", "delivery_manager")
        inspector = self.user("insp", "inspector")
        people = alerts.job_people([f"dept:{self.delivery.pk}"])
        self.assertIn(dm, people)
        self.assertNotIn(inspector, people)

    def test_followers_skip_a_job_of_another_department(self):
        """Above the branch manager (التشغيل), a job put in الجودة isn't an operations manager of the branch."""
        from ..workflow import followers
        ops = Role.objects.create(code="ops", name="مدير التشغيل", caps=["report.quality.view"],
                                  parent=Role.objects.get(code="admin"))
        Role.objects.filter(code="branch_manager").update(parent=ops)
        from ..permissions import forget_roles
        forget_roles()
        self.user("bm", "branch_manager", [self.bahr])
        opsm = self.user("opsm", "ops", [self.bahr])
        self.assertEqual(followers(self.bahr)[0], [opsm])
        ops.department = Department.objects.get(name="الجودة")
        ops.save()
        self.assertEqual(followers(self.bahr)[0], [])


class ComplaintDepartmentTests(LoggedIn):
    """Complaints go to the company's own departments: one is switched on for them, and who hears of them is chosen."""

    def setUp(self):
        self.quality = Department.objects.get(name="الجودة")
        self.delivery = Department.objects.get(name="الدليفري")

    def post(self, action, dept, **data):
        r = self.client.post(reverse("complaint_settings"), {"tab": "resp", "what": "dept", "action": action,
                                                             "pk": dept.pk, **data}, follow=True)
        dept.refresh_from_db()
        return r

    def test_switched_on_people_chosen_then_off(self):
        self.assertFalse(self.quality.takes_complaints)
        self.post("add", self.quality)
        self.assertEqual((self.quality.takes_complaints, self.quality.complaint_roles),
                         (True, [f"dept:{self.quality.pk}"]))   # everyone in it, until others are chosen
        self.post("save", self.quality, roles=["inspector", "nope"])
        self.assertEqual(self.quality.complaint_roles, ["inspector"])
        self.post("stop", self.quality)
        self.assertFalse(self.quality.takes_complaints)

    def test_not_stopped_while_responsibles_belong_to_it(self):
        self.assertContains(self.post("stop", self.delivery), "الطيار")
        self.assertTrue(self.delivery.takes_complaints)
        r = self.client.post(reverse("department_edit", args=[self.delivery.pk]), {"name": "الدليفري", "active": "on",
                                                                                   "order": "3"})
        self.assertContains(r, "انقلهم لإدارة تانية")
        self.delivery.refresh_from_db()
        self.assertTrue(self.delivery.takes_complaints)

    def test_switched_on_from_the_departments_page(self):
        self.client.post(reverse("department_new"), {"name": "المخازن", "active": "on", "takes_complaints": "on",
                                                     "order": "5"})
        stores = Department.objects.get(name="المخازن")
        self.assertEqual(stores.complaint_roles, [f"dept:{stores.pk}"])
        self.assertContains(self.client.get(reverse("complaint_settings") + "?tab=resp"), "المخازن")

    def test_one_with_complaints_is_stopped_not_deleted(self):
        import datetime

        from ..models import Branch, Complaint
        Complaint.objects.create(branch=Branch.objects.create(name="البحر"), date=datetime.date.today(), phone="1",
                                 channel="x", type="x", cause="x", responsible="الطيار", details="x", action="x",
                                 reply="x", department="الدليفري", department_ref=self.delivery)
        self.client.post(reverse("department_delete", args=[self.delivery.pk]))
        self.delivery.refresh_from_db()
        self.assertFalse(self.delivery.active)


class DepartmentPagesTests(LoggedIn):
    """The users page filters by department, the chart shows one department and names its head."""

    def user(self, name, role):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role)
        return u

    def test_users_page_filters_by_department(self):
        self.user("سواق", "delivery_supervisor")
        self.user("مفتش", "inspector")
        delivery = Department.objects.get(name="الدليفري")
        r = self.client.get(reverse("users"), {"dept": delivery.pk})
        names = [row["u"].first_name for row in r.context["rows"]]
        self.assertEqual(names, ["سواق"])
        self.assertContains(r, "🛵 الدليفري")
        # a job moved into the department brings its people with it
        Role.objects.filter(code="inspector").update(department=delivery)
        from ..permissions import forget_roles
        forget_roles()
        r = self.client.get(reverse("users"), {"dept": delivery.pk})
        self.assertEqual({row["u"].first_name for row in r.context["rows"]}, {"سواق", "مفتش"})

    def test_chart_shows_one_department_and_its_head(self):
        self.user("حسام", "cs_manager")
        cs = Department.objects.get(name="الكول سنتر")
        r = self.client.get(reverse("org"))
        card = next(d for d in r.context["departments"] if d["dept"] == cs)
        self.assertEqual([h["role"].code for h in card["heads"]], ["cs_manager"])
        self.assertContains(r, "مدير الإدارة")
        r = self.client.get(reverse("org"), {"dept": cs.pk})
        self.assertEqual({n["role"].code for n in r.context["tree"]}, {"cs_manager", "cs_supervisor", "cs_feedback"})
        self.assertEqual(min(n["depth"] for n in r.context["tree"]), 0)


class ReportTypeDepartmentTests(LoggedIn):
    """Each report type may belong to a department, set from its settings in «الفروع والبنود»."""

    def test_builtin_reports_start_in_their_department(self):
        from ..models import report_types
        types = report_types()
        self.assertEqual(types["quality"].department.name, "الجودة")
        self.assertEqual(types["maintenance"].department.name, "الجودة")
        self.assertEqual(types["visit"].department.name, "التشغيل")

    def test_new_report_in_a_department_and_moved(self):
        from ..models import ReportType
        delivery = Department.objects.get(name="الدليفري")
        self.client.post(reverse("setup"), {"kind": "rtype_save", "name": "تشيك الطيارين", "icon": "🛵",
                                            "mode": "checklist", "period": "day", "audience": "branch",
                                            "department": delivery.pk})
        t = ReportType.objects.get(name="تشيك الطيارين")
        self.assertEqual(t.department, delivery)
        self.assertContains(self.client.get(reverse("setup")), "· الدليفري")
        # changed to no department from the same form
        self.client.post(reverse("setup"), {"kind": "rtype_save", "id": t.pk, "key": t.key, "name": t.name,
                                            "mode": "checklist", "period": "day", "audience": "branch",
                                            "active": "on", "department": ""})
        t.refresh_from_db()
        self.assertIsNone(t.department)


class DepartmentBoardTests(LoggedIn):
    """«لوحة الإدارة»: its reports against their targets, its complaints and people; and its part in the weekly
    report, switched on and off from the weekly report's settings."""

    def setUp(self):
        import datetime
        from ..models import Branch, Target
        from .helpers import make_item
        self.branch = Branch.objects.create(name="فرع 1", type="sales")
        self.quality = Department.objects.get(name="الجودة")
        self.day = datetime.date.today()
        Target.objects.create(kind="quality", percent=90)
        self.item = make_item("بند", 10)

    def test_board_shows_reports_against_target(self):
        from ..models import Evaluation, EvaluationLine
        e = Evaluation.objects.create(branch=self.branch, date=self.day, kind="quality", status="approved")
        EvaluationLine.objects.create(evaluation=e, item=self.item, item_name="بند", section="س", max_score=10,
                                      rating=2)
        r = self.client.get(reverse("department_board", args=[self.quality.pk]))
        row = next(x for x in r.context["reports"] if x["t"].key == "quality")
        self.assertEqual((row["count"], row["avg"], row["t_status"]), (1, 100, "hit"))
        self.assertContains(r, "حقق الهدف")
        # the board of a department with no reports says so
        r = self.client.get(reverse("department_board", args=[Department.objects.get(name="الدليفري").pk]))
        self.assertContains(r, "مفيش تقارير تبع الإدارة دي")

    def test_menu_link_goes_to_own_department(self):
        u = User.objects.create_user("cs", password="x")
        Profile.objects.create(user=u, role="cs_manager")
        self.client.force_login(u)
        cs = Department.objects.get(name="الكول سنتر")
        self.assertRedirects(self.client.get(reverse("department_boards")), reverse("department_board", args=[cs.pk]))

    def test_needs_permission(self):
        u = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=u, role="inspector")
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("department_board", args=[self.quality.pk])).status_code, 403)

    def test_heads_and_viewer_start_with_the_board(self):
        from ..permissions import role_caps
        for code in ("quality_manager", "cs_manager", "delivery_manager", "viewer"):
            self.assertIn("departments.view", role_caps(code), code)
        self.assertNotIn("departments.view", role_caps("inspector"))

    def test_weekly_report_part_follows_its_setting(self):
        from ..digest import build
        from ..models import DigestSettings, week_start
        ds = DigestSettings.get()
        start = week_start(self.day)
        names = [d["dept"].name for d in build(start, ds)["departments"]]
        self.assertEqual(names, ["الجودة", "التشغيل", "الكول سنتر", "الدليفري", "إرضاء العملاء"])
        self.client.post(reverse("digests"), {"kind": "settings", "weekday": "6", "send_time": "08:15", "kinds": ["quality"],
                                              "roles": ["viewer"]})
        ds.refresh_from_db()
        self.assertFalse(ds.include_departments)
        self.assertIsNone(build(start, ds)["departments"])

    def test_board_counts_the_complaints_sent_to_it(self):
        delivery = Department.objects.get(name="الدليفري")
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000055", "customer": "علا", "branch": self.branch.pk, "channel": "Hotline",
            "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الطيار", "driver": "أحمد",
            "details": "ناقص", "action": "إرسال النواقص", "reply": "تم إرضاؤه بالتعويض", "compensated": "1",
            "comp_type": "منتج بديل/مجاني", "comp_cost": "150"})
        r = self.client.get(reverse("department_board", args=[delivery.pk]))
        self.assertEqual((r.context["complaints"], r.context["compensation"]), (1, 150))
        r = self.client.get(reverse("department_board", args=[self.quality.pk]))
        self.assertEqual(r.context["complaints"], 0)


class DepartmentCapsTests(LoggedIn):
    """Each department keeps the permissions a new job in it starts with."""

    def test_seeded_as_what_its_jobs_share(self):
        from ..permissions import role_caps
        delivery = Department.objects.get(name="الدليفري")
        shared = set(Role.objects.get(code="delivery_manager").caps) & set(Role.objects.get(code="delivery_supervisor").caps)
        self.assertEqual(set(delivery.caps), shared)
        self.assertIn("complaint.view", delivery.caps)
        self.assertTrue(set(delivery.caps) <= role_caps("delivery_supervisor"))

    def test_new_job_from_department_starts_with_its_caps(self):
        delivery = Department.objects.get(name="الدليفري")
        self.client.post(reverse("department_edit", args=[delivery.pk]),
                         {"name": delivery.name, "icon": delivery.icon, "order": "3", "active": "on", "takes_complaints": "on",
                          "caps": ["complaint.view", "export.view", "not.a.cap"]})
        delivery.refresh_from_db()
        self.assertEqual(delivery.caps, ["complaint.view", "export.view"])
        r = self.client.get(reverse("job_new"), {"department": delivery.pk})
        self.assertEqual(sorted(r.context["form"].initial["caps"]), ["complaint.view", "export.view"])
        # «+ وظيفة تحتها» under a delivery job: the same department and its permissions
        mgr = Role.objects.get(code="delivery_manager")
        r = self.client.get(reverse("job_new"), {"parent": mgr.pk})
        self.assertEqual(r.context["form"].initial["department"], str(delivery.pk))
        self.assertIn("export.view", r.context["form"].initial["caps"])

    def test_non_admin_cannot_add_a_permission_they_lack(self):
        u = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=u, role="quality_manager", caps=["jobs.view", "jobs.edit", "complaint.view"])
        self.client.force_login(u)
        cs = Department.objects.get(name="الكول سنتر")
        before = set(cs.caps)
        self.client.post(reverse("department_edit", args=[cs.pk]),
                         {"name": cs.name, "icon": cs.icon, "order": "2", "active": "on", "takes_complaints": "on",
                          "caps": ["complaint.view", "users.delete"]})
        cs.refresh_from_db()
        self.assertNotIn("users.delete", cs.caps)
        self.assertEqual(set(cs.caps) - {"complaint.view"}, before - {"complaint.view"})
