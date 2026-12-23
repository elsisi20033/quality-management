"""«الإعدادات العامة» (general.py, general_page.py) and the other numbers moved out of the code: changing a setting
changes what the app does — grades, the weekend, night visits, photos, location, the server's limits, the
protection checks and the complaints' default order channel."""
import datetime

from django import forms
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, ComplaintOption, GeneralSettings, PageHit, Profile, SecuritySettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class GeneralSettingsTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)   # the next test starts from the database, not this test's row

    def change(self, **values):
        s = GeneralSettings.get()
        for k, v in values.items():
            setattr(s, k, v)
        s.save()

    def form(self, **values):
        """The page's form as it is now, with `values` changed."""
        from ..general_page import GeneralForm
        f = GeneralForm(instance=GeneralSettings.get())
        data = {}
        for name, field in f.fields.items():
            value = f[name].value()
            if value is None or value is False or isinstance(f.fields[name], forms.FileField):
                continue   # an empty box, an unticked box, or a file box left as it is
            data[name] = value
        data.update(values)
        return data

    def test_page_and_permission(self):
        r = self.client.get(reverse("general_settings"))
        for title in ("الدرجات والأهداف", "أيام الإجازة والزيارة الليلية", "الصور", "حدود موارد الجهاز"):
            self.assertContains(r, title)
        self.assertContains(self.client.get(reverse("settings")), reverse("general_settings"))
        qm = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=qm, role="quality_manager")
        self.client.force_login(qm)
        self.assertEqual(self.client.get(reverse("general_settings")).status_code, 403)

    def test_saving_the_page_changes_the_grades(self):
        self.assertEqual(general.grade(80), "mid")
        r = self.client.post(reverse("general_settings"), self.form(grade_good=95, grade_mid=85))
        self.assertEqual(r.status_code, 302)
        self.assertEqual((general.grade(90), general.grade(80)), ("mid", "bad"))
        self.assertEqual(GeneralSettings.get().server_limits["cpu"], [70, 90])   # the limits kept as they were

    def test_wrong_values_are_refused(self):
        r = self.client.post(reverse("general_settings"), self.form(grade_good=70, grade_mid=80,
                                                                    weekend=list(range(7)),
                                                                    lim_cpu_warn="95", lim_cpu_crit="90"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "لازم تكون أقل من")
        self.assertContains(r, "لازم يفضل يوم شغل واحد")
        self.assertContains(r, "لازم يكون أكبر من الأصفر")
        self.assertEqual(GeneralSettings.get().grade_good, 90)

    def test_weekend_changes_the_deadlines(self):
        from ..workflow import add_hours, policy
        pol = policy("quality")
        pol.working_days = True
        thursday = timezone.make_aware(datetime.datetime(2026, 12, 10, 12, 0))
        self.assertEqual(add_hours(thursday, 24, pol).date(), datetime.date(2026, 12, 13))   # Friday, Saturday off
        self.change(weekend=[])
        self.assertEqual(add_hours(thursday, 24, pol).date(), datetime.date(2026, 12, 11))

    def test_night_hours(self):
        from ..models import is_night_time
        at = lambda h: timezone.make_aware(datetime.datetime(2026, 12, 10, h, 0))
        self.assertEqual((is_night_time(at(21)), is_night_time(at(18))), (True, False))
        self.change(night_from=17, night_to=19)
        self.assertEqual((is_night_time(at(21)), is_night_time(at(18))), (False, True))

    def test_photo_limit_on_the_form(self):
        Branch.objects.create(name="البحر")
        self.change(photos_item=2, image_side=900)
        r = self.client.get(reverse("entry"))
        self.assertContains(r, 'data-photo-side="900"')

    def test_location_and_server_limits(self):
        from ..monitor import level
        from ..tracking import is_inside
        branch = Branch(name="س", radius_m=100)
        self.assertTrue(is_inside(300, branch, 250))
        self.change(geo_accuracy_m=50, server_limits={"cpu": [10, 20]})
        self.assertFalse(is_inside(300, branch, 250))
        self.assertEqual((level("cpu", 15), level("mem", 90)), ("mid", "mid"))   # mem: its default limits

    def test_dashboard_shows_the_new_grade(self):
        self.change(grade_mid=60, grade_good=80)
        self.assertContains(self.client.get(reverse("help")), "<bdi>60%</bdi>")


class SecurityLimitTests(LoggedIn):
    def test_burst_limit_from_settings(self):
        from ..auto_use import too_fast
        u = User.objects.create_user("p", password="x")
        at = timezone.now() - datetime.timedelta(seconds=6)
        for k in range(4):
            PageHit.objects.create(user=u, at=at + datetime.timedelta(seconds=k * 2), path=f"/p{k}/")
        self.assertEqual(too_fast(u, at + datetime.timedelta(seconds=6)), "")
        s = SecuritySettings.get()
        s.burst_pages, s.burst_seconds = 3, 5
        s.save()
        self.assertIn("فتح 3 صفحات في 5 ثانية", too_fast(u, at + datetime.timedelta(seconds=6)))

    def test_advanced_limits_left_out_keep_their_value(self):
        self.client.post(reverse("security"), {"bot_guard": "on", "burst_pages": "8"})
        s = SecuritySettings.get()
        self.assertEqual((s.burst_pages, s.same_page_count), (8, 15))


class ComplaintChannelTests(LoggedIn):
    def test_default_channel_is_the_ticked_one(self):
        self.assertContains(self.client.get(reverse("complaint_new")), 'value="Hotline" checked')
        ComplaintOption.objects.filter(kind="channel").update(flag=False)
        ComplaintOption.objects.filter(kind="channel", name="Talabat").update(flag=True)
        self.assertContains(self.client.get(reverse("complaint_new")), 'value="Talabat" checked')
