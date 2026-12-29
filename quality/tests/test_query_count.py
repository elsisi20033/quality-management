"""A page asks the database about the same number of times however much data there is (no query per row): every page is
opened with a little data, then with much more, by people of four jobs. Also: the answers kept while a page is made
(quality/page_memo.py) never outlive it."""
import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from .. import clock
from ..models import (AbsentPerson, ApprovalPolicy, BakeryBatch, BakeryRound, Branch, BreadOrder, BreadStanding, BreadType, CauseType, Claim, ClaimSettings, Complaint, CorrectiveAction, Department, DeptAction,
                      Evaluation, EvaluationLine, GuideVideo, LegalCase, MaintenanceType, MenuProduct, Notification, Passkey, PlannedVisit, ProductGroup, Profile,
                      Stockout, Stoppage)
from ..page_memo import once
from ..presence_labels import PAGES
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

MORE = 10     # branches added between the two counts, each with its reports, complaints, claims and supervisor
ROOM = 5      # a few more is fine (a part of the page that was empty); one per added branch isn't


class Growth:
    """Makes the data and counts the queries of every page (no tests of its own)."""

    def setUp(self):
        self.boss = User.objects.create_superuser("boss", "", "x")
        self.items = [make_item(f"بند {n}", 2, "نظافة", n) for n in range(2)]
        self.dept = Department.objects.create(name="إدارة الصيانة")
        self.cause = CauseType.objects.create(name="عطل", department=self.dept)
        self.made = 0
        ClaimSettings.objects.update_or_create(pk=ClaimSettings.get().pk, defaults={"department": self.dept})
        self.maint_type = MaintenanceType.objects.first()
        # the timed work (deadlines …) runs once a minute after some page: it isn't part of what the page asks
        work = mock.patch.object(clock, "work")
        work.start()
        self.addCleanup(work.stop)

    def add(self, count):
        """`count` more branches with work in every state."""
        today, now = timezone.localdate(), timezone.now()
        for _ in range(count):
            self.made += 1
            branch = Branch.objects.create(name=f"فرع {self.made}")
            user = User.objects.create_user(f"sup{self.made}")
            Profile.objects.create(user=user, role="inspector").branches.set([branch])
            AbsentPerson.objects.create(user=user, claims=2)
            for back, status in enumerate(("capa", "pending", "closed", "capa_review", "capa_returned")):
                e = Evaluation.objects.create(branch=branch, date=today - datetime.timedelta(days=back), created_by=user,
                                              status=status, approved_at=now, deadline=now)
                for item in self.items:
                    line = EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, max_score=2,
                                                         rating=0, problem=True)
                    CorrectiveAction.objects.create(evaluation=e, line=line, cause_type=self.cause, dept=self.dept,
                                                    dept_at=now)
                line = EvaluationLine.objects.create(evaluation=e, item_name="بند الإدارة", max_score=2, rating=0,
                                                     problem=True, department=self.dept)
                DeptAction.objects.create(evaluation=e, line=line, dept=self.dept, state="returned")
            for kind in ("maintenance", "operations", "staff"):
                Claim.objects.create(branch=branch, kind=kind, equipment="تلاجة", problem="عطلانة", opened_by=user,
                                     state="approve", deadline=now)
                Claim.objects.create(branch=branch, kind=kind, equipment="فرن", problem="عطلان", opened_by=user,
                                     state="new", dept=self.dept, deadline=now, maint_type=self.maint_type)
            Complaint.objects.create(branch=branch, date=today, phone="01000000055", channel="Hotline",
                                     type="نقص عدد", cause="خطأ موظف فرع", responsible="الفرع", details="تفاصيل",
                                     action="اعتذار", reply="تقبل", created_by=user)
            LegalCase.objects.create(branch=branch, made_on=today, kind="مخالفة", authority="الصحة", created_by=user,
                                     first_penalties=[{"name": "الغرامة", "value": "500", "unit": "جنيه", "open": False}])
            PlannedVisit.objects.create(branch=branch, assignee=user, date=today, planned_by=self.boss)
            group = ProductGroup.objects.create(name=f"مجموعة {self.made}")
            product = MenuProduct.objects.create(name=f"منتج {self.made}", group=group)
            for ended in (None, now):
                Stockout.objects.create(branch=branch, product=product, product_name=product.name, reported_by=user,
                                        ended_at=ended, ended_by=user if ended else None)
            for ended in (None, now):
                Stoppage.objects.create(branch=branch, reason_name="قطع كهرباء", started_at=now, created_by=user,
                                        ended_at=ended, ended_by=user if ended else None)
                if ended or not Stoppage.objects.filter(branch=None, ended_at=None).exists():
                    Stoppage.objects.create(started_at=now, ended_at=ended, created_by=user)   # the call centre's
            self.add_bread(branch, user, today)
            Notification.objects.create(user=self.boss, text="تنبيه", url="/")
            GuideVideo.objects.create(title=f"فيديو {self.made}", file="guides/x.mp4", jobs=["admin", "inspector"],
                                      for_job=self.made % 2 == 0, seconds=60)
            Passkey.objects.create(user=self.boss, credential=f"key-{self.made}", public_key="x", device="iPhone · Safari")

    def pages(self):
        """Every page that opens without a number, or with the first report's (a complaint, claim … with it)."""
        for name in sorted(set(PAGES) - {"login"}):
            for args in ([], [self.first]):
                try:
                    yield name, reverse(name, args=args)
                    break
                except NoReverseMatch:
                    continue

    def add_bread(self, branch, user, today):
        """Bread orders: the fixed schedule, and what the branch asked for tomorrow."""
        now = timezone.now()
        bread = BreadType.objects.first()
        for bakery_round in BakeryRound.objects.all():
            for day in range(7):
                BreadStanding.objects.create(round=bakery_round, branch=branch, bread=bread, weekday=day, quantity=10)
            batch, _ = BakeryBatch.objects.get_or_create(round=bakery_round, day=today + datetime.timedelta(days=1),
                                                         defaults={"deliver_at": now, "deadline_at": now})
            order = BreadOrder.objects.create(batch=batch, branch=branch, saved_by=user, saved_at=now)
            order.lines.create(bread=bread, bread_name=bread.name, unit=bread.unit, quantity=20, standing=10)

    def count(self):
        """{page: how many queries it made} for the logged-in person."""
        out = {}
        for name, url in self.pages():
            with CaptureQueriesContext(connection) as made:
                r = self.client.get(url)
            if r.status_code == 200 and not r.streaming:
                out[name] = len(made)
        return out

    def check(self, role):
        self.add(3)
        self.first = Evaluation.objects.order_by("pk").first().pk
        person = self.boss
        if role != "admin":
            person = User.objects.create_user("me")
            Profile.objects.create(user=person, role=role).branches.set(Branch.objects.all())
        self.client.force_login(person)
        self.count()   # warm: what is read once per process
        few = self.count()
        self.add(MORE)
        if role != "admin":
            person.profile.branches.set(Branch.objects.all())
        many = self.count()
        self.assertGreater(len(many), 10)
        grew = {name: f"{few[name]} → {n}" for name, n in many.items() if name in few and n > few[name] + ROOM}
        self.assertEqual(grew, {}, f"these pages ask the database once per row ({role})")


# a class for each job, so they run side by side with --parallel
class AdminQueryTests(Growth, TestCase):
    def test_no_page_asks_once_per_row(self):
        self.check("admin")


class QualityManagerQueryTests(Growth, TestCase):
    def test_no_page_asks_once_per_row(self):
        self.check("quality_manager")


class BranchManagerQueryTests(Growth, TestCase):
    def test_no_page_asks_once_per_row(self):
        self.check("branch_manager")


class SupervisorQueryTests(Growth, TestCase):
    def test_no_page_asks_once_per_row(self):
        self.check("inspector")


class PageMemoTests(TestCase):
    def test_nothing_is_kept_outside_a_page(self):
        answers = iter([1, 2])
        self.assertEqual([once("x", lambda: next(answers)) for _ in range(2)], [1, 2])

    def test_a_changed_setting_shows_on_the_next_page(self):
        from .. import workflow
        self.client.force_login(User.objects.create_superuser("boss", "", "x"))
        for on in (True, False):
            ApprovalPolicy.objects.update_or_create(kind="quality", defaults={"enabled": on})
            self.client.get(reverse("approvals"))
            self.assertEqual(workflow.active("quality"), on)
