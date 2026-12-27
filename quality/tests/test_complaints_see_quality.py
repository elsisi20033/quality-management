"""People who work on complaints open «التقييمات» too: the quality reports of their branches, to read only."""
import importlib

from django.apps import apps
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, Complaint, Evaluation, Profile, Role
from ..permissions import can, forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

start = importlib.import_module("quality.migrations.0134_complaints_see_quality").start
CAP = "report.quality.view"


class ComplaintsSeeQualityTests(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_roles)
        self.mine = Branch.objects.create(name="البحر")
        self.other = Branch.objects.create(name="الشروق")
        today = timezone.localdate()
        self.report = Evaluation.objects.create(branch=self.mine, date=today, created_by=self.admin_user)
        self.hidden = Evaluation.objects.create(branch=self.other, date=today, created_by=self.admin_user)
        Complaint.objects.create(branch=self.mine, date=today, phone="01000000055", type="نقص عدد", details="كيس ناقص")

    def sign_in(self, role):
        user = User.objects.create_user(role, password="x")
        Profile.objects.create(user=user, role=role).branches.set([self.mine])
        self.client.force_login(user)
        return user

    def test_the_complaint_jobs_have_it(self):
        for role in Role.objects.all():
            if {"complaint.view", "complaint.edit"} & set(role.caps):
                self.assertIn(CAP, role.caps, role.code)

    def test_a_delivery_supervisor_reads_their_branch_only(self):
        role = Role.objects.get(code="delivery_supervisor")
        role.caps = [cap for cap in role.caps if cap != "view_all"]
        role.save()
        forget_roles()
        user = self.sign_in("delivery_supervisor")
        page = self.client.get(reverse("list"))
        self.assertEqual([row[0] for row in page.context["rows"]], [self.report])
        self.assertContains(page, f'href="{reverse("complaints")}">💬 الشكاوى</a>')
        menu = page.content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
        self.assertIn('data-key="list"', menu)
        self.assertIn('data-key="complaints"', menu)
        # the visit's page shows the branch's complaints
        self.assertEqual(len(self.client.get(reverse("detail", args=[self.report.pk])).context["branch_complaints"]), 1)
        self.assertEqual(self.client.get(reverse("detail", args=[self.hidden.pk])).status_code, 404)
        self.assertFalse(can(user, "report.quality.edit"))

    def test_unticking_the_box_hides_them_again(self):
        role = Role.objects.get(code="delivery_supervisor")
        role.caps = [cap for cap in role.caps if cap != CAP]
        role.save()
        forget_roles()
        self.sign_in("delivery_supervisor")
        self.assertEqual(self.client.get(reverse("detail", args=[self.report.pk])).status_code, 404)

    def test_the_start_leaves_everyone_else_as_they_are(self):
        Role.objects.create(code="t_yes", name="شكاوى", caps=["complaint.view"])
        Role.objects.create(code="t_no", name="موردين", caps=["supplier.view"])
        user = User.objects.create_user("own", password="x")
        Profile.objects.create(user=user, role="t_no", caps=["complaint.edit"])
        start(apps, None)
        start(apps, None)   # a second time adds nothing
        self.assertEqual(Role.objects.get(code="t_yes").caps, ["complaint.view", CAP])
        self.assertEqual(Role.objects.get(code="t_no").caps, ["supplier.view"])
        self.assertEqual(Profile.objects.get(user=user).caps, ["complaint.edit", CAP])
