"""Customer complaints: the settings lists, the form, the WhatsApp message, notifications, feedback / the branch's
corrective action, importing the sheet, the API and offline saving."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, Department, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintTests(LoggedIn):
    """Customer complaints: the settings lists (seeded by migration 0049), the form and its checks, the WhatsApp
    message, notifications to the department's jobs, feedback / the branch's corrective action, scoping."""

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        Branch.objects.create(name="المخزن", type="warehouse")

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        p = Profile.objects.create(user=u, role=role)
        p.branches.set(branches)
        return u

    def data(self, **extra):
        d = {"phone": "01000000055", "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
             "order_time": "23:39", "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع",
             "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس", "action": "إرسال النواقص",
             "reply": "تقبل الاعتذار", "compensated": "0"}
        d.update(extra)
        return d

    def test_seeded_lists_and_jobs(self):
        from ..models import ComplaintOption, ComplaintType, Role
        self.assertEqual(ComplaintType.objects.count(), 5)   # the test starter lists (starter_lists.py)
        food = ComplaintType.objects.get(name="سلامة غذاء")   # the quality supervisors decide (migration 0051)
        self.assertEqual((food.safety_pool, food.opens_capa), (True, False))
        self.assertIn("Talabat", ComplaintOption.objects.filter(kind="channel").values_list("name", flat=True))
        mgr = Role.objects.get(code="cs_manager")
        sup = Role.objects.get(code="cs_supervisor")
        self.assertEqual(mgr.name, "مدير قطاع خدمة العملاء")
        self.assertEqual(sup.parent_id, mgr.pk)
        cs = Department.objects.get(name="الكول سنتر")   # and the whole department: migration 0065
        self.assertEqual(Department.objects.get(name="الكول سنتر").complaint_roles,
                         ["cs_manager", "cs_supervisor", f"dept:{cs.pk}"])

    def test_settings_hub_groups(self):
        html = self.client.get(reverse("settings")).content.decode()
        for title in ("الفروع والتقارير", "الاعتماد والإجراء التصحيحي", "الشكاوى", "الموردين والاستلام",
                      "الناس والصلاحيات", "التنبيهات والتقارير الدورية", "شكل البرنامج والنظام"):
            self.assertIn(title, html)
        self.assertIn(reverse("complaint_settings"), html)
        bm = self.user("bm", "branch_manager", [self.bahr])
        self.client.force_login(bm)
        self.assertEqual(self.client.get(reverse("settings")).status_code, 403)

    def test_settings_pages_and_edits(self):
        from ..models import ComplaintCause, ComplaintOption, ComplaintType
        for tab in ("types", "resp", "channels", "actions", "comp", "follow"):
            self.assertEqual(self.client.get(reverse("complaint_settings") + f"?tab={tab}").status_code, 200)
        url = reverse("complaint_settings")
        self.client.post(url, {"tab": "channels", "what": "option", "kind": "channel", "action": "add", "name": "Instashop"})
        self.assertTrue(ComplaintOption.objects.filter(kind="channel", name="Instashop").exists())
        self.client.post(url, {"tab": "types", "what": "type", "action": "add", "name": "تغليف"})
        t = ComplaintType.objects.get(name="تغليف")
        self.client.post(url, {"tab": "types", "what": "cause", "type": t.pk, "action": "add", "name": "علبة مفتوحة"})
        self.assertTrue(ComplaintCause.objects.filter(type=t, name="علبة مفتوحة").exists())
        # a choice in use is stopped, not deleted
        self.client.post(reverse("complaint_new"), self.data())
        hotline = ComplaintOption.objects.get(kind="channel", name="Hotline")
        self.client.post(url, {"tab": "channels", "what": "option", "kind": "channel", "action": "delete", "pk": hotline.pk})
        hotline.refresh_from_db()
        self.assertFalse(hotline.active)
        # someone without the settings permission can't change them
        sup = self.user("sup", "cs_supervisor")
        self.client.force_login(sup)
        self.assertEqual(self.client.post(url, {"tab": "channels", "what": "option", "kind": "channel",
                                                "action": "add", "name": "X"}).status_code, 403)

    def test_new_complaint_message_and_notifications(self):
        from ..models import Complaint, Notification
        mgr = self.user("mgr", "cs_manager")
        sup = self.user("sup", "cs_supervisor")
        self.client.force_login(sup)
        r = self.client.post(reverse("complaint_new"), self.data(responsible="الكول سنتر", cause="خطأ في تسجيل الطلب"))
        c = Complaint.objects.get()
        self.assertRedirects(r, reverse("complaint_detail", args=[c.pk]) + "?new=1")
        self.assertEqual(c.date, timezone.localdate())
        self.assertEqual(c.department, "الكول سنتر")
        self.assertEqual(c.created_by, sup)
        # the department's people hear of it, not the one who recorded it
        self.assertTrue(Notification.objects.filter(user=mgr, url=reverse("complaint_detail", args=[c.pk])).exists())
        self.assertFalse(Notification.objects.filter(user=sup).exists())
        html = self.client.get(reverse("complaint_detail", args=[c.pk])).content.decode()
        self.assertIn("*شكوى عميل*", html)
        self.assertIn("*الفرع:* البحر", html)
        self.assertIn("11:39 PM", html)

    def test_form_checks(self):
        from ..models import Complaint
        bad = [
            {"phone": "1234"}, {"branch": ""}, {"channel": "Telegram"}, {"type": "مش موجود"},
            {"cause": "البرودة"},                       # a cause of another type
            {"responsible": "موظف فرع"},                # not allowed with «نقص عدد»
            {"details": ""}, {"reply": "تم إرضاؤه بالتعويض"},   # that reply means compensated
            {"compensated": "1"},                        # no compensation type
            {"compensated": "1", "comp_type": "استرجاع نقدي", "comp_cost": "0"},
        ]
        for extra in bad:
            r = self.client.post(reverse("complaint_new"), self.data(**extra))
            self.assertEqual(r.status_code, 200, extra)
        self.assertFalse(Complaint.objects.exists())
        # a warehouse isn't a branch customers complain about
        wh = Branch.objects.get(name="المخزن")
        self.client.post(reverse("complaint_new"), self.data(branch=wh.pk))
        self.assertFalse(Complaint.objects.exists())
        # free delivery keeps the delivery fee (migration 0052); Arabic digits and +20 phones are fine
        self.client.post(reverse("complaint_new"), self.data(phone="+20 ١٠٠٠٠٠٠٠٥٥", compensated="1",
                                                             comp_type="توصيل مجاني", comp_cost="50"))
        c = Complaint.objects.get()
        self.assertEqual((c.phone, c.compensated, c.comp_cost), ("01000000055", True, 50))

    def test_capa_feedback_and_scope(self):
        from ..models import Complaint, Notification
        bm = self.user("bm", "branch_manager", [self.bahr])
        other = self.user("bm2", "branch_manager", [self.shorouk])
        self.client.post(reverse("complaint_new"), self.data(type="سلامة غذاء", cause="جسم غريب",
                                                             responsible="الفرع - تجهيز"))
        c = Complaint.objects.get()
        self.assertEqual((c.safety, c.capa_required, c.stage[0]), (True, False, "safety"))
        self.assertTrue(Notification.objects.filter(user=bm).exists())
        self.assertFalse(Notification.objects.filter(user=other).exists())
        url = reverse("complaint_detail", args=[c.pk])
        # a quality supervisor finds the problem still there: the branch owes a corrective action
        self.client.force_login(self.user("qs", "inspector", [self.shorouk]))
        self.client.post(url, {"step": "safety", "safety_action": "زيارة الفرع", "safety_open": "1"})
        c.refresh_from_db()
        self.assertEqual((c.capa_required, c.stage[0]), (True, "capa"))
        # the other branch's manager can't see it
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(reverse("complaints")).status_code, 200)
        # the branch manager writes the corrective action; there's no review step any more
        self.client.force_login(bm)
        self.client.post(url, {"step": "capa", "capa_cause": "العجينة", "capa_action": "تدريب"})
        self.assertEqual(self.client.post(url, {"step": "review", "final_status": "تحميل"}).status_code, 403)
        c.refresh_from_db()
        self.assertEqual((c.capa_action, c.final_status, c.stage[0]), ("تدريب", "", "feedback"))
        self.assertNotContains(self.client.get(url), "حفظ المراجعة")
        self.client.force_login(self.admin_user)
        self.client.post(url, {"step": "feedback", "feedback": "العميل مش بيرد"})
        c.refresh_from_db()
        self.assertEqual((c.feedback, c.stage[0]), ("العميل مش بيرد", "done"))

    def test_list_lookup_export_and_delete(self):
        from ..models import Complaint
        self.client.post(reverse("complaint_new"), self.data())
        self.client.post(reverse("complaint_new"), self.data(branch=self.shorouk.pk, customer=""))
        self.assertEqual(Complaint.objects.count(), 1)   # a new complaint needs the customer's name
        self.client.post(reverse("complaint_new"), self.data(branch=self.shorouk.pk))
        self.assertEqual(Complaint.objects.count(), 2)
        j = self.client.get(reverse("complaint_lookup") + "?phone=01000000055").json()
        self.assertEqual((j["count"], j["name"]), (2, "علا"))
        r = self.client.get(reverse("complaints"))
        self.assertContains(r, "عملاء اشتكوا أكتر من مرة")
        r = self.client.get(reverse("complaints") + "?branch=%d&export=xlsx" % self.shorouk.pk)
        self.assertEqual(r["Content-Type"].split(";")[0],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        c = Complaint.objects.first()
        self.client.post(reverse("complaint_delete", args=[c.pk]))
        self.assertEqual(Complaint.objects.count(), 1)
        # the supervisor records but doesn't delete
        sup = self.user("sup", "cs_supervisor")
        self.client.force_login(sup)
        self.assertEqual(self.client.post(reverse("complaint_delete", args=[Complaint.objects.get().pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("complaint_new")).status_code, 200)

    def test_edit_keeps_stopped_choice(self):
        from ..models import Complaint, ComplaintOption
        self.client.post(reverse("complaint_new"), self.data(channel="Fast"))
        c = Complaint.objects.get()
        ComplaintOption.objects.filter(kind="channel", name="Fast").update(active=False)
        self.assertContains(self.client.get(reverse("complaint_edit", args=[c.pk])), 'value="Fast"')
        self.client.post(reverse("complaint_edit", args=[c.pk]), self.data(channel="Fast", details="تعديل",
                                                                          date=c.date.isoformat()))
        c.refresh_from_db()
        self.assertEqual((c.channel, c.details), ("Fast", "تعديل"))


class ComplaintImportTests(LoggedIn):
    """import_complaints: the old sheet (downloaded as Excel) into the app, fixing typed dates and names."""

    def sheet(self, rows):
        import tempfile
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Sheet1"
        ws.append(["التاريخ", "الفرع", "اسم العميل", "رقم العميل", "طريقة الطلب", "وقت تنفيذ الطلب", "وقت تلقي الشكوى",
                   "نوع المشكلة", "المسؤول", "السبب الاولي", "التفاصيل النصية للشكوى", "الإجراء المتخذ",
                   "الرد النهائي للعميل", "هل تم تعويض العميل؟", "نوع التعويض", "تكلفة التعويض", "شكوي موثقة",
                   "الحالة النهائية ", "فيد باك ومتابعه"])
        for r in rows:
            ws.append(r)
        f = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
        wb.save(f.name)
        self.addCleanup(__import__("os").unlink, f.name)
        return f.name

    def row(self, date, **kw):
        base = {"branch": "Bahr", "phone": "1000000055", "type": "نقص عدد", "resp": "الفرع- تجهيز",
                "details": "ناقص " + date, "otime": "2:02 AM",
                "cause": "خطأ موظف فرع", "cost": "44", "final": "تحميل", "feedback": "NO ANSWER"}
        base.update(kw)
        return [date, base["branch"], "علا", base["phone"], "Hotline", base["otime"], "9:6م", base["type"],
                base["resp"], base["cause"], base["details"], "إرسال النواقص", "تقبل الاعتذار", "نعم",
                "منتج بديل/مجاني", base["cost"], "TRUE", base["final"], base["feedback"]]

    def test_import_fixes_and_is_repeatable(self):
        import io
        from django.core.management import call_command
        from ..models import Complaint
        Branch.objects.create(name="البحر")
        path = self.sheet([self.row("02/11/2026"), self.row("03/11/2025"), self.row("11/07/2026"),
                           self.row("08/11/2026", phone="0502203208", branch="Mars")])
        out = io.StringIO()
        call_command("import_complaints", path, "--dry-run", stdout=out)
        self.assertFalse(Complaint.objects.exists())
        self.assertIn("Mars", out.getvalue())
        call_command("import_complaints", path, stdout=io.StringIO())
        dates = sorted(Complaint.objects.values_list("date", flat=True))
        self.assertEqual(dates, [datetime.date(2026, 11, 2), datetime.date(2026, 11, 3), datetime.date(2026, 11, 7)])
        c = Complaint.objects.get(date=datetime.date(2026, 11, 2))
        self.assertEqual((c.phone, c.responsible, c.department, c.feedback, c.final_status),
                         ("01000000055", "الفرع - تجهيز", "التشغيل", "العميل مش بيرد", "تحميل"))
        self.assertEqual((c.order_time, c.complaint_time), (datetime.time(2, 2), datetime.time(21, 6)))
        self.assertEqual((c.comp_cost, c.documented, c.imported, c.capa_required), (44, True, True, False))
        # again (a newer download): nothing twice; the unknown branch is named with --branch
        call_command("import_complaints", path, "--branch", "Mars=البحر", stdout=io.StringIO())
        self.assertEqual(Complaint.objects.count(), 4)
        self.assertEqual(Complaint.objects.get(details="ناقص 08/11/2026").phone, "0502203208")

    def imported(self, rows, *args):
        """Import these rows; the complaints made, by their details."""
        import io
        from django.core.management import call_command
        from ..models import Complaint
        call_command("import_complaints", self.sheet(rows), *args, stdout=io.StringIO())
        return {c.details: c for c in Complaint.objects.filter(imported=True)}

    def test_import_final_status_cost_and_cause(self):
        Branch.objects.create(name="البحر")
        got = self.imported([
            self.row("02/11/2026", details="أ", final="ارضاء", cost="78\n33", cause="إرضاء عميل"),
            self.row("02/11/2026", details="ب", final="تنبيه", type="جودة", cause="جوده"),
            self.row("02/11/2026", details="ج")])
        self.assertEqual((got["أ"].charge_to, got["أ"].verified, got["أ"].comp_cost), ("care", "no", 111))
        self.assertEqual((got["ب"].charge_to, got["ب"].warning, got["ب"].cause), ("dept", True, "جودة"))
        self.assertEqual((got["ج"].charge_to, got["ج"].verified, got["ج"].warning), ("dept", "", False))

    def test_import_feedback(self):
        Branch.objects.create(name="البحر")
        long = "العميل بلغ ان الاوردر البديل وصل متاخر " * 5
        texts = {"أ": "تم حل االمشكله بشكل مرضي ", "ب": "تم حل المشكله بالشكل المرضي \nالفول مالح", "ج": long,
                 "د": "......", "هـ": "\nno answer"}
        rows = [self.row("02/11/2026", details=k, feedback=v) for k, v in texts.items()]
        rows += [self.row("02/11/2026", details="قديمة", feedback=""), self.row("03/11/2026", details="جديدة", feedback="")]
        got = self.imported(rows, "--close-feedback-before", "2026-11-03")
        solved = "تم حل الشكوى بشكل مرضي"
        self.assertEqual((got["أ"].feedback, got["أ"].feedback_note), (solved, ""))
        self.assertEqual((got["ب"].feedback, got["ب"].feedback_note), (solved, "الفول مالح"))
        self.assertEqual(got["ج"].feedback_note, long.strip())   # nothing cut
        self.assertEqual(got["هـ"].feedback, "العميل مش بيرد")
        self.assertIn("من غير فيد باك", got["د"].feedback)
        self.assertEqual((got["قديمة"].stage[0], got["جديدة"].stage[0]), ("done", "feedback"))

    def test_imported_complaint_opens(self):
        """A complaint from the old sheet has nobody who recorded it, and its log / corrective action may have no
        person either: its page still opens (it gave «Server Error 500» on «سجّلها»)."""
        from ..models import Complaint, ComplaintEvent
        b = Branch.objects.create(name="النخيل")
        c = Complaint.objects.create(date=datetime.date(2026, 12, 14), branch=b, phone="01000000018", type="سلامة غذاء",
                                     details="حديدة في الساندوتش", imported=True, warning=True,
                                     capa_required=True, capa_cause="سبب", capa_action="إجراء")
        ComplaintEvent.objects.create(complaint=c, text="اتنقلت من الشيت")
        r = self.client.get(reverse("complaint_detail", args=[c.pk]))   # as the system admin: sees «سجّلها»
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "سجّلها")

    def test_import_skips_one_recorded_in_the_app(self):
        from ..models import Complaint
        b = Branch.objects.create(name="البحر")
        Complaint.objects.create(date=datetime.date(2026, 11, 2), branch=b, phone="01000000055", type="نقص عدد",
                                 details="ناقص \r\n كيري")
        got = self.imported([self.row("02/11/2026", details="ناقص \nكيري"), self.row("02/11/2026", details="تانية")])
        self.assertEqual(list(got), ["تانية"])


class ComplaintApiOfflineTests(LoggedIn):
    """Complaints through the read-only API / remote MCP, the complaint departments of migration 0050 (operations
    from the chart, delivery jobs), and saving a complaint from the phone with no connection (offline.js)."""

    def setUp(self):
        from ..models import ApiToken, Role
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        ops = Role.objects.create(code="ops", name="مدير التشغيل", caps=["complaint.view", "complaint.approve"],
                                  parent=Role.objects.get(code="admin"))
        Role.objects.filter(code="branch_manager").update(parent=ops)
        self.ops = self.user("opsm", "ops", [self.bahr])
        self.bm = self.user("bm", "branch_manager", [self.bahr])
        self.sup = self.user("sup", "cs_supervisor")
        self.tok, self.key = ApiToken.issue("test", self.admin_user)

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def data(self, **extra):
        d = {"phone": "01000000055", "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
             "order_time": "23:39", "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع",
             "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس", "action": "إرسال النواقص",
             "reply": "تقبل الاعتذار", "compensated": "0"}
        d.update(extra)
        return d

    def sync(self, data, **headers):
        return self.client.post(reverse("complaint_new"), data, HTTP_X_ENTRY_SYNC="1", **headers)

    def get(self, path, **params):
        return self.client.get("/api/v1/" + path, params, HTTP_AUTHORIZATION=f"Bearer {self.key}")

    def test_departments_seeded(self):
        from ..complaints import BRANCH, OPS
        from ..models import Role
        mgr, sup = Role.objects.get(code="delivery_manager"), Role.objects.get(code="delivery_supervisor")
        self.assertEqual((mgr.name, sup.name, sup.parent_id), ("مدير إدارة التوصيل والدليفري", "مشرف خدمة توصيل", mgr.pk))
        delivery = Department.objects.get(name="الدليفري")   # and the whole department: migration 0065
        self.assertEqual(Department.objects.get(name="الدليفري").complaint_roles,
                         ["delivery_manager", "delivery_supervisor", f"dept:{delivery.pk}"])
        self.assertEqual(Department.objects.get(name="التشغيل").complaint_roles, [BRANCH, OPS])
        html = self.client.get(reverse("complaint_settings") + "?tab=resp").content.decode()
        self.assertIn("مديرين التشغيل (حسب الهيكل)", html)
        self.assertIn("مشرف خدمة توصيل", html)

    def test_operations_managers_of_the_branch_are_told(self):
        from ..models import Complaint, Notification
        self.client.force_login(self.sup)
        self.client.post(reverse("complaint_new"), self.data(type="تأخير", cause="خطأ موظف فرع",
                                                             responsible="الفرع - تجهيز"))
        c = Complaint.objects.get()
        self.assertEqual(c.department, "التشغيل")
        self.assertTrue(Notification.objects.filter(user=self.ops, url=reverse("complaint_detail", args=[c.pk])).exists())
        # on another branch, its operations manager isn't this one
        self.client.post(reverse("complaint_new"), self.data(branch=self.shorouk.pk, type="تأخير",
                                                             cause="خطأ موظف فرع", responsible="الفرع - تجهيز"))
        self.assertEqual(Notification.objects.filter(user=self.ops).count(), 1)
        # they can open the complaint of their branch
        self.client.force_login(self.ops)
        self.assertEqual(self.client.get(reverse("complaint_detail", args=[c.pk])).status_code, 200)

    def test_saved_from_the_phone_once(self):
        from ..models import Complaint
        self.client.force_login(self.sup)
        r = self.sync(self.data(client_id="abc123"))
        c = Complaint.objects.get()
        self.assertEqual(r.json(), {"ok": True, "id": c.pk, "url": reverse("complaint_detail", args=[c.pk]) + "?new=1"})
        # the answer was lost and the phone sends it again: still one
        r = self.sync(self.data(client_id="abc123", offline="1"))
        self.assertEqual((r.json()["id"], r.json()["duplicate"]), (c.pk, True))
        self.assertEqual(Complaint.objects.count(), 1)
        # mistakes come back as JSON for the page
        r = self.sync(self.data(client_id="x2", phone="12"))
        self.assertEqual(r.status_code, 422)
        self.assertIn("رقم العميل", r.json()["errors"][0])
        self.assertIn({"text": r.json()["errors"][0], "field": "phone"}, r.json()["fields"])   # shown next to its field
        # recorded offline two days ago: that day; a phone date out of range (or online): today
        two = timezone.localdate() - datetime.timedelta(days=2)
        self.sync(self.data(client_id="x3", offline="1", date=two.isoformat()))
        self.assertEqual(Complaint.objects.get(client_id="x3").date, two)
        self.sync(self.data(client_id="x4", offline="1", date=(two - datetime.timedelta(days=20)).isoformat()))
        self.assertEqual(Complaint.objects.get(client_id="x4").date, timezone.localdate())
        self.sync(self.data(client_id="x5", date=two.isoformat()))
        self.assertEqual(Complaint.objects.get(client_id="x5").date, timezone.localdate())
        # the page knows to keep the empty form on the phone
        self.assertContains(self.client.get(reverse("complaints")), 'data-complaint-form="1"')

    def test_api_and_remote_mcp(self):
        from .. import api_more
        from ..permissions import allowed_branches
        self.client.force_login(self.sup)
        self.client.post(reverse("complaint_new"), self.data(compensated="1", comp_type="استرجاع نقدي", comp_cost="80"))
        self.client.post(reverse("complaint_new"), self.data(branch=self.shorouk.pk, type="جودة",
                                                             cause="جودة العيش", responsible="الفرع - تجهيز"))
        d = self.get("complaints").json()
        self.assertEqual((d["count"], d["compensation_total"]), (2, 80))
        self.assertEqual([(r["phone"], r["complaints"]) for r in d["repeat_customers"]], [("01000000055", 2)])
        self.assertEqual({r["name"]: r["count"] for r in d["by_branch"]}, {"البحر": 1, "الشروق": 1})
        row = next(r for r in d["results"] if r["branch"]["name"] == "البحر")
        self.assertEqual((row["type"], row["customer_reply"], row["stage"]), ("نقص عدد", "تقبل الاعتذار", "feedback"))
        self.assertEqual(self.get("complaints", branch=self.shorouk.pk).json()["count"], 1)
        self.assertEqual(self.get("complaints", type="جودة").json()["count"], 1)
        self.assertEqual(self.get("complaints", stage="nope").status_code, 400)
        one = self.get(f"complaints/{row['id']}").json()
        self.assertIn("*شكوى عميل*", one["whatsapp_message"])
        self.assertEqual(len(one["customer_other_complaints"]), 1)
        lists = self.get("complaints/lists").json()
        self.assertIn("Talabat", [o["name"] for o in lists["lists"]["channel"]["items"]])
        self.assertIn("مديرين التشغيل (حسب الهيكل)",
                      next(x for x in lists["departments"] if x["name"] == "التشغيل")["notified_jobs"])
        self.assertIn("complaints", self.get("").content.decode())
        # the remote MCP: only what the person sees — the operations manager sees their branch; someone
        # without the complaints permission gets told which one is missing
        mine = api_more.data_complaints(allowed_branches(self.ops), user=self.ops)
        self.assertEqual([r["branch"]["name"] for r in mine["results"]], ["البحر"])
        nobody = self.user("insp", "inspector", [self.bahr])
        Profile.objects.filter(user=nobody).update(caps=["report.quality.view"])   # no complaint permission at all
        nobody = User.objects.get(pk=nobody.pk)
        with self.assertRaises(api_more.ApiError):
            api_more.data_complaints(allowed_branches(nobody), user=nobody)
