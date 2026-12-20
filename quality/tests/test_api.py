"""The API (/api/v1/)."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ApiTests(LoggedIn):
    def setUp(self):
        from ..models import ApiToken
        self.br = Branch.objects.create(name="فرع 1")
        self.a = make_item("بند أ", "10", "س1", 1)
        self.b = make_item("بند ب", "10", "س1", 2)
        self.client.post(reverse("entry"), {"branch": self.br.pk, "date": "2026-11-10",
                                            f"item_{self.a.pk}": "0", f"item_{self.b.pk}": "2",
                                            f"note_{self.a.pk}": "وسخ"})
        self.tok, self.key = ApiToken.issue("test", self.admin_user)
        self.client.logout()

    def get(self, path, key=None, **params):
        h = {"HTTP_AUTHORIZATION": f"Bearer {key or self.key}"}
        return self.client.get("/api/v1/" + path, params, **h)

    def test_key_required_and_hashed(self):
        self.assertEqual(self.client.get("/api/v1/branches").status_code, 401)
        self.assertEqual(self.get("branches", key="qa_nope").status_code, 401)
        self.assertNotEqual(self.tok.key_hash, self.key)
        self.assertNotIn(self.key, str(self.tok.__dict__))
        self.tok.active = False
        self.tok.save()
        self.assertEqual(self.get("branches").status_code, 401)

    def test_read_only(self):
        r = self.client.post("/api/v1/branches", {}, HTTP_AUTHORIZATION=f"Bearer {self.key}")
        self.assertEqual(r.status_code, 405)

    def test_endpoints(self):
        d = self.get("branches").json()
        self.assertEqual(d["results"][0]["name"], "فرع 1")
        self.assertEqual(d["results"][0]["evaluations"], 1)
        d = self.get("evaluations", **{"from": "2026-11-01"}).json()
        self.assertEqual(d["count"], 1)
        e = d["results"][0]
        self.assertEqual((e["percent"], e["grade"], e["problems"]), (50.0, "bad", 1))
        d = self.get(f"evaluations/{e['id']}").json()
        lines = {l["item"]: l for s in d["sections"] for l in s["lines"]}
        self.assertEqual(lines["بند أ"]["note"], "وسخ")
        self.assertEqual(len(d["history"]), 1)
        d = self.get("report", **{"from": "2026-11-01", "to": "2026-11-30"}).json()
        self.assertEqual(d["total_visits"], 1)
        self.assertEqual(d["branches"][0]["problems"][0]["status"], "open")
        self.assertEqual(self.get("evaluations/9999").status_code, 404)
        self.assertEqual(self.get("evaluations", **{"from": "bad"}).status_code, 400)
        self.assertEqual(self.get("items", type="sales").json()["count"], 2)
        self.assertIn("/report", self.get("openapi.json").json()["paths"])
        self.tok.refresh_from_db()
        self.assertGreater(self.tok.uses, 0)

    def test_docs_admin_only(self):
        self.client.force_login(self.admin_user)
        self.assertContains(self.client.get(reverse("api_docs")), "MCP")
        r = self.client.post(reverse("api_docs"), {"action": "create", "name": "Claude"}, follow=True)
        self.assertContains(r, "qa_")
        u = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=u, role="quality_manager", all_branches=True)
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("api_docs")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("list")), "API و MCP")

    def test_edit_without_view_still_opens_settings(self):
        """«يعدّل» / «يمسح» ticked without «يشوف» (old data): the page and «الإعدادات» still show; report rows don't."""
        u = User.objects.create_user("ed", password="x")
        Profile.objects.create(user=u, role="viewer", caps=["branches.edit", "trash.delete", "report.visit.edit"])
        from ..permissions import caps_of
        caps = caps_of(u)
        self.assertTrue({"branches.view", "trash.view"} <= caps)
        self.assertNotIn("report.visit.view", caps)
        self.client.force_login(u)
        html = self.client.get(reverse("settings")).content.decode()
        self.assertIn(reverse("setup"), html)
        self.assertIn(reverse("trash"), html)
        self.assertEqual(self.client.get(reverse("setup")).status_code, 200)

    def test_key_sees_with_its_users_permissions(self):
        """Like the MCP: a key answers with its user's branches and permissions, and stops with their access."""
        from ..models import ApiToken
        other = Branch.objects.create(name="فرع 2")
        u = User.objects.create_user("mgr", password="x")
        prof = Profile.objects.create(user=u, role="branch_manager", mcp_access=True)
        prof.branches.set([other])
        _, key = ApiToken.issue("mgr key", self.admin_user, u)
        self.assertEqual([b["name"] for b in self.get("branches", key=key).json()["results"]], ["فرع 2"])
        self.assertEqual(self.get("evaluations", key=key).json()["count"], 0)   # the report is on فرع 1
        r = self.get("people", key=key)
        self.assertEqual(r.status_code, 403)
        self.assertIn("المستخدمين", r.json()["error"])
        self.assertEqual(self.get("", key=key).json()["user"], "mgr")
        # the admin's own key still sees everything
        self.assertEqual(self.get("evaluations").json()["count"], 1)
        self.assertEqual(self.get("people").status_code, 200)
        # no more «يقدر يربط Claude», or a stopped account: the key stops
        prof.mcp_access = False
        prof.save()
        self.assertEqual(self.get("branches", key=key).status_code, 401)
        prof.mcp_access = True
        prof.save()
        u.is_active = False
        u.save()
        self.assertEqual(self.get("branches", key=key).status_code, 401)
        # a key without a user (its maker was deleted before keys had one) doesn't work
        t, k = ApiToken.issue("orphan", self.admin_user)
        ApiToken.objects.filter(pk=t.pk).update(user=None)
        self.assertEqual(self.get("branches", key=k).status_code, 401)

    def test_admin_makes_a_key_for_someone(self):
        from ..models import ApiToken
        u = User.objects.create_user("mgr", password="x")
        Profile.objects.create(user=u, role="branch_manager", mcp_access=True)
        plain = User.objects.create_user("plain", password="x")
        Profile.objects.create(user=plain, role="branch_manager")
        self.client.force_login(self.admin_user)
        self.client.post(reverse("api_docs"), {"action": "create", "name": "for mgr", "user": u.pk})
        self.assertEqual(ApiToken.objects.get(name="for mgr").user, u)
        # only for someone who may connect
        r = self.client.post(reverse("api_docs"), {"action": "create", "name": "for plain", "user": plain.pk})
        self.assertEqual(r.status_code, 403)
        self.assertContains(self.client.get(reverse("api_docs")), "بيشوف بصلاحيات")

    def test_mcp_only_user_reaches_settings(self):
        """Allowed to connect Claude without the API permission: «الإعدادات» shows, with the MCP part only."""
        from ..models import OAuthClient, OAuthToken
        u = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=u, role="inspector", mcp_access=True)
        other = User.objects.create_user("other", password="x")
        client = OAuthClient.objects.create(client_id="c1", name="Claude", redirect_uris=["https://x/cb"])
        later = timezone.now() + datetime.timedelta(days=5)
        mine = OAuthToken.objects.create(client=client, user=u, access_hash="a1", refresh_hash="r1",
                                         access_expires_at=later, refresh_expires_at=later)
        theirs = OAuthToken.objects.create(client=client, user=other, access_hash="a2", refresh_hash="r2",
                                           access_expires_at=later, refresh_expires_at=later)
        self.client.force_login(u)
        nav = self.client.get(reverse("dashboard")).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
        self.assertIn(reverse("settings"), nav)
        self.assertContains(self.client.get(reverse("settings")), reverse("api_docs") + "#mcp")
        r = self.client.get(reverse("api_docs"))
        self.assertContains(r, "ربط Claude (MCP)")
        self.assertContains(r, 'id="keys"')   # their own API keys, which see with their permissions
        self.assertNotContains(r, "other")
        self.assertNotContains(r, 'name="user"')   # no picking whose permissions a key uses
        # their own connection only
        self.client.post(reverse("api_docs"), {"action": "disconnect", "id": theirs.pk})
        theirs.refresh_from_db()
        self.assertFalse(theirs.revoked)
        # a key of their own: yes; one with someone else's permissions: no
        from ..models import ApiToken
        self.client.post(reverse("api_docs"), {"action": "create", "name": "x"})
        self.assertEqual(ApiToken.objects.get(name="x").user, u)
        r = self.client.post(reverse("api_docs"), {"action": "create", "name": "y", "user": self.admin_user.pk})
        self.assertEqual(r.status_code, 403)
        self.client.post(reverse("api_docs"), {"action": "disconnect", "id": mine.pk})
        mine.refresh_from_db()
        self.assertTrue(mine.revoked)
        # without the tick: no settings, no page
        u.profile.mcp_access = False
        u.profile.save()
        self.assertEqual(self.client.get(reverse("api_docs")).status_code, 403)
        self.assertEqual(self.client.get(reverse("settings")).status_code, 403)


class ApiMoreTests(LoggedIn):
    """The rest of the system in the API / MCP: corrective actions, suppliers, plan, people, settings, logs."""

    def setUp(self):
        from ..models import ApiToken
        self.br = Branch.objects.create(name="فرع 1")
        self.a = make_item("بند أ", "10", "س1", 1)
        self.client.post(reverse("entry"), {"branch": self.br.pk, "date": "2026-11-10", f"item_{self.a.pk}": "0",
                                            f"note_{self.a.pk}": "وسخ"})
        self.e = Evaluation.objects.get()
        self.tok, self.key = ApiToken.issue("test", self.admin_user)
        self.client.logout()

    def get(self, path, **params):
        return self.client.get("/api/v1/" + path, params, HTTP_AUTHORIZATION=f"Bearer {self.key}")

    def test_every_new_endpoint_answers(self):
        from ..api_more import ROUTES
        for path, *_ in ROUTES:
            if "<int:pk>" in path:
                continue
            r = self.get(path)
            self.assertEqual(r.status_code, 200, (path, r.content[:300]))
        self.assertEqual(self.get("periodic", kind="monthly").status_code, 200)
        self.assertIn("people", self.get("").json()["endpoints"])
        self.assertIn("/actions", self.get("openapi.json").json()["paths"])
        self.assertEqual(self.get("server", hours=5).status_code, 400)

    def test_corrective_action_and_objection(self):
        from ..models import CorrectiveAction
        line = self.e.lines.get()
        self.e.status = "capa_review"
        self.e.save()
        CorrectiveAction.objects.update_or_create(
            line=line, defaults={"evaluation": self.e, "cause": "عامل جديد", "owner": "مدير الفرع", "review": "",
                                 "dispute": "rejected", "dispute_reason": "مش وسخ", "dispute_reply": "الصورة واضحة"})
        d = self.get(f"evaluations/{self.e.pk}").json()
        ca = d["sections"][0]["lines"][0]["corrective_action"]
        self.assertEqual((ca["cause"], ca["review"]), ("عامل جديد", "waiting"))
        self.assertEqual(ca["dispute"]["reply"], "الصورة واضحة")
        self.assertEqual(d["approval_detail"]["status"], "capa_review")
        rows = self.get("actions", state="disputed").json()
        self.assertEqual((rows["count"], rows["results"][0]["item"]), (1, "بند أ"))
        self.assertEqual(self.get("actions", state="accepted").json()["count"], 0)
        # while waiting for approval the action isn't shown, as on the report's page
        self.e.status = "pending"
        self.e.save()
        d = self.get(f"evaluations/{self.e.pk}").json()
        self.assertNotIn("corrective_action", d["sections"][0]["lines"][0])

    def test_suppliers(self):
        from ..models import Product, Supplier, SupplierReport
        p = Product.objects.create(name="فراخ", unit="كجم")
        s = Supplier.objects.create(name="مورد 1", phone="0100")
        SupplierReport.objects.create(date=datetime.date(2026, 11, 3), product=p, product_name="فراخ", supplier=s,
                                      supplier_name="مورد 1", total_qty=100, rejected_safety=20,
                                      safety_reasons=["ريحة"])
        d = self.get("suppliers/reports").json()
        self.assertEqual(d["count"], 1)
        self.assertEqual(float(d["by_supplier"][0]["reject_percent"]), 20.0)
        self.assertEqual(d["reasons"][0]["items"][0]["reason"], "ريحة")
        r = self.get(f"suppliers/reports/{d['results'][0]['id']}").json()
        self.assertEqual(r["photos"], [])
        self.assertEqual(self.get("suppliers/lists").json()["suppliers"][0]["phone"], "0100")

    def test_mcp_user_sees_only_what_the_app_shows(self):
        from ..api import ApiError
        from ..api_more import (
            data_people,
            data_server,
            data_supplier_lists,
            data_supplier_reports,
            data_syslog,
        )
        from ..permissions import allowed_branches
        u = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=u, role="inspector", mcp_access=True)
        bqs = allowed_branches(u)
        self.assertEqual(data_supplier_reports(bqs, user=u)["count"], 0)   # inspectors fill in supplier reports
        self.assertNotIn("phone", (data_supplier_lists(bqs, user=u)["suppliers"] or [{}])[0])
        for fn in (data_people, data_syslog, data_server):
            with self.assertRaises(ApiError) as cm:
                fn(bqs, user=u)
            self.assertEqual(cm.exception.status, 403)
        self.assertGreaterEqual(data_people(allowed_branches(self.admin_user), user=self.admin_user)["count"], 2)


class ApiNewDataTests(LoggedIn):
    """What the shifts and branch-visit work added, through the key API and the remote MCP data functions:
    visits (report=visit, rated out of 3), where each report was saved, and the shifts of a day."""

    def setUp(self):
        from ..models import ApiToken, LocationPing, Shift
        self.br = Branch.objects.create(name="البستان", type="sales", latitude=Decimal("30.044948"),
                                        longitude=Decimal("31.235423"), radius_m=150)
        it = Item.objects.create(name="النظافة", section="الفرع", order=1, kind="visit")
        ItemScope.objects.create(item=it, location_type="sales", max_score=Decimal("1"))
        self.bm = User.objects.create_user("bm", password="x", first_name="مدير الفرع")
        Profile.objects.create(user=self.bm, role="branch_manager").branches.set([self.br])
        self.client.force_login(self.bm)
        self.client.post(reverse("entry"), {"report": "visit", "branch": self.br.pk,
                                            "date": timezone.localdate().isoformat(), f"item_{it.pk}": "2",
                                            "geo_lat": "30.044950", "geo_lng": "31.235420", "geo_acc": "10"})
        self.visit = Evaluation.objects.get(kind="visit")
        self.sup = User.objects.create_user("sup", password="x", first_name="مشرف")
        Profile.objects.create(user=self.sup, role="inspector").branches.set([self.br])
        shift = Shift.objects.create(user=self.sup, started_at=timezone.now() - datetime.timedelta(hours=1))
        LocationPing.objects.create(user=self.sup, shift=shift, lat=30.04495, lng=31.23542, accuracy=12,
                                    source="start", branch=self.br, distance_m=1, inside=True,
                                    # today in Cairo even right after midnight (50 minutes back would be yesterday)
                                    at=max(timezone.now() - datetime.timedelta(minutes=50),
                                           timezone.make_aware(datetime.datetime.combine(timezone.localdate(),
                                                                                         datetime.time.min))))
        self.tok, self.key = ApiToken.issue("test", self.admin_user)
        self.client.logout()

    def get(self, path, **params):
        return self.client.get("/api/v1/" + path, params, HTTP_AUTHORIZATION=f"Bearer {self.key}")

    def test_visits_through_the_key_api(self):
        d = self.get("evaluations", report="visit").json()
        self.assertEqual(d["count"], 1)
        row = d["results"][0]
        self.assertEqual((row["report"], row["out_of"], row["percent"]), ("visit", 3, Decimal("66.7").__float__()))
        self.assertEqual(row["counts"], {"3": 0, "2": 1, "1": 0})
        self.assertEqual(row["created_by"], "مدير الفرع")
        self.assertEqual(row["place"]["status"], "inside")
        one = self.get(f"evaluations/{self.visit.pk}").json()
        self.assertEqual(one["sections"][0]["lines"][0]["out_of"], 3)
        rep = self.get("report", report="visit").json()
        self.assertEqual((rep["report"], rep["out_of"], rep["total_visits"]), ("visit", 3, 1))
        self.assertEqual(self.get("items", report="visit").json()["count"], 1)
        self.assertEqual(self.get("evaluations", report="nope").status_code, 400)
        # quality stays quality
        self.assertEqual(self.get("evaluations").json()["count"], 0)

    def test_shifts(self):
        d = self.get("shifts").json()
        self.assertEqual(d["on_shift_now"], 1)
        person = d["people"][0]
        self.assertEqual((person["name"], person["on_shift"]), ("مشرف", True))
        self.assertEqual(person["last"]["branch"], "البستان")
        self.assertTrue(person["last"]["inside"])
        self.assertNotIn("trail", person)
        self.assertEqual([e["kind"] for e in person["events"]], ["start"])
        self.assertEqual(self.get("shifts", date="2020-01-01").json()["people"], [])
        self.assertEqual(self.get("shifts", date="bad").status_code, 400)

    def test_remote_mcp_shifts_are_the_team_only(self):
        from ..api import data_shifts
        from ..permissions import allowed_branches
        qm = User.objects.create_user("qm", password="x", first_name="مدير الجودة")
        Profile.objects.create(user=qm, role="quality_manager")
        # both are under the quality manager: the supervisor on shift, the branch manager because the visit
        # they saved today recorded where they were
        rows = data_shifts(allowed_branches(qm), user=qm)["people"]
        self.assertEqual([(p["name"], p["on_shift"]) for p in rows], [("مشرف", True), ("مدير الفرع", False)])
        # a supervisor has no one under them
        self.assertEqual(data_shifts(allowed_branches(self.sup), user=self.sup)["people"], [])
        self.assertEqual(data_shifts(allowed_branches(self.bm), user=self.bm)["people"], [])
