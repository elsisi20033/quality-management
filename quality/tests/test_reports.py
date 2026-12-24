"""The reports: list, sorting, PDF / Excel, photos, deleting and the trash, history and dates."""
import datetime
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    Branch,
    Evaluation,
    EvaluationLine,
    LinePhoto,
    Profile,
)
from .helpers import (  # noqa: F401  (run before / after this file's tests)
    TMP_MEDIA,
    LoggedIn,
    big_photo,
    make_item,
    setUpModule,
    tearDownModule,
)
from .test_entry import EntryTests


class MonthCardsTests(TestCase):
    def setUp(self):
        from django.utils import timezone
        self.today = timezone.localdate()
        self.gom = Branch.objects.create(name="البستان", order=1)
        self.shorouk = Branch.objects.create(name="الشروق", order=2)
        make_item("بند", 2)
        first = self.today.replace(day=1)
        Evaluation.objects.create(branch=self.gom, date=first)
        if self.today != first:
            Evaluation.objects.create(branch=self.gom, date=self.today)
        Evaluation.objects.create(branch=self.gom, date=first - datetime.timedelta(days=1))  # last month: ignored
        self.expected = 1 if self.today == first else 2

    def cards(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("entry")).context["month_cards"]

    def test_counts_current_month_only(self):
        cards = self.cards(User.objects.create_superuser("a", "", "x"))
        self.assertEqual([(c["branch"].name, c["count"]) for c in cards],
                         [("البستان", self.expected), ("الشروق", 0)])

    def test_inspector_sees_only_his_branches(self):
        u = User.objects.create_user("i", password="x")
        Profile.objects.create(user=u, role="inspector").branches.set([self.shorouk])
        self.assertEqual([c["branch"].name for c in self.cards(u)], ["الشروق"])


class ReportTests(LoggedIn):
    def setUp(self):
        self.br = Branch.objects.create(name="البستان")
        self.other = Branch.objects.create(name="الشروق")
        self.temp = make_item("هل يتم الالتزام بدرجات الحرارة ؟", 10, "سلامة", 1)
        self.temp.short_name = "حرارة التبريد"; self.temp.save()
        self.hood = make_item("هل فلاتر الهود نظيفة ؟", 4, "نظافة", 2)
        self.desk = make_item("هل الكاشير بيرحب ؟", 6, "خدمة", 3)

    def visit(self, branch, day, temp, hood, desk, note=""):
        e = Evaluation.objects.create(branch=branch, date=datetime.date(2026, 11, day), created_by=self.admin_user)
        for item, r in ((self.temp, temp), (self.hood, hood), (self.desk, desk)):
            e.lines.create(item=item, section=item.section, item_name=item.name, rating=r,
                           max_score=item.scopes.get().max_score, note=note if r < 2 else "", problem=r < 2)
        return e

    def test_statuses_recurring_improved_open(self):
        from ..report import branch_report
        evs = [self.visit(self.br, 3, 0, 1, 2), self.visit(self.br, 12, 1, 2, 2), self.visit(self.br, 25, 0, 2, 1, "اتكرر")]
        r = branch_report(self.br, evs)
        status = {p["label"]: (p["status"], p["times"], p["trail"]) for p in r["problems"]}
        self.assertEqual(status["حرارة التبريد"], ("recurring", 3, [0, 1, 0]))
        self.assertEqual(status["فلاتر الهود نظيفة"][0], "improved")       # auto short label
        self.assertEqual(status["الكاشير بيرحب"][:2], ("open", 1))
        self.assertEqual([p["label"] for p in r["problems"]][0], "حرارة التبريد")  # recurring first
        s = r["s"]
        self.assertEqual((s["visits"], s["first"], s["last"]), (3, Decimal("40.0"), Decimal("35.0")))
        self.assertEqual(s["delta"], Decimal("-5.0"))
        self.assertEqual(r["problems"][0]["last_note"], "اتكرر")
        self.assertEqual([x["name"] for x in r["sections"]], ["سلامة", "نظافة", "خدمة"])

    def test_pdf_endpoint_filters_period_and_branch(self):
        self.visit(self.br, 3, 0, 2, 2)
        self.visit(self.br, 20, 2, 2, 2)
        self.visit(self.other, 5, 0, 0, 0)
        r = self.client.get(reverse("report_pdf"), {"branch": self.br.pk, "from": "2026-11-10", "to": "2026-11-30"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        ctx_reports = r.context["reports"]
        self.assertEqual([(x["branch"].name, x["s"]["visits"]) for x in ctx_reports], [("البستان", 1)])

    def test_pdf_respects_branch_scope(self):
        self.visit(self.br, 3, 0, 2, 2)
        self.visit(self.other, 5, 0, 0, 0)
        u = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=u, role="branch_manager").branches.set([self.other])
        self.client.force_login(u)
        r = self.client.get(reverse("report_pdf"), {"from": "2026-11-01", "to": "2026-11-30"})
        self.assertEqual([x["branch"].name for x in r.context["reports"]], ["الشروق"])
        r = self.client.get(reverse("report_pdf"), {"branch": self.br.pk, "from": "2026-11-01", "to": "2026-11-30"})
        self.assertEqual(r.context["reports"], [])

    def test_cross_branch_problems(self):
        self.visit(self.br, 3, 0, 2, 2)
        self.visit(self.other, 5, 1, 2, 2)
        r = self.client.get(reverse("report_pdf"), {"from": "2026-11-01", "to": "2026-11-30"})
        self.assertEqual([c["label"] for c in r.context["cross"]], ["حرارة التبريد"])


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ReportPhotosTests(LoggedIn):
    def test_problem_photos_in_pdf(self):
        br = Branch.objects.create(name="البستان")
        a = make_item("حرارة الثلاجة", 5)
        ok = make_item("نظافة", 5)
        self.client.post(reverse("entry"), {"branch": br.pk, "date": "2026-11-20", f"item_{a.pk}": "0",
                                            f"item_{ok.pk}": "2", f"note_{a.pk}": "الفريزر -10",
                                            f"photo_{a.pk}": [big_photo(size=(900, 600))],
                                            f"photo_{ok.pk}": [big_photo(size=(300, 300))]})
        r = self.client.get(reverse("report_pdf"), {"from": "2026-11-01", "to": "2026-11-30"})
        rep = r.context["reports"][0]
        self.assertEqual([p["label"] for p in rep["photo_problems"]], ["حرارة الثلاجة"])  # compliant item's photo not shown
        ph = rep["photo_problems"][0]["photos"][0]
        self.assertTrue(ph["src"].startswith("file://") and Path(ph["src"][7:]).exists())
        self.assertIn(b"/Subtype /Image", r.content)
        # deleting the photo removes its cached thumbnail too
        with self.captureOnCommitCallbacks(execute=True):   # the files go once the delete is saved
            LinePhoto.objects.all().delete()
        self.assertFalse(Path(ph["src"][7:]).exists())

    def test_long_note_shown_in_full_in_pdf(self):
        br = Branch.objects.create(name="البستان")
        a = make_item("حرارة الثلاجة", 5)
        long_note = "ترك سكويزارات الصوصات خارج الثلاجه في درجة حرارة الغرفه " * 4 + "نهاية الملاحظة"
        self.client.post(reverse("entry"), {"branch": br.pk, "date": "2026-11-20", f"item_{a.pk}": "0",
                                            f"note_{a.pk}": long_note,
                                            f"photo_{a.pk}": [big_photo(size=(600, 400))]})
        from django.template.loader import render_to_string

        r = self.client.get(reverse("report_pdf"), {"from": "2026-11-01", "to": "2026-11-30"})
        ctx = r.context[0] if isinstance(r.context, list) else r.context   # the page and its included style
        html = render_to_string("quality/report_pdf.html", ctx.flatten())
        self.assertEqual(html.count("نهاية الملاحظة"), 2)   # problems table + photo caption, not cut


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class EvaluationDeleteTests(LoggedIn):
    def setUp(self):
        self.br = Branch.objects.create(name="البستان")
        self.item = make_item("بند", 2)
        self.client.post(reverse("entry"), {"branch": self.br.pk, "date": "2026-11-20", f"item_{self.item.pk}": "0",
                                            f"note_{self.item.pk}": "ملاحظة",
                                            f"photo_{self.item.pk}": [big_photo(size=(400, 300))]})
        self.e = Evaluation.objects.get()

    def as_role(self, role, branches=()):
        u = User.objects.create_user(f"u_{role}", password="x")
        Profile.objects.create(user=u, role=role).branches.set(branches)
        self.client.force_login(u)

    def test_delete_moves_to_trash_and_hides_everywhere(self):
        page = self.client.get(reverse("detail", args=[self.e.pk]))
        self.assertContains(page, "مسح التقييم")
        r = self.client.post(reverse("evaluation_delete", args=[self.e.pk]), follow=True)
        self.assertRedirects(r, reverse("list"))
        self.assertContains(r, "اتمسح تقييم")
        self.assertNotContains(r, "يرجّعه")
        self.assertFalse(Evaluation.objects.exists())
        e = Evaluation.all_objects.get()
        self.assertEqual((e.deleted_by, e.deleted_by_label), (self.admin_user, "boss"))
        self.assertTrue(EvaluationLine.objects.exists())
        self.assertTrue(Path(LinePhoto.objects.get().image.path).exists())   # files kept for restoring
        self.assertNotContains(self.client.get(reverse("list")), "البستان — ")
        from ..dashboard import load_visits
        self.assertEqual(len(load_visits([self.br.pk], datetime.date(2026, 1, 1), datetime.date(2026, 12, 31))), 0)

    def test_quality_manager_can_delete(self):
        self.as_role("quality_manager")
        self.client.post(reverse("evaluation_delete", args=[self.e.pk]))
        self.assertFalse(Evaluation.objects.exists())
        self.assertTrue(Evaluation.all_objects.filter(pk=self.e.pk).exists())

    def test_other_roles_cannot_delete_or_see_button(self):
        for role, branches in (("inspector", [self.br]), ("branch_manager", [self.br]), ("viewer", [])):
            self.as_role(role, branches)
            self.assertNotContains(self.client.get(reverse("detail", args=[self.e.pk])), "مسح التقييم")
            self.assertEqual(self.client.post(reverse("evaluation_delete", args=[self.e.pk])).status_code, 403, role)
        self.assertTrue(Evaluation.objects.filter(pk=self.e.pk).exists())

    def test_get_does_not_delete(self):
        self.client.get(reverse("evaluation_delete", args=[self.e.pk]))
        self.assertTrue(Evaluation.objects.filter(pk=self.e.pk).exists())


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class TrashTests(LoggedIn):
    """Deleted evaluations: the system admin is told and can restore them or delete them for good."""

    setUp, as_role = EvaluationDeleteTests.setUp, EvaluationDeleteTests.as_role

    def delete_as_qm(self):
        from ..models import Notification
        qm = User.objects.create_user("qm", password="x", first_name="سارة")
        Profile.objects.create(user=qm, role="quality_manager")
        self.client.force_login(qm)
        self.client.post(reverse("evaluation_delete", args=[self.e.pk]))
        self.client.force_login(self.admin_user)
        return qm, Notification

    def test_admin_is_notified(self):
        qm, Notification = self.delete_as_qm()
        n = Notification.objects.get()
        self.assertEqual(n.user, self.admin_user)
        self.assertIn("سارة مسح تقييم البستان", n.text)
        self.assertEqual(n.url, reverse("trash"))
        self.assertFalse(Notification.objects.filter(user=qm).exists())   # QM has no trash cap
        self.assertContains(self.client.get(reverse("home"), follow=True), 'class="num">1</b>')
        page = self.client.get(reverse("notifications"))
        self.assertContains(page, "سارة مسح تقييم")
        self.assertTrue(Notification.objects.filter(read=False).exists())   # seeing the list doesn't mark it read
        self.assertRedirects(self.client.get(reverse("notification_open", args=[n.pk])), reverse("trash"))
        self.assertFalse(Notification.objects.filter(read=False).exists())   # opening it does

    def test_admin_deleting_is_not_notified_of_own_delete(self):
        from ..models import Notification
        self.client.post(reverse("evaluation_delete", args=[self.e.pk]))
        self.assertFalse(Notification.objects.exists())

    def test_trash_lists_and_restore_brings_it_back(self):
        self.delete_as_qm()
        page = self.client.get(reverse("trash"))
        self.assertContains(page, "البستان")
        self.assertContains(page, "سارة")
        detail = self.client.get(reverse("detail", args=[self.e.pk]))
        self.assertContains(detail, "استرجاع التقييم")
        self.assertNotContains(detail, "id=\"delEval\"")
        r = self.client.post(reverse("evaluation_restore", args=[self.e.pk]), follow=True)
        self.assertRedirects(r, reverse("detail", args=[self.e.pk]))
        e = Evaluation.objects.get()
        self.assertIsNone(e.deleted_at)
        kinds = [c.details[0]["kind"] for c in e.changes.order_by("id") if c.details]
        self.assertEqual(kinds[-2:], ["deleted", "restored"])

    def test_restore_refused_when_same_day_taken(self):
        self.delete_as_qm()
        self.client.post(reverse("entry"), {"branch": self.br.pk, "date": "2026-11-20", f"item_{self.item.pk}": "2"})
        self.assertEqual(Evaluation.objects.count(), 1)   # a new evaluation on the same day is allowed
        r = self.client.post(reverse("evaluation_restore", args=[self.e.pk]), follow=True)
        self.assertContains(r, "مينفعش يرجع")
        self.assertIsNotNone(Evaluation.all_objects.get(pk=self.e.pk).deleted_at)

    def test_purge_deletes_files(self):
        self.delete_as_qm()
        path = Path(LinePhoto.objects.get().image.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("evaluation_purge", args=[self.e.pk]))
        self.assertFalse(Evaluation.all_objects.exists())
        self.assertFalse(path.exists())

    def test_only_trash_cap_sees_trash(self):
        self.delete_as_qm()
        for role in ("quality_manager", "inspector", "viewer"):
            self.as_role(role, [self.br])
            self.assertEqual(self.client.get(reverse("trash")).status_code, 403, role)
            self.assertEqual(self.client.post(reverse("evaluation_restore", args=[self.e.pk])).status_code, 403, role)
            self.assertEqual(self.client.get(reverse("detail", args=[self.e.pk])).status_code, 404, role)
            User.objects.filter(username=f"u_{role}").delete()
        self.assertTrue(Evaluation.all_objects.filter(pk=self.e.pk, deleted_at__isnull=False).exists())

    def test_deleted_photos_hidden_from_others(self):
        self.as_role("quality_manager")
        url = LinePhoto.objects.get().image.url
        self.client.post(reverse("evaluation_delete", args=[self.e.pk]))
        self.assertEqual(self.client.get(url).status_code, 404)


class HistoryTests(LoggedIn):
    """Edit footprint: who changed what (old -> new), visible to admin + quality manager only."""

    setUp, post = EntryTests.setUp, EntryTests.post

    def test_create_then_edit_logs_diff(self):
        from ..models import EvaluationChange
        self.post(2, 1, 0)
        self.post(2, 1, 0)  # no change -> no extra entry
        self.post(0, 1, 2, notes="باب مكسور", **{f"note_{self.a.pk}": "وسخ"})
        e = Evaluation.objects.get()
        created, edit = sorted(EvaluationChange.objects.filter(evaluation=e), key=lambda c: c.id)
        self.assertEqual(EvaluationChange.objects.count(), 2)
        self.assertTrue(created.created)
        self.assertEqual(created.new_percent, Decimal("60.0"))
        self.assertEqual(edit.old_percent, Decimal("60.0"))
        self.assertEqual(edit.new_percent, Decimal("40.0"))  # 0 + 2 + 6 of 20
        got = {(d["kind"], d["item"]): (d["old"], d["new"]) for d in edit.details}
        self.assertEqual(got[("rating", "بند أ")], (2, 0))
        self.assertEqual(got[("rating", "بند ج")], (0, 2))
        self.assertEqual(got[("note", "بند أ")], ("", "وسخ"))
        self.assertEqual(got[("notes", "")], ("", "باب مكسور"))
        self.assertNotIn(("rating", "بند ب"), got)
        self.assertEqual(edit.user_label, "boss")

    def test_history_visible_only_to_audit_roles(self):
        self.post(2, 1, 0)
        self.post(1, 1, 0)
        e = Evaluation.objects.get()
        url = reverse("detail", args=[e.pk])
        self.assertContains(self.client.get(url), "سجل التعديلات")
        for role, visible in (("quality_manager", True), ("inspector", False), ("viewer", False)):
            u = User.objects.create_user(f"u_{role}", password="x")
            Profile.objects.create(user=u, role=role, all_branches=True)
            self.client.force_login(u)
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            (self.assertContains if visible else self.assertNotContains)(r, "سجل التعديلات")


class ExcelExportTests(LoggedIn):
    def setUp(self):
        self.b1 = Branch.objects.create(name="فرع 1")
        self.b2 = Branch.objects.create(name="فرع 2")
        self.a = make_item("بند أ", "10", "س1", 1)
        self.b = make_item("بند ب", "10", "س1", 2)
        for br, ra in ((self.b1, 0), (self.b2, 2)):
            self.client.post(reverse("entry"), {"branch": br.pk, "date": "2026-11-10",
                                                f"item_{self.a.pk}": str(ra), f"item_{self.b.pk}": "1",
                                                f"note_{self.a.pk}": "وسخ" if ra == 0 else "",
                                                f"note_{self.b.pk}": "نص نص"})

    def load(self, **params):
        import io as _io

        from openpyxl import load_workbook
        r = self.client.get(reverse("report_xlsx"), {"from": "2026-11-01", "to": "2026-11-30", **params})
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        return load_workbook(_io.BytesIO(r.content))

    def test_sheets_and_values(self):
        wb = self.load()
        self.assertEqual(wb.sheetnames, ["ملخص الفروع", "الزيارات", "المشاكل", "تفاصيل البنود", "عن التقرير"])
        visits = list(wb["الزيارات"].iter_rows(min_row=2, values_only=True))
        self.assertEqual(sorted((v[1], v[4]) for v in visits), [("فرع 1", 25.0), ("فرع 2", 75.0)])
        problems = {(p[0], p[2]): p for p in wb["المشاكل"].iter_rows(min_row=2, values_only=True)}
        self.assertEqual(problems[("فرع 1", "بند أ")][7], "وسخ")
        self.assertEqual(len(list(wb["تفاصيل البنود"].iter_rows(min_row=2))), 4)
        self.assertTrue(wb["الزيارات"].sheet_view.rightToLeft)

    def test_every_role_scoped_to_its_branches(self):
        u = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=u, role="branch_manager").branches.set([self.b1])
        self.client.force_login(u)
        wb = self.load()
        self.assertEqual([v[1] for v in wb["الزيارات"].iter_rows(min_row=2, values_only=True)], ["فرع 1"])
        wb = self.load(branch=self.b2.pk)  # not theirs -> nothing
        self.assertEqual(len(list(wb["الزيارات"].iter_rows(min_row=2))), 0)
        self.assertContains(self.client.get(reverse("list")), "إكسيل")


class ListSortTests(LoggedIn):
    def setUp(self):
        from ..models import Evaluation as E
        names = ["النخيل", "الإنتاج", "الشروق", "البستان"]
        for i, n in enumerate(names):
            E.objects.create(branch=Branch.objects.create(name=n), date=datetime.date(2026, 11, 1 + i))

    def order(self, sort):
        r = self.client.get(reverse("list"), {"sort": sort} if sort else {})
        return [row[0].branch.name for row in r.context["rows"]]

    def test_sorts(self):
        self.assertEqual(self.order(None), ["البستان", "الشروق", "الإنتاج", "النخيل"])   # newest first
        self.assertEqual(self.order("old"), ["النخيل", "الإنتاج", "الشروق", "البستان"])
        self.assertEqual(self.order("branch"), self.order(None))  # branch-name sort was removed
        self.assertEqual(self.order("bogus"), self.order(None))


class ChangeDateAndHelpTests(LoggedIn):
    def setUp(self):
        self.br = Branch.objects.create(name="فرع 1")
        self.e = Evaluation.objects.create(branch=self.br, date=datetime.date(2026, 11, 10))
        self.other = Evaluation.objects.create(branch=self.br, date=datetime.date(2026, 11, 12))

    def move(self, d):
        return self.client.post(reverse("evaluation_change_date", args=[self.e.pk]), {"date": d})

    def test_change_date_logged(self):
        from ..models import EvaluationChange
        self.move("2026-11-11")
        self.e.refresh_from_db()
        self.assertEqual(self.e.date, datetime.date(2026, 11, 11))
        ch = EvaluationChange.objects.get(evaluation=self.e)
        self.assertEqual(ch.details, [{"kind": "date", "section": "", "item": "",
                                       "old": "2026-11-10", "new": "2026-11-11"}])
        self.assertContains(self.client.get(reverse("detail", args=[self.e.pk])), "تاريخ الزيارة")

    def test_change_date_rejects_taken_future_and_bad(self):
        for d in ("2026-11-12", "2999-01-01", "nope"):
            self.move(d)
            self.e.refresh_from_db()
            self.assertEqual(self.e.date, datetime.date(2026, 11, 10), d)

    def test_only_admin_and_quality_manager(self):
        for role, allowed in (("quality_manager", True), ("inspector", False), ("viewer", False),
                              ("branch_manager", False)):
            u = User.objects.create_user(f"u_{role}", password="x")
            Profile.objects.create(user=u, role=role, all_branches=True)
            self.client.force_login(u)
            r = self.move("2026-11-09")
            self.e.refresh_from_db()
            self.assertEqual(self.e.date == datetime.date(2026, 11, 9), allowed, role)
            if not allowed:
                self.assertEqual(r.status_code, 403)
            self.assertEqual("تغيير التاريخ" in self.client.get(reverse("detail", args=[self.e.pk])).content.decode(),
                             allowed, role)
            self.e.date = datetime.date(2026, 11, 10)
            self.e.save()

    def test_help_page_follows_role(self):
        r = self.client.get(reverse("help"))
        self.assertContains(r, "شرح النظام")
        self.assertContains(r, 'id="users"')
        u = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=u, role="quality_manager", all_branches=True)
        self.client.force_login(u)
        r = self.client.get(reverse("help"))
        for sec in ('id="evaluate"', 'id="manage"', 'id="setup"', "تغيير تاريخ الزيارة", "سجل التعديلات"):
            self.assertContains(r, sec)
        self.assertNotContains(r, 'id="users"')
        u2 = User.objects.create_user("vw", password="x")
        Profile.objects.create(user=u2, role="viewer", all_branches=True)
        self.client.force_login(u2)
        r = self.client.get(reverse("help"))
        self.assertNotContains(r, 'id="manage"')
        self.assertNotContains(r, 'id="evaluate"')
        self.assertContains(r, "تغيير كلمة السر")


class PhotoFileModeTests(TestCase):
    """nginx sends the photos as another user: a folder or photo written as 700 / 600 answers 403 to everyone."""

    def test_saved_photo_is_readable_by_nginx_even_with_a_strict_umask(self):
        import os
        import stat

        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage
        root = tempfile.mkdtemp(prefix="quality-test-mode-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        old = os.umask(0o077)
        try:
            with override_settings(MEDIA_ROOT=root):
                name = default_storage.save("photos/2026/12/x.jpg", ContentFile(b"jpeg"))
        finally:
            os.umask(old)
        mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)  # noqa: E731
        self.assertEqual(oct(mode(os.path.join(root, "photos", "2026", "12"))), oct(0o755))
        self.assertEqual(oct(mode(os.path.join(root, "photos"))), oct(0o755))
        self.assertEqual(oct(mode(os.path.join(root, name))), oct(0o644))
