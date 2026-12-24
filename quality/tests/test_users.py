"""People and permissions: managing users, deleting / switching them off, invitations and custom permissions."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    Branch,
    Evaluation,
    Profile,
)
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class PermissionTests(TestCase):
    """RASI roles + branch scoping across the whole app, not just settings."""

    def setUp(self):
        self.gom = Branch.objects.create(name="البستان", type="sales", order=1)
        self.shorouk = Branch.objects.create(name="الشروق", type="sales", order=2)
        self.item = make_item("بند", 2, types=("sales",))
        self.ev_gom = Evaluation.objects.create(branch=self.gom, date=datetime.date(2026, 11, 1))
        self.ev_shorouk = Evaluation.objects.create(branch=self.shorouk, date=datetime.date(2026, 11, 1))

    def login_as(self, role, branches=(), all_branches=False):
        u = User.objects.create_user(f"u_{role}", password="x")
        p = Profile.objects.create(user=u, role=role, all_branches=all_branches)
        p.branches.set(branches)
        self.client.force_login(u)
        return u

    def test_anonymous_redirected_to_login_everywhere(self):
        for name, args in [("entry", []), ("list", []), ("detail", [self.ev_gom.pk]), ("setup", []), ("users", [])]:
            r = self.client.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn(reverse("login"), r["Location"])
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_media_needs_login(self):
        r = self.client.get("/media/photos/x.jpg")
        self.assertEqual(r.status_code, 302)

    def test_inspector_sees_and_evaluates_only_his_branches(self):
        u = self.login_as("inspector", [self.gom])
        r = self.client.get(reverse("entry"))
        self.assertContains(r, "البستان")
        self.assertNotContains(r, "الشروق")
        # cannot post for another branch
        self.client.post(reverse("entry"), {"branch": self.shorouk.pk, "date": "2026-11-30", f"item_{self.item.pk}": "2"})
        self.assertFalse(Evaluation.objects.filter(branch=self.shorouk, date="2026-11-30").exists())
        self.client.post(reverse("entry"), {"branch": self.gom.pk, "date": "2026-11-30", f"item_{self.item.pk}": "2"})
        e = Evaluation.objects.get(branch=self.gom, date="2026-11-30")
        self.assertEqual((e.created_by, e.updated_by), (u, u))
        lst = self.client.get(reverse("list"))
        self.assertContains(lst, reverse("detail", args=[self.ev_gom.pk]))
        self.assertNotContains(lst, reverse("detail", args=[self.ev_shorouk.pk]))
        self.assertEqual(self.client.get(reverse("detail", args=[self.ev_shorouk.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("setup")).status_code, 403)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)

    def test_branch_manager_is_read_only(self):
        self.login_as("branch_manager", [self.shorouk])
        # read-only for quality: the entry page only gives them the branch visit form
        self.assertEqual(self.client.get(reverse("entry") + "?report=quality").context["report"], "visit")
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))
        r = self.client.get(reverse("detail", args=[self.ev_shorouk.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "تعديل</a>")

    def test_viewer_sees_all_but_cannot_change(self):
        self.login_as("viewer")
        lst = self.client.get(reverse("list"))
        self.assertContains(lst, reverse("detail", args=[self.ev_shorouk.pk]))
        self.assertContains(lst, reverse("detail", args=[self.ev_gom.pk]))
        self.assertEqual(self.client.get(reverse("entry")).status_code, 403)
        self.assertEqual(self.client.get(reverse("setup")).status_code, 403)

    def test_quality_manager_settings_but_not_users(self):
        self.login_as("quality_manager")
        self.assertEqual(self.client.get(reverse("setup")).status_code, 200)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)
        self.assertContains(self.client.get(reverse("entry")), "الشروق")

    def test_all_branches_flag_for_inspector(self):
        self.login_as("inspector", all_branches=True)
        self.assertContains(self.client.get(reverse("entry")), "الشروق")

    def test_user_without_profile_has_no_access(self):
        self.client.force_login(User.objects.create_user("ghost", password="x"))
        self.assertEqual(self.client.get(reverse("list")).status_code, 200)
        self.assertNotContains(self.client.get(reverse("list")), reverse("detail", args=[self.ev_gom.pk]))
        self.assertEqual(self.client.get(reverse("entry")).status_code, 403)


class UserManagementTests(LoggedIn):
    def setUp(self):
        self.gom = Branch.objects.create(name="البستان")

    def post(self, url, **data):
        base = {"full_name": "أحمد علي", "username": "Ahmed", "role": "inspector", "branches": [self.gom.pk],
                "password": "Qual1ty-Pass!", "is_active": "on"}
        base.update(data)
        return self.client.post(url, base)

    def test_create_inspector_and_login(self):
        r = self.post(reverse("user_new"))
        u = User.objects.get(username="ahmed")
        self.assertRedirects(r, reverse("user_share", args=[u.pk]))
        self.assertEqual((u.profile.role, list(u.profile.branches.all()), u.is_staff), ("inspector", [self.gom], False))
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "ahmed", "password": "Qual1ty-Pass!"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        # temporary password: every page sends him to change it first
        self.assertRedirects(self.client.get(reverse("entry")), reverse("password_change"))

    def test_inspector_needs_a_branch(self):
        r = self.post(reverse("user_new"), branches=[])
        self.assertContains(r, "محتاج فرع")
        self.assertFalse(User.objects.filter(username="ahmed").exists())

    def test_weak_password_rejected(self):
        r = self.post(reverse("user_new"), password="123")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="ahmed").exists())

    def test_duplicate_username(self):
        self.post(reverse("user_new"))
        r = self.post(reverse("user_new"), full_name="تاني")
        self.assertContains(r, "مستخدم قبل كده")

    def test_edit_keeps_password_when_blank_and_can_deactivate(self):
        self.post(reverse("user_new"))
        u = User.objects.get(username="ahmed")
        self.post(reverse("user_edit", args=[u.pk]), password="", role="viewer", branches=[], is_active="")
        u.refresh_from_db()
        self.assertTrue(u.check_password("Qual1ty-Pass!"))
        # the edit form no longer flips the active flag; the dedicated button does
        self.assertEqual((u.profile.role, u.is_active, u.profile.branches.count()), ("viewer", True, 0))
        self.client.post(reverse("user_toggle", args=[u.pk]), {"next": "users"})
        u.refresh_from_db()
        self.assertFalse(u.is_active)

    def test_admin_cannot_demote_self(self):
        r = self.post(reverse("user_edit", args=[self.admin_user.pk]), username="boss", role="viewer",
                      password="", branches=[])
        self.assertContains(r, "مينفعش")
        self.assertTrue(User.objects.get(pk=self.admin_user.pk).is_superuser)

    def test_user_list_renders(self):
        self.post(reverse("user_new"))
        self.assertContains(self.client.get(reverse("users")), "أحمد علي")


class UserDeleteTests(LoggedIn):
    def make(self, username, role="inspector"):
        u = User.objects.create_user(username, password="x", first_name=username)
        Profile.objects.create(user=u, role=role)
        return u

    def test_delete_user_without_evaluations(self):
        u = self.make("temp")
        r = self.client.post(reverse("user_delete", args=[u.pk]), follow=True)
        self.assertContains(r, "تم مسح")
        self.assertFalse(User.objects.filter(pk=u.pk).exists())
        self.assertFalse(Profile.objects.filter(user_id=u.pk).exists())

    def test_get_does_not_delete(self):
        u = self.make("temp")
        self.client.get(reverse("user_delete", args=[u.pk]))
        self.assertTrue(User.objects.filter(pk=u.pk).exists())

    def test_blocked_when_user_has_evaluations(self):
        u = self.make("insp")
        Evaluation.objects.create(branch=Branch.objects.create(name="ف"), date=datetime.date(2026, 11, 1), created_by=u)
        r = self.client.post(reverse("user_delete", args=[u.pk]), follow=True)
        self.assertContains(r, "إيقاف الحساب")
        self.assertTrue(User.objects.filter(pk=u.pk).exists())
        self.assertContains(self.client.get(reverse("user_edit", args=[u.pk])), "مينفعش تمسح الحساب ده")

    def test_cannot_delete_self(self):
        r = self.client.post(reverse("user_delete", args=[self.admin_user.pk]), follow=True)
        self.assertContains(r, "حسابك انت")
        self.assertTrue(User.objects.filter(pk=self.admin_user.pk).exists())

    def test_only_users_role_can_delete(self):
        victim = self.make("victim")
        qm = self.make("qm", role="quality_manager")
        self.client.force_login(qm)
        self.assertEqual(self.client.post(reverse("user_delete", args=[victim.pk])).status_code, 403)
        self.assertTrue(User.objects.filter(pk=victim.pk).exists())


class UserToggleTests(LoggedIn):
    def setUp(self):
        self.u = User.objects.create_user("insp", password="Qual1ty-Pass!", first_name="مشرف")
        Profile.objects.create(user=self.u, role="inspector")

    def test_toggle_off_and_on(self):
        r = self.client.post(reverse("user_toggle", args=[self.u.pk]), {"next": "users"}, follow=True)
        self.assertContains(r, "تم إيقاف")
        self.u.refresh_from_db()
        self.assertFalse(self.u.is_active)
        self.client.post(reverse("user_toggle", args=[self.u.pk]), {"next": "edit"})
        self.u.refresh_from_db()
        self.assertTrue(self.u.is_active)

    def test_deactivation_kills_open_session(self):
        other = self.client_class()
        other.force_login(self.u)
        self.assertEqual(other.get(reverse("list")).status_code, 200)
        self.client.post(reverse("user_toggle", args=[self.u.pk]))
        r = other.get(reverse("list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_cannot_deactivate_self(self):
        r = self.client.post(reverse("user_toggle", args=[self.admin_user.pk]), {"next": "users"}, follow=True)
        self.assertContains(r, "حسابك انت")
        self.assertTrue(User.objects.get(pk=self.admin_user.pk).is_active)

    def test_buttons_shown(self):
        self.assertContains(self.client.get(reverse("users")), reverse("user_toggle", args=[self.u.pk]))
        page = self.client.get(reverse("user_edit", args=[self.u.pk]))
        self.assertContains(page, "إيقاف الحساب")
        self.assertContains(page, "مسح «مشرف» نهائياً")


class FunnelSecurityTests(TestCase):
    def test_login_locks_after_five_failures(self):
        u = User.objects.create_user("ahmed", password="Right-Pass-123")
        Profile.objects.create(user=u, role="viewer")
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "ahmed", "password": "wrong"})
        r = self.client.post(reverse("login"), {"username": "ahmed", "password": "Right-Pass-123"})
        self.assertContains(r, "مقفول مؤقتاً", status_code=429)

    def test_success_resets_failures(self):
        u = User.objects.create_user("sara", password="Right-Pass-123")
        Profile.objects.create(user=u, role="viewer")
        for _ in range(3):
            self.client.post(reverse("login"), {"username": "sara", "password": "wrong"})
        r = self.client.post(reverse("login"), {"username": "sara", "password": "Right-Pass-123"})
        self.assertEqual(r.status_code, 302)

    def test_turning_a_stopped_account_on_lifts_the_lock(self):
        """Tries while stopped count as wrong passwords; turning it back on must let them in right away."""
        u = User.objects.create_user("yousef", password="Right-Pass-123", is_active=False)
        Profile.objects.create(user=u, role="viewer")
        for _ in range(6):
            r = self.client.post(reverse("login"), {"username": "yousef", "password": "Right-Pass-123"})
        self.assertEqual(r.status_code, 429)
        admin = User.objects.create_superuser("root", "", "x")
        self.client.force_login(admin)
        self.client.post(reverse("user_toggle", args=[u.pk]))
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "yousef", "password": "Right-Pass-123"})
        self.assertEqual(r.status_code, 302)

    @override_settings(PUBLIC_HOSTS=["box.tail1.ts.net"], ALLOWED_HOSTS=["box.tail1.ts.net", "testserver"])
    def test_admin_hidden_on_public_host_only(self):
        User.objects.create_superuser("root", "", "x")
        self.client.force_login(User.objects.get(username="root"))
        self.assertEqual(self.client.get("/admin/", HTTP_HOST="box.tail1.ts.net").status_code, 404)
        with self.settings(DEBUG=False):   # the 404 page itself opens, though nobody's sign-in was read yet
            self.assertContains(self.client.get("/admin/", HTTP_HOST="box.tail1.ts.net"), "الصفحة دي مش موجودة",
                                status_code=404)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get(reverse("list"), HTTP_HOST="box.tail1.ts.net").status_code, 200)

    def test_admin_hidden_from_internet_whatever_the_host(self):
        """Funnel passes on the Host the client chose: an internet address never reaches /admin/."""
        User.objects.create_superuser("root", "", "x")
        self.client.force_login(User.objects.get(username="root"))
        self.assertEqual(self.client.get("/admin/", HTTP_X_FORWARDED_FOR="8.8.8.8").status_code, 404)
        self.assertEqual(self.client.get("/admin/", HTTP_X_FORWARDED_FOR="100.104.251.115").status_code, 200)  # tailnet
        self.assertEqual(self.client.get("/admin/", REMOTE_ADDR="192.168.1.5").status_code, 200)              # LAN


class InviteFlowTests(LoggedIn):
    def setUp(self):
        self.br = Branch.objects.create(name="البستان")

    def create(self, **extra):
        data = {"full_name": "أحمد", "username": "ahmed", "role": "inspector", "branches": [self.br.pk],
                "password": "Kmtw-4827-hpR", "phone": "0100 123 4567", "is_active": "on"}
        data.update(extra)
        return self.client.post(reverse("user_new"), data)

    def test_share_page_with_whatsapp_and_one_time_password(self):
        r = self.create()
        u = User.objects.get(username="ahmed")
        self.assertTrue(u.profile.must_change_password)
        self.assertNotIn("Kmtw", r["Location"])                     # password never in a URL
        page = self.client.get(r["Location"])
        self.assertContains(page, "Kmtw-4827-hpR")
        self.assertContains(page, "https://wa.me/201001234567?text=")  # 010… -> 2010…
        self.assertIn("Kmtw-4827-hpR", page.context["text"])
        self.client.post(r["Location"])                                # "done"
        again = self.client.get(r["Location"])
        self.assertContains(again, "بتظهر مرة واحدة")
        self.assertNotContains(again, "Kmtw-4827-hpR")

    def test_no_phone_lets_admin_pick_contact(self):
        r = self.create(phone="")
        self.assertContains(self.client.get(r["Location"]), "https://wa.me/?text=")

    def test_first_login_forces_change_then_clears(self):
        self.create()
        c = self.client_class()
        c.post(reverse("login"), {"username": "ahmed", "password": "Kmtw-4827-hpR"})
        self.assertRedirects(c.get(reverse("list")), reverse("password_change"))
        page = c.get(reverse("password_change"))
        self.assertContains(page, "كلمة سر مؤقتة")
        r = c.post(reverse("password_change"), {"old_password": "Kmtw-4827-hpR",
                                                "new_password1": "My-Own-Pass-2026", "new_password2": "My-Own-Pass-2026"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Profile.objects.get(user__username="ahmed").must_change_password)
        self.assertEqual(c.get(reverse("entry")).status_code, 200)    # still logged in, free to work

    def test_reset_password_marks_temporary_again(self):
        self.create()
        u = User.objects.get(username="ahmed")
        Profile.objects.filter(user=u).update(must_change_password=False)
        r = self.client.post(reverse("user_edit", args=[u.pk]), {
            "full_name": "أحمد", "username": "ahmed", "role": "inspector", "branches": [self.br.pk],
            "password": "Newt-9384-xyZ"})
        self.assertRedirects(r, reverse("user_share", args=[u.pk]), fetch_redirect_response=False)
        self.assertTrue(Profile.objects.get(user=u).must_change_password)

    def test_edit_without_password_goes_back_to_list(self):
        self.create()
        u = User.objects.get(username="ahmed")
        r = self.client.post(reverse("user_edit", args=[u.pk]), {
            "full_name": "أحمد علي", "username": "ahmed", "role": "inspector", "branches": [self.br.pk], "password": ""})
        self.assertRedirects(r, reverse("users"))

    def test_whatsapp_number_formats(self):
        from ..accounts import _whatsapp_number
        self.assertEqual(_whatsapp_number("01001234567"), "201001234567")
        self.assertEqual(_whatsapp_number("+20 100 123 4567"), "201001234567")
        self.assertEqual(_whatsapp_number("00201001234567"), "201001234567")
        self.assertEqual(_whatsapp_number("123"), "")


class CustomPermissionTests(LoggedIn):
    """Per-user permission boxes on top of the role, landing pages, and the menu layout."""

    def setUp(self):
        self.gom = Branch.objects.create(name="البستان")
        self.shorouk = Branch.objects.create(name="الشروق")

    def post(self, url, caps=None, **data):
        base = {"full_name": "منى", "username": "mona", "role": "branch_manager", "branches": [self.gom.pk],
                "password": "Qual1ty-Pass!", "is_active": "on"}
        if caps is not None:
            base.update({"caps_sent": "1", "caps": caps})
        base.update(data)
        return self.client.post(url, base)

    def user(self, role, caps=None, branches=(), name=None):
        u = User.objects.create_user(name or f"x_{role}", password="x")
        p = Profile.objects.create(user=u, role=role, caps=caps)
        p.branches.set(branches)
        return u

    def test_role_defaults_are_not_stored(self):
        from ..permissions import role_caps
        self.post(reverse("user_new"), caps=sorted(role_caps("inspector")), role="inspector")
        self.assertIsNone(User.objects.get(username="mona").profile.caps)

    def test_branch_manager_with_users_permission(self):
        self.post(reverse("user_new"), caps=["users.view", "users.edit"])
        u = User.objects.get(username="mona")
        self.assertEqual(u.profile.caps, ["users.view", "users.edit"])
        Profile.objects.filter(user=u).update(must_change_password=False)
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("users")).status_code, 200)
        self.assertEqual(self.client.get(reverse("setup")).status_code, 403)
        self.assertEqual(self.client.get(reverse("entry")).status_code, 403)

    def test_missing_boxes_keep_role_defaults_but_unticking_all_works(self):
        self.post(reverse("user_new"), role="inspector")             # no caps fields at all
        u = User.objects.get(username="mona")
        self.assertIsNone(u.profile.caps)
        self.post(reverse("user_edit", args=[u.pk]), caps=[], role="inspector", password="")
        u.profile.refresh_from_db()
        self.assertEqual(u.profile.caps, [])
        from ..permissions import can
        self.assertFalse(can(User.objects.get(pk=u.pk), "report.quality.edit"))

    def test_view_all_box_controls_branch_scope(self):
        r = self.post(reverse("user_new"), caps=["report.quality.edit", "items.edit"], role="quality_manager",
                      branches=[])
        self.assertContains(r, "محتاج فرع")                         # quality manager without "view all"
        self.post(reverse("user_new"), caps=["view_all", "report.quality.view"], role="branch_manager", branches=[])
        u = User.objects.get(username="mona")
        Profile.objects.filter(user=u).update(must_change_password=False)
        self.client.force_login(u)
        self.assertContains(self.client.get(reverse("dashboard")), "الشروق")

    def test_non_admin_cannot_escalate(self):
        boss2 = self.user("branch_manager", caps=["users.view", "users.edit"], branches=[self.gom], name="mgr")
        target = self.user("inspector", caps=["report.quality.edit", "api.view"], branches=[self.gom], name="tgt")
        admin = self.admin_user
        self.client.force_login(boss2)
        # cannot make a system admin
        r = self.post(reverse("user_new"), caps=["users.edit"], role="admin", username="evil")
        self.assertContains(r, "مدير النظام بس")
        # cannot add permissions they lack; ones they lack stay as they were on the target
        self.post(reverse("user_edit", args=[target.pk]), caps=["users.edit", "items.edit", "report.quality.delete"],
                  role="inspector", username="tgt", password="")
        target.profile.refresh_from_db()
        # "users.edit" added (they have it); items / delete refused; quality edit + api kept as they were
        self.assertEqual(set(target.profile.caps), {"report.quality.edit", "users.edit", "api.view"})
        # cannot touch a system admin's account at all
        self.assertEqual(self.client.get(reverse("user_edit", args=[admin.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("user_toggle", args=[admin.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("user_delete", args=[admin.pk])).status_code, 403)
        self.assertTrue(User.objects.get(pk=admin.pk).is_active)

    def test_cannot_remove_own_users_permission(self):
        me = self.user("branch_manager", caps=["users.view", "users.edit"], branches=[self.gom], name="me")
        self.client.force_login(me)
        r = self.post(reverse("user_edit", args=[me.pk]), caps=[], username="me", password="")
        self.assertContains(r, "من حسابك انت")
        me.profile.refresh_from_db()
        self.assertEqual(me.profile.caps, ["users.view", "users.edit"])

    def test_landing_pages(self):
        cases = [("quality_manager", "list"), ("inspector", "entry"), ("branch_manager", "dashboard"),
                 ("viewer", "dashboard")]
        for role, page in cases:
            self.client.force_login(self.user(role, branches=[self.gom]))
            self.assertRedirects(self.client.get("/"), reverse(page), msg_prefix=role)
        self.client.force_login(self.admin_user)
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))
        # an inspector whose "evaluate" box was unticked goes to the dashboard instead of a 403
        self.client.force_login(self.user("inspector", caps=[], branches=[self.gom], name="noeval"))
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))

    def test_users_reached_from_settings_and_clean_title(self):
        r = self.client.get(reverse("users"))
        self.assertContains(r, "<title>المستخدمين | إدارة الجودة</title>", html=False)
        nav = r.content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
        self.assertNotIn(reverse("users"), nav)
        self.assertIn(reverse("settings"), nav)
        # what «الإعدادات» holds is no longer repeated in the user menu
        menu = r.content.decode().split('class="me-menu"')[1].split("</details>")[0]
        for name in ("users", "trash", "api_docs", "digests"):
            self.assertNotIn(reverse(name), menu)
        self.assertContains(self.client.get(reverse("settings")), reverse("users"))

    def test_setup_items_before_branches(self):
        html = self.client.get(reverse("setup")).content.decode()
        self.assertLess(html.index('id="paste"'), html.index('id="branches"'))
