"""«توجيه وتقرير الصيانة» (quality/maint/): sorting the problems on maintenance into structural work and work inside the
branch, their numbers on the page, the PDF, who may do that, and the settings."""
import importlib
from unittest import mock

from django.apps import apps
from django.test import override_settings
from django.urls import reverse

from .. import claims, maint
from ..models import (Branch, Claim, ClaimSettings, CorrectiveAction, DeletedRecord, Evaluation, EvaluationLine, LinePhoto,
                      MaintenanceType, Role)
from ..permissions import forget_roles
from .helpers import TMP_MEDIA, _jpeg, setUpModule, tearDownModule  # noqa: F401
from .test_claims import ClaimSetup

FULL = ["claim.view", "claim_work.edit", "view_all", "maint.view", "maint.edit", "export.view", "report.maintenance.view"]


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class MaintSetup(ClaimSetup):
    def setUp(self):
        super().setUp()
        self.allow(FULL)
        self.structural = MaintenanceType.objects.get(name="صيانة إنشائية")
        self.inside = MaintenanceType.objects.get(name="صيانة داخل الفرع")

    def allow(self, caps):
        Role.objects.filter(code="maint").update(caps=caps)
        forget_roles()

    def make_line(self, date=None, note="السقف واقع", item=None, branch=None, **fields):
        """A problem found in an approved maintenance visit, waiting for its corrective action."""
        e = Evaluation.objects.create(branch=branch or self.branch, kind="maintenance", date=date or self.date,
                                      created_by=self.insp, status="capa")
        line = EvaluationLine.objects.create(evaluation=e, item=item, item_name="هل السقف بحالة جيدة؟", max_score=2,
                                             rating=0, problem=True, note=note, **fields)
        CorrectiveAction.objects.create(evaluation=e, line=line)
        return line

    def sort(self, who=None, **data):
        self.client.force_login(who or self.maint)
        return self.client.post(reverse("maint_sort"), data)

    def page(self, query="", who=None):
        self.client.force_login(who or self.maint)
        return self.client.get(reverse("maint") + query)

    def pdf_html(self, query=""):
        """What the PDF is made from."""
        self.client.force_login(self.maint)
        with mock.patch("quality.pdf.make", side_effect=lambda html, base: html.encode()):
            return self.client.get(reverse("maint_pdf") + query).content.decode()


class SortingTests(MaintSetup):
    def test_the_manager_sorts_a_claim_and_a_visits_item(self):
        c, line = self.make_claim(), self.make_line()
        self.assertContains(self.page(), "السقف واقع")
        self.sort(**{f"t-c{c.pk}": self.inside.pk, f"was-c{c.pk}": "", f"t-l{line.pk}": self.structural.pk})
        c.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual((c.maint_type, line.maint_type), (self.inside, self.structural))
        self.assertTrue(c.events.filter(text__contains="صيانة داخل الفرع", user=self.maint).exists())
        shown = self.page(f"?type={self.structural.pk}")
        self.assertContains(shown, "السقف واقع")
        self.assertNotContains(shown, "مش بتسقّع")
        self.assertEqual([t["count"] for t in shown.context["tiles"]], [1, 1, 0])

    def test_a_page_left_open_doesnt_undo_what_somebody_else_picked(self):
        c = self.make_claim()
        Claim.objects.filter(pk=c.pk).update(maint_type=self.structural)
        self.sort(**{f"t-c{c.pk}": self.inside.pk, f"was-c{c.pk}": self.inside.pk})   # nothing changed on this page
        c.refresh_from_db()
        self.assertEqual(c.maint_type, self.structural)

    def test_from_the_claims_own_page(self):
        c = self.make_claim()
        self.client.force_login(self.maint)
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), f"t-c{c.pk}")
        r = self.sort(claim=c.pk, **{f"t-c{c.pk}": self.structural.pk})
        self.assertRedirects(r, reverse("claim_detail", args=[c.pk]))
        self.client.force_login(self.bm)
        shown = self.client.get(reverse("claim_detail", args=[c.pk]))
        self.assertContains(shown, "صيانة إنشائية")
        self.assertNotContains(shown, f"t-c{c.pk}")

    def test_only_with_the_permission(self):
        c = self.make_claim()
        self.allow([cap for cap in FULL if cap != "maint.edit"])
        self.assertNotContains(self.page(), f"t-c{c.pk}")
        self.assertEqual(self.sort(**{f"t-c{c.pk}": self.inside.pk}).status_code, 403)
        self.assertEqual(self.page(who=self.bm).status_code, 403)
        self.allow([cap for cap in FULL if cap != "export.view"])
        self.assertEqual(self.client.get(reverse("maint_pdf")).status_code, 403)

    def test_only_problems_this_person_sees(self):
        """A manager of some branches can't sort another branch's problem by sending its key."""
        c = self.make_claim()
        self.allow([cap for cap in FULL if cap != "view_all"])
        self.maint.profile.branches.set([Branch.objects.create(name="فرع تاني")])
        self.assertNotContains(self.page(), "مش بتسقّع")
        self.sort(**{f"t-c{c.pk}": self.inside.pk})
        c.refresh_from_db()
        self.assertIsNone(c.maint_type)


class FoundTests(MaintSetup):
    def found(self):
        return maint.problems(self.maint)

    def test_only_what_still_waits_on_maintenance(self):
        c = self.make_claim()
        self.assertEqual(len(self.found()), 1)
        claims.work(c, self.maint, "fixed")
        self.assertEqual(self.found(), [])

    def test_staff_claims_never_show(self):
        c = self.make_claim(kind="staff")
        Claim.objects.filter(pk=c.pk).update(dept=self.dept, state="new")
        self.assertEqual(self.found(), [])

    def test_a_claim_confirmed_in_a_visit_shows_once(self):
        c = self.make_claim()
        self.make_line(claim=c)
        self.assertEqual([p.key for p in self.found()], [f"c{c.pk}"])

    def test_an_item_found_in_two_visits_shows_once_as_the_newest_found_it(self):
        import datetime
        self.make_line(date=self.date - datetime.timedelta(days=7), item=self.a, note="قديمة")
        new = self.make_line(item=self.a, note="جديدة")
        self.assertEqual([p.record for p in self.found()], [new])

    def test_a_repeated_problem_takes_last_times_type_unless_switched_off(self):
        import datetime
        self.make_line(date=self.date - datetime.timedelta(days=7), item=self.a, maint_type=self.structural)
        self.make_line(item=self.a)
        [p] = self.found()
        self.assertEqual((p.type, p.remembered), (self.structural, True))
        ClaimSettings.objects.update(sort_remember=False)
        [p] = self.found()
        self.assertEqual((p.type, p.remembered), (None, False))

    def test_the_photo_opens_for_the_manager_without_the_report(self):
        """An item of a quality report sent to maintenance: they don't open the report, but see its problem here."""
        from django.utils import timezone
        self.allow([*FULL, "dept_items.view"])
        line = self.make_line()
        photo = LinePhoto.objects.create(line=line, image=_jpeg())
        Evaluation.objects.update(kind="quality")
        self.client.force_login(self.maint)
        self.assertEqual(self.client.get(photo.image.url).status_code, 404)
        CorrectiveAction.objects.update(dept=self.dept, dept_at=timezone.now())
        self.assertEqual(self.client.get(photo.image.url).status_code, 200)
        self.assertContains(self.page(), photo.image.url)


class ReportTests(MaintSetup):
    def test_one_type_with_its_branch_problem_day_and_photos(self):
        line = self.make_line(maint_type=self.structural)
        LinePhoto.objects.create(line=line, image=_jpeg())
        self.make_claim()
        html = self.pdf_html(f"?type={self.structural.pk}")
        for text in ("تقرير صيانة إنشائية", self.branch.name, "السقف واقع", f"{self.date.day}/{self.date.month}/{self.date.year}", "thumbs/"):
            self.assertIn(text, html)
        self.assertNotIn("مش بتسقّع", html)

    def test_the_branch_and_the_period(self):
        self.make_line()
        self.make_line(branch=Branch.objects.create(name="فرع تاني"), note="حيطة مشروخة")
        html = self.pdf_html(f"?branch={self.branch.pk}")
        self.assertIn("السقف واقع", html)
        self.assertNotIn("حيطة مشروخة", html)
        self.assertNotIn("السقف واقع", self.pdf_html("?to=2020-01-01"))
        self.assertIn("السقف واقع", self.pdf_html("?from=2020-02-31"))   # no such day: as if it was left out

    def test_a_real_pdf_in_the_background(self):
        from .. import exports
        LinePhoto.objects.create(line=self.make_line(), image=_jpeg())
        self.client.force_login(self.maint)
        with override_settings(EXPORT_THREADS=False):
            self.client.post(reverse("export_start"), {"source": "maint", "fmt": "pdf"})
            exports.work_now()
        job = self.maint.report_exports.get()
        self.assertEqual((job.status, job.error), ("done", ""))
        self.assertTrue(job.file.read().startswith(b"%PDF"))

    def test_its_settings(self):
        LinePhoto.objects.create(line=self.make_line(), image=_jpeg())
        ClaimSettings.objects.update(report_note="برجاء المعاينة", report_photos=0)
        html = self.pdf_html()
        self.assertIn("برجاء المعاينة", html)
        self.assertNotIn("thumbs/", html)
        ClaimSettings.objects.update(report_most=0)
        self.client.force_login(self.maint)
        self.assertRedirects(self.client.get(reverse("maint_pdf")), reverse("exports"))


class TypesTests(MaintSetup):
    def test_a_stopped_type_shows_only_where_it_is_used(self):
        self.make_line()
        MaintenanceType.objects.filter(pk=self.inside.pk).update(active=False)
        self.assertNotContains(self.page(), "صيانة داخل الفرع")

    def test_a_new_type_can_be_picked_and_a_deleted_one_comes_back(self):
        MaintenanceType.objects.create(name="تكييف وتبريد", order=3)
        self.make_line()
        self.assertContains(self.page(), "تكييف وتبريد")
        MaintenanceType.objects.get(name="تكييف وتبريد").delete()
        self.assertTrue(DeletedRecord.objects.filter(model="نوع صيانة").exists())

    def test_the_maintenance_manager_starts_with_the_permission(self):
        start = importlib.import_module("quality.migrations.0127_maintenance_types_start").start
        self.allow(["claim.view", "claim_work.edit"])
        MaintenanceType.objects.all().delete()
        start(apps, None)
        self.assertIn("maint.edit", Role.objects.get(code="maint").caps)
        self.assertNotIn("maint.edit", Role.objects.get(code="branch_manager").caps)
