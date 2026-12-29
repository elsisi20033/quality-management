"""«فيديوهات الشرح» (quality/guides/): who sees which video, the card and «شرح الصفحة دي», how far a person got, the settings,
the uploaded files, «مين اتفرج» and its reminder, and loading a folder of videos."""
import datetime
import json
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..guides.places import PLACES
from ..models import AlertSetting, DeletedRecord, GuideSettings, GuideVideo, GuideView
from ..permissions import landing
from .helpers import TMP_MEDIA, LoggedIn, make_user, setUpModule, tearDownModule  # noqa: F401  (run around this file's tests)


def mp4_bytes(seconds=100, pad=0):
    """The smallest file that says it is an MP4 of this length."""
    def box(kind, body):
        return (len(body) + 8).to_bytes(4, "big") + kind + body
    length = bytes(12) + (1000).to_bytes(4, "big") + (seconds * 1000).to_bytes(4, "big") + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4)) + box(b"mdat", bytes(pad)) + box(b"moov", box(b"mvhd", length))


def upload(seconds=100, pad=0, name="v.mp4"):
    return SimpleUploadedFile(name, mp4_bytes(seconds, pad), content_type="video/mp4")


def make_guide(title="شرح شغل المفتش", jobs=("inspector",), for_job=True, seconds=100, **extra):
    return GuideVideo.objects.create(title=title, jobs=list(jobs), for_job=for_job, seconds=seconds, size_bytes=100,
                                     file=upload(seconds), **extra)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class GuideSetup(TestCase):
    """An inspector with a video of the job and a video of a topic."""

    def setUp(self):
        self.user = make_user("insp", "inspector")
        self.video = make_guide()
        self.topic = make_guide("ازاي تكتب بلاغ", for_job=False, places=["claims"])
        self.client.force_login(self.user)

    def setting(self, **values):
        GuideSettings.objects.filter(pk=GuideSettings.get().pk).update(**values)

    def seen(self, at, video=None):
        return self.client.post(reverse("guide_seen", args=[(video or self.video).pk]), {"at": at})

    def first_page(self):
        return self.client.get(reverse(landing(self.user)))


class WatchingTests(GuideSetup):

    def test_page_shows_the_videos_of_the_job_only(self):
        make_guide("شغل مدير الفرع", jobs=["branch_manager"])
        make_guide("فيديو واقف", active=False)
        page = self.client.get(reverse("guides"))
        self.assertEqual([v.title for v in page.context["job_videos"]], ["شرح شغل المفتش"])
        self.assertEqual([v.title for v in page.context["topics"]], ["ازاي تكتب بلاغ"])
        self.assertContains(page, "لسه متفرجتش")
        self.assertContains(page, "1:40")

    def test_menu_has_the_page_only_when_there_is_a_video(self):
        self.assertContains(self.client.get(reverse("help")), reverse("guides"))
        self.client.force_login(make_user("bm", "branch_manager"))
        self.assertNotContains(self.client.get(reverse("help")), reverse("guides"))

    def test_place_is_kept_and_far_enough_is_watched(self):
        self.assertFalse(self.seen(42).json()["done"])
        self.assertContains(self.client.get(reverse("guides")), "0:42")
        self.assertFalse(self.seen(89).json()["done"])
        self.assertTrue(self.seen(90).json()["done"])
        self.assertTrue(self.seen(5).json()["done"])   # watching it again doesn't undo it
        self.assertContains(self.client.get(reverse("guides")), "✓ اتفرجت")

    def test_done_percent_setting(self):
        self.setting(done_percent=50)
        self.assertTrue(self.seen(50).json()["done"])

    def test_place_past_the_end_or_not_a_number(self):
        self.seen(5000)
        self.assertEqual(GuideView.objects.get().at, 100)
        for wrong in ("", "-5", "1.5", "٣", "9" * 30):
            self.assertEqual(self.seen(wrong).status_code, 400)

    def test_other_jobs_video_is_refused(self):
        other = make_guide("شغل مدير الفرع", jobs=["branch_manager"])
        self.assertEqual(self.seen(5, other).status_code, 403)
        self.assertEqual(self.client.get(other.file.url).status_code, 404)
        self.assertFalse(GuideView.objects.exists())

    def test_file_needs_login_and_is_sent_in_parts(self):
        r = self.client.get(self.video.file.url, HTTP_RANGE="bytes=0-9")
        self.assertEqual((r.status_code, r["Content-Type"]), (206, "video/mp4"))
        self.assertEqual(b"".join(r.streaming_content), mp4_bytes()[:10])
        with override_settings(MEDIA_ACCEL_PREFIX="/protected/"):
            r = self.client.get(self.video.file.url)
        self.assertEqual(r["X-Accel-Redirect"], f"/protected/{self.video.file.name}")
        self.client.logout()
        self.assertNotEqual(self.client.get(self.video.file.url).status_code, 200)


class CardTests(GuideSetup):

    def test_card_on_the_first_page_only(self):
        self.assertContains(self.first_page(), 'id="guideCard"')
        self.assertContains(self.first_page(), 'id="guideDlg"', count=1)
        self.assertNotContains(self.client.get(reverse("help")), 'id="guideCard"')

    def test_card_goes_when_watched(self):
        self.seen(30)
        self.assertContains(self.first_page(), "كمّل الفيديو")
        self.seen(100)
        self.assertNotContains(self.first_page(), 'id="guideCard"')

    def test_card_goes_when_closed(self):
        self.client.post(reverse("guide_hide", args=[self.video.pk]))
        self.assertNotContains(self.first_page(), 'id="guideCard"')
        self.assertContains(self.client.get(reverse("guides")), self.video.title)

    def test_card_settings(self):
        self.setting(card_title="شوف شغلك ماشي ازاي")
        self.assertContains(self.first_page(), "شوف شغلك ماشي ازاي")
        self.setting(home_card=False)
        self.assertNotContains(self.first_page(), 'id="guideCard"')

    def test_no_card_for_a_topic(self):
        self.video.delete()
        self.assertNotContains(self.first_page(), 'id="guideCard"')


class PageButtonTests(GuideSetup):

    def test_button_on_the_page_of_the_video(self):
        make_guide("تاني", for_job=False, places=["claims"], order=5)
        page = self.client.get(reverse("claims"))
        self.assertContains(page, "شرح الصفحة دي", count=1)
        self.assertContains(page, self.topic.file.url)
        self.assertNotContains(self.client.get(reverse("entry")), "شرح الصفحة دي")

    def test_button_setting(self):
        self.setting(page_button=False)
        self.assertNotContains(self.client.get(reverse("claims")), "شرح الصفحة دي")

    def test_every_place_has_its_button_in_a_page(self):
        folder = Path(settings.BASE_DIR) / "quality/templates/quality"
        pages = "".join(p.read_text(encoding="utf-8") for p in folder.rglob("*.html"))
        for place, _ in PLACES:
            self.assertIn('{% guide_button "' + place + '" %}', pages)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class SettingsTests(LoggedIn):

    def save(self, video=None, **data):
        url = reverse("guide_edit", args=[video.pk]) if video else reverse("guide_new")
        return self.client.post(url, {"title": "الشكاوى", "jobs": ["inspector"], "places": ["complaints"], "order": 1,
                                      "active": "on", **data})

    def test_add_a_video(self):
        self.assertRedirects(self.save(upload=upload(75, pad=3 * 1024 * 1024)), reverse("guide_settings"))
        video = GuideVideo.objects.get()
        self.assertEqual((video.seconds, video.size_mb, video.jobs, video.places), (75, 3, ["inspector"], ["complaints"]))
        self.assertContains(self.client.get(reverse("guide_settings")), "الشكاوى")

    def test_wrong_files_are_refused(self):
        self.assertContains(self.save(), "اختار ملف الفيديو")
        text = SimpleUploadedFile("v.mp4", b"not a video at all", content_type="video/mp4")
        self.assertContains(self.save(upload=text), "مش فيديو MP4 سليم")
        self.assertContains(self.save(upload=upload(), jobs=[]), "اختار وظيفة واحدة")
        self.assertFalse(GuideVideo.objects.exists())

    def test_size_limit_setting(self):
        GuideSettings.get()
        GuideSettings.objects.update(max_mb=5)
        self.assertContains(self.save(upload=upload(pad=6 * 1024 * 1024)), "أكبر من 5 ميجا")
        GuideSettings.objects.update(max_mb=10)
        self.assertEqual(self.save(upload=upload(pad=6 * 1024 * 1024)).status_code, 302)

    def test_change_the_video(self):
        video = make_guide()
        old = video.file.name
        self.save(video)
        video.refresh_from_db()
        self.assertEqual((video.title, video.file.name, video.for_job), ("الشكاوى", old, False))
        with self.captureOnCommitCallbacks(execute=True):
            self.save(video, upload=upload(30))
        video.refresh_from_db()
        self.assertNotEqual(video.file.name, old)
        self.assertEqual(video.seconds, 30)
        self.assertFalse((Path(TMP_MEDIA) / old).exists())

    def test_delete_and_bring_back(self):
        video = make_guide()
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(reverse("guide_delete", args=[video.pk]), follow=True)
        self.assertContains(page, "تراجع")
        self.assertFalse(GuideVideo.objects.exists())
        self.client.post(reverse("deleted_restore", args=[DeletedRecord.objects.get().pk]))
        back = GuideVideo.objects.get()
        self.assertEqual((back.title, back.jobs), (video.title, video.jobs))
        self.assertTrue((Path(TMP_MEDIA) / back.file.name).exists())

    def test_save_settings(self):
        self.client.post(reverse("guide_settings"), {"card_title": "اتفرج", "done_percent": 70, "remind_days": 2,
                                                     "max_mb": 40, "page_button": "on"})
        s = GuideSettings.get()
        self.assertEqual((s.home_card, s.page_button, s.done_percent, s.max_mb), (False, True, 70, 40))

    def test_only_with_the_permission(self):
        video = make_guide()
        self.client.force_login(make_user("insp", "inspector"))
        for name, args in (("guide_settings", []), ("guide_new", []), ("guide_edit", [video.pk]), ("guide_watched", [])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403, name)
        for name, args in (("guide_delete", [video.pk]), ("guide_remind", [])):
            self.assertEqual(self.client.post(reverse(name, args=args)).status_code, 403, name)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class WatchedTests(LoggedIn):

    def setUp(self):
        self.video = make_guide()
        self.people = [make_user(name, "inspector") for name in ("one", "two", "three")]
        make_user("bm", "branch_manager")   # this job has no video
        now = timezone.now()
        GuideView.objects.create(video=self.video, user=self.people[0], at=100, done_at=now)
        GuideView.objects.create(video=self.video, user=self.people[1], at=20)

    def remind(self):
        self.client.post(reverse("guide_remind"))
        return [u.notifications.filter(kind="guides").count() for u in self.people]

    def test_totals(self):
        page = self.client.get(reverse("guide_watched"))
        self.assertEqual([page.context[k] for k in ("done", "started", "never", "to_remind")], [1, 1, 1, 2])
        self.assertEqual([(j["done"], j["all"], j["percent"]) for j in page.context["jobs"]], [(1, 3, 33)])

    def test_reminder_goes_to_those_left_and_not_twice(self):
        self.assertEqual(self.remind(), [0, 1, 1])
        note = self.people[1].notifications.get()
        self.assertIn(self.video.title, note.text)
        self.assertEqual(note.url, reverse("guides"))
        self.assertEqual(self.remind(), [0, 1, 1])

    def test_remind_days_setting(self):
        self.remind()
        GuideView.objects.update(reminded_at=timezone.now() - datetime.timedelta(days=2))
        GuideSettings.objects.update(remind_days=3)
        self.assertEqual(self.remind(), [0, 1, 1])
        GuideSettings.objects.update(remind_days=1)
        self.assertEqual(self.remind(), [0, 2, 2])

    def test_reminder_switched_off(self):
        AlertSetting.objects.update_or_create(key="guides.remind", defaults={"on": False})
        self.assertEqual(self.remind(), [0, 0, 0])
        self.assertFalse(GuideView.objects.filter(reminded_at__isnull=False).exists())


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class LoadGuidesTests(TestCase):

    def test_load_a_folder_twice(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "1.mp4").write_bytes(mp4_bytes(61))
        (folder / "2.mp4").write_bytes(b"broken")
        entry = {"file": "1.mp4", "title": "الشكاوى", "jobs": ["مدير النظام", "وظيفة مش موجودة"], "places": ["complaints", "x"]}
        (folder / "guides.json").write_text(json.dumps([entry, {**entry, "file": "2.mp4", "title": "بايظ"}]))
        for _ in range(2):
            with open(folder / "said.txt", "w") as said:
                call_command("load_guides", str(folder), stdout=said)
        video = GuideVideo.objects.get()
        self.assertEqual((video.title, video.seconds, video.jobs, video.places), ("الشكاوى", 61, ["admin"], ["complaints"]))
        self.assertIn("موجود قبل كده", (folder / "said.txt").read_text())
