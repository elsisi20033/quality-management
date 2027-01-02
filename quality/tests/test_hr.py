"""The link with the HR system (quality/hr/): copying the employees, the names inside the health certificates' item, saving
the marks, where each person is now, and the settings."""
import datetime
import json
from unittest import mock

from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone

from ..hr import client, sync_soon
from ..hr.ranks import grouped
from ..hr.sync import sync
from ..models import (AuditEntry, Branch, Evaluation, HealthCheck, HrBranch, HrEmployee, HrSettings, ReportType,
                      forget_report_types)
from ..models.hr import STARTING_RANKS
from ..spelling import secret
from .helpers import LoggedIn, make_item, make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

GAMAA, TALKHA = 10, 20   # the branches' ids in the HR system


def employee(pk, name, title, branch=GAMAA, status="active"):
    """An employee as the HR system's API sends them (with what must not be kept)."""
    names = {GAMAA: "فرع الجامعه", TALKHA: "طلخا"}
    return {"id": pk, "code": f"E{pk}", "name": name, "title": title, "status": status, "phone": "0100",
            "branch": {"id": branch, "name": names[branch]}, "pay": {"basic": 5000}}


class FakeHr:
    """Answers as the HR system's API does."""

    def __init__(self):
        self.employees = [employee(1, "كريم", "شيف شرقي"), employee(2, "باسم", "مساعد مدير فرع"),
                          employee(3, "ياسر", "مدير فرع"), employee(4, "حسام", "كاشير", TALKHA)]
        self.attendance, self.leaves, self.refused = [], [], set()

    def get(self, settings, path, limit, offset, **params):
        if path in self.refused:
            raise client.NotAllowed("لأ")
        rows = getattr(self, path)
        return {"count": len(rows), "results": rows[offset:offset + limit]}


class HrCase(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_report_types)
        self.branch = Branch.objects.create(name="الجامعة")
        self.other = Branch.objects.create(name="طلخا")
        ReportType.objects.create(key="papers", name="الأوراق", mode="checklist", period="week", audience="branch")
        forget_report_types()
        self.item, self.plain = (make_item(n, 1, "المستندات", kind="papers") for n in ("الشهادات الصحية", "السجل"))
        self.settings = HrSettings.get()
        self.change(address="https://hr.example.com", api_key=secret.lock("hr_key"), item=self.item)
        self.hr = FakeHr()
        patch = mock.patch.object(client, "get", self.hr.get)
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(sync(self.settings), "")
        self.today = timezone.localdate()

    def change(self, **values):
        for name, value in values.items():
            setattr(self.settings, name, value)
        self.settings.save()

    def state(self, pk):
        return HrEmployee.objects.get(hr_id=pk).state

    def form(self, branch=None, day=None):
        return self.client.get(reverse("entry"), {"report": "papers", "branch": (branch or self.branch).pk,
                                                  "date": (day or self.today).isoformat()})

    def names(self, **options):
        certs = self.form(**options).context["certs"]
        return [row.name for _, rows in certs["groups"] for row in rows] if certs else None

    def save(self, marks, need=None, **more):
        data = {"report": "papers", "branch": self.branch.pk, "date": self.today.isoformat(), f"item_{self.plain.pk}": "1",
                "cert_seen": list(marks), "cert_need": list(marks) if need is None else need, **more}
        data |= {f"cert_{pk}": mark for pk, mark in marks.items() if mark is not None}
        return self.client.post(reverse("entry"), data, headers={"X-Entry-Sync": "1"})


class SyncTests(HrCase):
    def test_the_copy_has_only_what_the_list_needs(self):
        self.assertEqual(HrEmployee.objects.count(), 4)
        self.assertEqual({f.name for f in HrEmployee._meta.fields},
                         {"id", "hr_id", "code", "name", "title", "hr_branch", "state"})

    def test_a_branch_is_matched_by_its_name_and_then_by_the_settings(self):
        linked = HrBranch.objects.get(hr_id=GAMAA)
        self.assertEqual(linked.branch, self.branch)   # «فرع الجامعه» = «الجامعة»
        linked.branch = None
        linked.save()
        sync(self.settings)
        linked.refresh_from_db()
        self.assertIsNone(linked.branch)

    def test_someone_who_left_or_disappeared(self):
        self.hr.employees[0]["status"] = "left"
        del self.hr.employees[1]
        self.hr.employees.append(employee(9, "قديم", "شيف", status="left"))
        sync(self.settings)
        self.assertEqual((self.state(1), self.state(2)), ("left", "gone"))
        self.assertFalse(HrEmployee.objects.filter(hr_id=9).exists())   # left before the link: not copied

    def days(self, pk, statuses):
        """Attendance of the last days, the newest first."""
        self.hr.attendance += [{"employee": {"id": pk}, "status": s,
                                "date": (self.today - datetime.timedelta(days=n)).isoformat()}
                               for n, s in enumerate(statuses)]

    def test_absent_and_on_leave(self):
        self.days(1, "AAOAP")   # the day off in between doesn't end it
        self.days(2, "AAP")
        self.days(3, "PAAA")
        self.hr.leaves = [{"employee": {"id": 4}}]
        sync(self.settings)
        self.assertEqual([self.state(n) for n in (1, 2, 3, 4)], ["absent", "works", "works", "leave"])
        self.change(absent_days=2)
        sync(self.settings)
        self.assertEqual(self.state(2), "absent")

    def test_a_key_that_sees_no_attendance_still_copies(self):
        self.hr.refused = {"attendance", "leaves"}
        self.assertEqual(sync(self.settings), "")
        self.assertIn("الحضور", HrSettings.get().problem)

    def test_an_answer_that_fails_or_is_empty_keeps_the_old_copy(self):
        for broken in ([], [{"id": 1}]):
            self.hr.employees = broken
            self.assertTrue(sync(self.settings))
            self.assertEqual(self.state(1), "works")
            self.assertTrue(HrSettings.get().problem)

    def test_many_answers_are_all_read(self):
        self.hr.employees = [employee(n, f"موظف {n}", "عامل") for n in range(1, 8)]
        with mock.patch.object(client, "PAGE", 3):
            sync(self.settings)
        self.assertEqual(HrEmployee.objects.filter(state="works").count(), 7)

    def test_the_clock_copies_when_it_is_time(self):
        now = timezone.now()
        with self.settings_on(), mock.patch("quality.hr.sync.sync") as copied:
            sync_soon(now)
            sync_soon(now + datetime.timedelta(minutes=5))
            self.assertEqual(copied.call_count, 1)
            self.change(sync_minutes=5, tried_at=now)
            sync_soon(now + datetime.timedelta(minutes=5))
            self.assertEqual(copied.call_count, 2)
            self.change(enabled=False, tried_at=None)
            sync_soon(now)
            self.assertEqual(copied.call_count, 2)

    def settings_on(self):
        from django.test import override_settings
        return override_settings(REMINDERS_ENABLED=True)


class RankTests(LoggedIn):
    def test_the_order_of_the_jobs(self):
        titles = ["ويتر", "م. شيف شرقى", "شيف شرقي", "أمن", "مساعد مدير فرع", "مدير فرع"]
        rows = [mock.Mock(title=t) for t in titles]
        for row in rows:
            row.name = row.title
        self.assertEqual([(name, [r.title for r in found]) for name, found in grouped(rows, STARTING_RANKS)],
                         [("المديرين", ["مدير فرع"]), ("مساعدين المديرين", ["مساعد مدير فرع"]),
                          ("الشيفات", ["شيف شرقي"]), ("مساعدين الشيفات", ["م. شيف شرقى"]),
                          ("الويترز", ["ويتر"]), ("باقي الموظفين", ["أمن"])])


class ReportTests(HrCase):
    def test_each_branch_shows_its_people_in_order(self):
        self.assertEqual(self.names(), ["ياسر", "باسم", "كريم"])
        self.assertEqual(self.names(branch=self.other), ["حسام"])
        self.change(ranks="الشيفات: شيف")
        self.assertEqual(self.names()[0], "كريم")

    def test_no_names_when_it_is_off_or_the_item_is_in_another_report(self):
        self.change(enabled=False)
        self.assertIsNone(self.names())
        self.change(enabled=True, item=make_item("بند", 1))
        self.assertIsNone(self.names())

    def test_the_item_is_rated_from_the_marks(self):
        self.assertEqual(self.save({1: "1", 2: "1", 3: "1"}).status_code, 200)
        line = Evaluation.objects.get().lines.get(item=self.item)
        self.assertEqual((line.rating, line.problem), (1, False))
        self.save({1: "0", 2: "1", 3: "1"}, **{f"item_{self.item.pk}": "1"})   # whatever the phone chose
        line.refresh_from_db()
        self.assertEqual((line.rating, line.problem), (0, True))
        self.assertEqual(HealthCheck.objects.count(), 3)
        page = self.client.get(reverse("detail", args=[line.evaluation_id]))
        self.assertContains(page, "مش موجودة مع: <b>كريم</b>")
        self.assertEqual(Evaluation.objects.get().changes.first().details[-1],
                         {"section": self.item.name, "item": "كريم", "kind": "cert", "old": True, "new": False})
        self.assertContains(page, "الشهادة:")

    def test_rated_by_hand_when_the_settings_say_so(self):
        self.change(auto_rate=False)
        self.save({1: "0"}, **{f"item_{self.item.pk}": "1"})
        self.assertFalse(Evaluation.objects.get().lines.get(item=self.item).problem)

    def test_everyone_needed_must_be_marked(self):
        answer = self.save({1: "1", 2: None, 3: None}, need=[1, 2])
        self.assertEqual(answer.status_code, 422)
        self.assertIn("1 موظف", " ".join(answer.json()["errors"]))
        self.assertEqual(answer.json()["missing"], [self.item.pk])
        self.assertEqual(self.save({1: "1", 2: "1", 3: None}, need=[1, 2]).status_code, 200)   # 3 is absent

    def test_a_mistake_keeps_the_marks_on_the_page(self):
        data = QueryDict(mutable=True)
        data.update({"report": "papers", "branch": self.branch.pk, "date": self.today.isoformat(), "cert_1": "0"})
        data.setlist("cert_seen", ["1", "2", "3"])
        data.setlist("cert_need", ["1", "2", "3"])
        page = self.client.post(reverse("entry"), data.urlencode(), content_type="application/x-www-form-urlencoded")
        self.assertContains(page, 'name="cert_1" value="0" checked')

    def test_a_form_with_no_names_is_saved_as_before(self):
        self.client.post(reverse("entry"), {"report": "papers", "branch": self.branch.pk, "date": self.today.isoformat(),
                                            f"item_{self.item.pk}": "0", f"item_{self.plain.pk}": "1"})
        self.assertTrue(Evaluation.objects.get().lines.get(item=self.item).problem)
        self.assertFalse(HealthCheck.objects.exists())

    def test_someone_moved_or_left_after_the_visit(self):
        self.save({1: "1", 2: "1", 3: "1"})
        self.hr.employees[0] = employee(1, "كريم", "شيف شرقي", TALKHA)
        self.hr.employees[1]["status"] = "left"
        sync(self.settings)
        page = self.client.get(reverse("detail", args=[Evaluation.objects.get().pk]))
        self.assertContains(page, "دلوقتي في «طلخا»")
        self.assertContains(page, "دلوقتي ساب الشغل")
        self.assertEqual(HealthCheck.objects.get(hr_id=1).branch_name, "فرع الجامعه")   # as it was that day
        self.assertEqual(self.names(branch=self.other), ["كريم", "حسام"])

    def test_who_joined_shows_only_in_this_weeks_report(self):
        self.save({1: "1", 2: "1", 3: "1"})
        self.hr.employees.append(employee(5, "جديد", "عامل"))
        sync(self.settings)
        self.assertIn("جديد", self.names())
        old = Evaluation.objects.get()
        old.date = self.today - datetime.timedelta(days=14)
        old.save()
        self.assertEqual(self.names(day=old.date), ["ياسر", "باسم", "كريم"])


class SettingsTests(HrCase):
    def post(self, **values):
        data = {"enabled": "on", "auto_rate": "on", "address": "https://hr.example.com", "api_key": "",
                "item": self.item.pk, "absent_days": 3, "ranks": "", "sync_minutes": 15, "wait_seconds": 15, **values}
        return self.client.post(reverse("hr_settings"), data)

    def key(self):
        return secret.unlock(HrSettings.get().api_key)

    def test_the_key_is_kept_and_never_shown(self):
        self.assertEqual(self.post(absent_days=5).status_code, 302)
        self.assertEqual((self.key(), HrSettings.get().absent_days), ("hr_key", 5))
        self.post(api_key="hr_new")
        self.assertEqual(self.key(), "hr_new")
        self.assertNotContains(self.client.get(reverse("hr_settings")), "hr_new")
        self.assertNotIn("hr_new", json.dumps(list(AuditEntry.objects.values()), default=str))
        self.post(drop_key="on")
        self.assertEqual(self.key(), "")

    def test_the_saved_key_never_goes_to_another_address(self):
        self.assertEqual(self.post(address="https://else.example.com").status_code, 200)
        self.assertEqual(self.post(address="http://hr.example.com", api_key="hr_key").status_code, 200)
        self.assertEqual(HrSettings.get().address, "https://hr.example.com")
        self.assertEqual(self.post(address="https://else.example.com", api_key="hr_b").status_code, 302)

    def test_linking_a_branch_by_hand(self):
        linked = HrBranch.objects.get(hr_id=TALKHA)
        self.post(**{f"hr_branch_{linked.pk}": self.branch.pk})
        self.assertIn("حسام", self.names())

    def test_reading_now(self):
        self.hr.employees.append(employee(6, "جديد", "عامل"))
        self.client.post(reverse("hr_sync_now"))
        self.assertTrue(HrEmployee.objects.filter(hr_id=6).exists())

    def test_only_for_the_systems_settings(self):
        self.client.force_login(make_user("insp", "inspector"))
        self.assertEqual(self.client.get(reverse("hr_settings")).status_code, 403)


class ClientTests(LoggedIn):
    def test_what_is_asked_and_what_a_refusal_says(self):
        import io
        import urllib.error
        s = HrSettings(address="https://hr.example.com/", api_key=secret.lock("hr_key"))
        with mock.patch.object(client, "_open", return_value=io.BytesIO(b'{"count": 0}')) as opened:
            self.assertEqual(client.get(s, "employees", status="all"), {"count": 0})
        request = opened.call_args[0][0]
        self.assertEqual(request.full_url, "https://hr.example.com/api/v1/employees?status=all")
        self.assertEqual(request.headers["Authorization"], "Bearer hr_key")
        for code, kind in ((401, client.HrError), (403, client.NotAllowed), (500, client.HrError)):
            with mock.patch.object(client, "_open", side_effect=urllib.error.HTTPError("", code, "", {}, None)), \
                    self.assertRaises(kind):
                client.get(s, "employees")
        with mock.patch.object(client, "_open", side_effect=TimeoutError), self.assertRaises(client.HrError):
            client.get(s, "employees")
