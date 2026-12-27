"""«الإعدادات» (quality/hub/): the groups, what each person sees of them, the search, the yellow strips, the line back
to it, and the settings pages that show a few choices first («اختيارات أكتر»): the general and the approval ones."""
import re

from django.contrib.auth.models import User
from django.urls import resolve, reverse

from .. import general, hub
from ..models import ApprovalPolicy, CauseType, GeneralSettings, Profile, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _WithJob(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)

    def person(self, *caps):
        """Someone whose job has exactly these permissions."""
        Role.objects.create(code="tester", name="تجربة", caps=list(caps), parent=Role.objects.get(code="admin"))
        forget_roles()
        user = User.objects.create_user("tester", password="x")
        Profile.objects.create(user=user, role="tester")
        self.client.force_login(user)
        return user


class HubTests(_WithJob):
    def test_the_first_page_shows_the_groups_only(self):
        r = self.client.get(reverse("settings"))
        self.assertEqual([g["key"] for g in r.context["groups"]],
                         ["reports", "approval", "complaints", "suppliers", "legal", "people", "alerts", "system"])
        self.assertIsNone(r.context["group"])
        page = r.content.decode()
        lines = page[page.index('id="setAll"'):]
        self.assertNotIn(f'href="{reverse("cause_types")}"', lines[lines.index('class="set-list"'):])
        self.assertContains(self.client.get(reverse("settings") + "?g=approval"), "بديل الإجازات")

    def test_every_page_opens_and_leads_back_to_the_settings(self):
        """Every card opens its page, which is one of page.CARDS and has the line back to its group."""
        from ..hub.page import CARDS
        groups, tools = hub.visible_groups(self.admin_user), hub.visible_tools(self.admin_user)
        self.assertEqual({p["name"] for g in groups for p in g["pages"]} | {p["name"] for p in tools}, CARDS)
        for group in groups:
            for page in group["pages"]:
                r = self.client.get(page["url"].split("#")[0])
                self.assertEqual(r.status_code, 200, page["url"])
                self.assertContains(r, f'class="set-back" href="{reverse("settings")}?g=', msg_prefix=page["url"])
        for page in tools:
            self.assertContains(self.client.get(page["url"].split("#")[0]),
                                f'class="set-back" href="{reverse("settings")}')
        self.assertNotContains(self.client.get(reverse("dashboard")), "set-back")

    def test_the_line_back_goes_to_the_group_of_the_card(self):
        back = f'{reverse("settings")}?g='
        self.assertContains(self.client.get(reverse("general_settings") + "?s=grades"), back + "reports")
        self.assertContains(self.client.get(reverse("general_settings") + "?s=week"), back + "system")

    def test_someone_sees_only_their_pages_and_can_open_them_all(self):
        self.person("supplier_data.view", "digest.edit", "digest.view")
        r = self.client.get(reverse("settings"))
        self.assertEqual([g["key"] for g in r.context["groups"]], ["suppliers", "alerts"])
        for e in r.context["entries"]:
            self.assertEqual(self.client.get(e["url"].split("#")[0]).status_code, 200, e["url"])
        # a group they don't have: the first page, not that group
        self.assertIsNone(self.client.get(reverse("settings") + "?g=people").context["group"])

    def test_one_group_opens_directly(self):
        self.person("supplier_data.view")
        r = self.client.get(reverse("settings"))
        self.assertEqual(r.context["group"]["key"], "suppliers")
        self.assertContains(r, reverse("supplier_data") + "?tab=reasons")

    def test_search_finds_settings_inside_the_pages(self):
        from ..hub.page import CARDS
        found = {e["title"]: e["url"] for e in self.client.get(reverse("settings")).context["entries"]}
        self.assertEqual(found["صورة إجبارية بعد التصحيح في الإجراء التصحيحي"],
                         reverse("approval_settings") + "#id_capa_photo")
        for title, url in found.items():   # what it points to is really on that page
            path, _, anchor = url.partition("#")
            self.assertEqual(resolve(path.split("?")[0]).url_name in CARDS, True, url)
            if anchor.startswith("id_") and "general" in path:
                self.assertIn(f'id="{anchor}', self.client.get(path).content.decode(), title)

    def test_empty_cause_types_are_pointed_out(self):
        CauseType.objects.all().delete()
        self.assertContains(self.client.get(reverse("settings")), "أنواع الأسباب لسه فاضية")
        CauseType.objects.create(name="صيانة")
        self.assertNotContains(self.client.get(reverse("settings")), "أنواع الأسباب لسه فاضية")
        CauseType.objects.all().delete()
        ApprovalPolicy.objects.update(cause_types=False)   # switched off: nothing is missing
        self.assertNotContains(self.client.get(reverse("settings")), "أنواع الأسباب لسه فاضية")


class GeneralSectionsTests(_WithJob):
    def test_saving_one_section_leaves_the_others(self):
        s = GeneralSettings.get()
        s.weekend, s.capa_suggestions, s.server_limits = [4], True, {"cpu": [10, 20]}
        s.save()
        url = reverse("general_settings") + "?s=grades"
        page = self.client.get(url)
        self.assertNotContains(page, 'name="weekend"')
        self.assertContains(page, "اختيارات أكتر")
        r = self.client.post(url, {"grade_good": 95, "grade_mid": 70, "target_near": 5})
        self.assertRedirects(r, url)
        s = GeneralSettings.get()
        self.assertEqual((s.grade_good, s.grade_mid), (95, 70))
        self.assertEqual((s.weekend, s.capa_suggestions, s.server_limits), ([4], True, {"cpu": [10, 20]}))

    def test_every_field_is_in_a_section(self):
        from ..general_page import GeneralForm
        fields = {f.name for f in GeneralSettings._meta.fields} - {"id", "server_limits", "updated_at"}
        self.assertEqual(fields - set(GeneralForm().fields), set())


class ApprovalStepsTests(_WithJob):
    def boxes(self):
        """What the browser would send back: every box of the form on the page, with its value."""
        page = self.client.get(reverse("approval_settings")).content.decode()
        form = page[page.index('class="pol-form"'):]
        form = form[:form.index("</form>")]
        data = {}
        for tag in re.findall(r"<input[^>]*>", form):
            name = re.search(r'name="([^"]*)"', tag)
            value = re.search(r'value="([^"]*)"', tag)
            if not name or 'type="checkbox"' in tag and "checked" not in tag:
                continue
            data.setdefault(name[1], []).append(value[1] if value else "on")
        return data

    def test_every_setting_is_on_the_page(self):
        from ..approval.settings_page import PolicyForm
        page = self.client.get(reverse("approval_settings")).content.decode()
        for name in PolicyForm().fields:
            self.assertEqual(page.count(f'name="{name}"'), 1, name)

    def test_saving_the_page_as_it_is_changes_nothing(self):
        def state():
            row = ApprovalPolicy.objects.filter(kind="quality").values().get()
            return {k: v for k, v in row.items() if k not in ("updated_at", "updated_by_id", "routes", "ops_reviewers")}
        pol = ApprovalPolicy.get()
        pol.ops_review, pol.verify, pol.habit_days = False, False, 17   # stopped steps keep their values too
        pol.save()
        before = state()
        r = self.client.post(reverse("approval_settings"), self.boxes())
        self.assertEqual(r.status_code, 302)
        self.assertEqual(state(), before)

    def test_a_wrong_number_opens_its_step_and_says_why(self):
        data = self.boxes()
        data["capa_fix_hours"] = ["0"]
        r = self.client.post(reverse("approval_settings"), data)
        self.assertContains(r, "من 1 لـ 720 ساعة")
        step = next(s for s in r.context["steps"] if s["key"] == "capa")
        self.assertTrue(step["wrong"] and step["more_wrong"])

    def test_the_days_off_come_from_the_general_settings(self):
        s = GeneralSettings.get()
        s.weekend = [0]
        s.save()
        self.assertContains(self.client.get(reverse("approval_settings")), "الساعات أيام عمل، من غير الاتنين")

    def test_someone_who_only_sees_cannot_change(self):
        self.person("approval_settings.view")
        page = self.client.get(reverse("approval_settings"))
        self.assertNotContains(page, "حفظ الإعدادات")
        self.assertEqual(self.client.post(reverse("approval_settings"), {"approve_hours": 3}).status_code, 403)
