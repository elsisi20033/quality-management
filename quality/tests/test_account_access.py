"""Who may change whose account, and what a new password or a stopped account cuts off (accounts/access.py, rules.py)."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..accounts import _outranks
from ..models import (
    ApiToken, Branch, DeletedRecord, Department, OAuthClient, OAuthCode, OAuthToken, Profile, PushSubscription, Role,
)
from .helpers import setUpModule, tearDownModule  # noqa: F401


class AccountCase(TestCase):
    def setUp(self):
        self.here = Branch.objects.create(name="البستان")
        self.there = Branch.objects.create(name="الشروق")
        self.top = Role.objects.create(code="t_top", name="فوق")
        self.mid = Role.objects.create(code="t_mid", name="نص", parent=self.top)
        self.low = Role.objects.create(code="t_low", name="تحت", parent=self.mid)

    def user(self, name, role, branches=(), caps=(), **profile):
        u = User.objects.create_user(name, password="Old-pass-123")
        Profile.objects.create(user=u, role=role, caps=list(caps), **profile).branches.set(branches)
        return User.objects.get(pk=u.pk)

    def edit(self, target, **data):
        p = target.profile
        base = {"full_name": "اسم", "username": target.username, "role": p.role, "password": "", "caps_sent": "1",
                "caps": p.caps or [], "branches": [b.pk for b in p.branches.all()]}
        if p.all_branches:
            base["all_branches"] = "on"
        return self.client.post(reverse("user_edit", args=[target.pk]), {**base, **data})


class NewPasswordTests(AccountCase):
    def give_access(self, user):
        key = ApiToken.issue("مفتاح", user, user)[0]
        client = OAuthClient.objects.create(client_id="mcp_x", name="x", redirect_uris=["https://x.test/cb"])
        later = timezone.now() + timezone.timedelta(days=1)
        code = OAuthCode.objects.create(code_hash="c", client=client, user=user, redirect_uri="", code_challenge="",
                                        expires_at=later)
        token = OAuthToken.objects.create(client=client, user=user, access_hash="a", refresh_hash="r",
                                          access_expires_at=later, refresh_expires_at=later)
        PushSubscription.objects.create(user=user, endpoint="https://push.test/1", p256dh="k", auth="a")
        return key, code, token

    def assert_cut(self, key, code, token):
        for row in (key, code, token):
            row.refresh_from_db()
        self.assertEqual((key.active, code.used, token.revoked), (False, True, True))
        self.assertFalse(PushSubscription.objects.exists())

    def test_changing_the_password_stops_keys_codes_and_connections(self):
        u = self.user("me", "t_low", [self.here])
        made = self.give_access(u)
        self.client.force_login(u)
        self.client.post(reverse("password_change"), {
            "old_password": "Old-pass-123", "new_password1": "Brand-new-77", "new_password2": "Brand-new-77"})
        self.assertTrue(User.objects.get(pk=u.pk).check_password("Brand-new-77"))
        self.assert_cut(*made)

    def test_any_other_way_of_setting_a_password_does_too(self):
        u = self.user("me", "t_low", [self.here])
        made = self.give_access(u)
        u.set_password("Brand-new-77")   # as manage.py changepassword and Django admin do
        u.save()
        self.assert_cut(*made)

    def test_an_ordinary_save_keeps_them(self):
        u = self.user("me", "t_low", [self.here])
        key, _, _ = self.give_access(u)
        u.first_name = "اسم"
        u.save()
        key.refresh_from_db()
        self.assertTrue(key.active)

    def test_a_stopped_account_loses_them(self):
        u = self.user("me", "t_low", [self.here])
        made = self.give_access(u)
        self.client.force_login(User.objects.create_superuser("root", "", "x"))
        self.client.post(reverse("user_toggle", args=[u.pk]))
        self.assert_cut(*made)

    def test_guessing_the_current_password_signs_out(self):
        u = self.user("me", "t_low", [self.here])
        self.client.force_login(u)
        for _ in range(5):
            r = self.client.post(reverse("password_change"), {
                "old_password": "wrong", "new_password1": "Brand-new-77", "new_password2": "Brand-new-77"})
        self.assertRedirects(r, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class StrongerAccountTests(AccountCase):
    CAPS = ["users.view", "users.edit", "report.quality.view"]

    def test_reach_and_place_in_the_chart_count(self):
        actor = self.user("actor", "t_mid", [self.here], self.CAPS)
        boss = self.user("boss", "t_top", [self.here])
        wide = self.user("wide", "t_low", [self.here, self.there])
        below = self.user("below", "t_low", [self.here])
        self.assertTrue(_outranks(boss, actor))
        self.assertFalse(_outranks(below, actor))
        wide.profile.branches.set([self.there])
        lone = self.user("lone", "inspector", [self.here], self.CAPS)
        self.assertTrue(_outranks(wide, lone))

    def test_stronger_account_cannot_be_weakened_then_taken(self):
        actor = self.user("actor", "inspector", [self.here], self.CAPS)
        wide = self.user("wide", "t_low", all_branches=True)
        self.client.force_login(actor)
        self.edit(wide, username="mine", branches=[self.here.pk], all_branches="")
        wide = User.objects.get(pk=wide.pk)
        self.assertEqual((wide.username, wide.profile.all_branches, wide.profile.role), ("wide", True, "t_low"))
        self.edit(wide, password="Brand-new-77")
        self.assertTrue(User.objects.get(pk=wide.pk).check_password("Old-pass-123"))

    def test_cannot_give_a_job_above_ones_own(self):
        actor = self.user("actor", "t_mid", [self.here], self.CAPS)
        target = self.user("target", "t_low", [self.here])
        self.client.force_login(actor)
        self.assertContains(self.edit(target, role="t_top"), "أعلى منك")
        self.assertEqual(Profile.objects.get(user=target).role, "t_low")
        self.assertEqual(self.edit(target, role="inspector").status_code, 302)

    def test_api_key_only_for_an_account_not_stronger(self):
        actor = self.user("actor", "t_mid", [self.here], ["api.view", "api.edit"])
        root = User.objects.create_superuser("root", "", "x")
        self.client.force_login(actor)
        r = self.client.post(reverse("api_docs"), {"action": "create", "name": "k", "user": root.pk})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(ApiToken.objects.exists())

    def test_department_of_ones_own_job_stays(self):
        actor = self.user("actor", "t_mid", [self.here], ["jobs.view", "jobs.edit"])
        dept = Department.objects.create(name="التوصيل")
        self.client.force_login(actor)
        self.client.post(reverse("job_edit", args=[self.mid.pk]), {
            "name": "نص", "parent": self.top.pk, "department": dept.pk, "caps_sent": "1"})
        self.mid.refresh_from_db()
        self.assertIsNone(self.mid.department_id)


class TrashAccessTests(AccountCase):
    def test_only_a_system_admin_brings_back_an_account(self):
        gone = self.user("gone", "t_low", [self.here])
        gone.delete()
        record = DeletedRecord.objects.get()
        keeper = self.user("keeper", "t_mid", [self.here], ["trash.view", "trash.edit"])
        self.client.force_login(keeper)
        self.client.post(reverse("deleted_restore", args=[record.pk]))
        self.assertFalse(User.objects.filter(username="gone").exists())
        self.client.force_login(User.objects.create_superuser("root", "", "x"))
        self.client.post(reverse("deleted_restore", args=[record.pk]))
        self.assertTrue(User.objects.filter(username="gone").exists())

    def test_a_part_is_kept_with_the_branch_of_its_whole(self):
        from ..models import CorrectiveAction, Evaluation, EvaluationLine
        ev = Evaluation.objects.create(branch=self.there, date=timezone.localdate())
        line = EvaluationLine.objects.create(evaluation=ev, item_name="بند", rating=0, max_score=1)
        CorrectiveAction.objects.create(evaluation=ev, line=line, cause="سبب").delete()
        self.assertEqual(DeletedRecord.objects.get().branch_id, self.there.pk)
