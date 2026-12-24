"""Videos of a complaint: uploading one with the complaint, the settings (how many, how big, which kinds), refusing
a file that isn't a video, watching it (with «Range»), deleting it, and «موثقة»."""
import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from ..general import current as general
from ..models import Branch, Complaint, ComplaintVideo, GeneralSettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

TMP_MEDIA = tempfile.mkdtemp(prefix="qa-videos-")


def mp4(name="v.mp4", size=2000):
    """A small file that starts the way an MP4 does (the check looks at its first bytes, not the whole film)."""
    head = b"\x00\x00\x00\x18ftypmp42"
    return SimpleUploadedFile(name, head + b"\x00" * (size - len(head)), content_type="video/mp4")


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ComplaintVideoTests(LoggedIn):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.branch = Branch.objects.create(name="الشروق")

    def data(self, **extra):
        d = {"phone": "01000000055", "customer": "عميل", "branch": self.branch.pk, "channel": "Talabat",
             "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس",
             "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0"}
        d.update(extra)
        return d

    def settings_set(self, **values):
        s = GeneralSettings.get()
        for k, v in values.items():
            setattr(s, k, v)
        s.save()

    def test_upload_watch_and_delete(self):
        self.assertContains(self.client.get(reverse("complaint_new")), 'name="videos"')
        r = self.client.post(reverse("complaint_new"), self.data(videos=mp4()))
        self.assertEqual(r.status_code, 302)
        c = Complaint.objects.get()
        v = c.videos.get()
        self.assertEqual((v.kind, v.size_bytes, c.documented), ("mp4", 2000, True))
        self.assertTrue(v.file.name.startswith("complaints/videos/") and v.file.name.endswith(".mp4"))
        self.assertContains(self.client.get(reverse("complaint_detail", args=[c.pk])), "<video")
        # the player asks for a part of it
        url = "/media/" + v.file.name
        part = self.client.get(url, HTTP_RANGE="bytes=0-99")
        self.assertEqual((part.status_code, part["Content-Range"], part["Content-Type"]), (206, "bytes 0-99/2000", "video/mp4"))
        self.assertEqual(len(b"".join(part.streaming_content)), 100)
        whole = self.client.get(url)
        # read to the end through the test client (closing the answer by hand closes the database connection)
        self.assertEqual((whole.status_code, len(b"".join(whole.streaming_content))), (200, 2000))
        # deleted from the complaint's page: the file goes, and it isn't «موثقة» any more
        path = v.file.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("complaint_video_delete", args=[v.pk]))
        c.refresh_from_db()
        self.assertFalse(ComplaintVideo.objects.exists())
        self.assertFalse(c.documented)
        self.assertFalse(os.path.exists(path))

    def test_not_a_video_or_kind_not_allowed(self):
        fake = SimpleUploadedFile("x.mp4", b"<html>hello</html>" * 20, content_type="video/mp4")
        r = self.client.post(reverse("complaint_new"), self.data(videos=fake))
        self.assertContains(r, "الملف ده مش فيديو")
        r = self.client.post(reverse("complaint_new"), self.data(videos=mp4("x.avi")))
        self.assertContains(r, "نوع الفيديو مش مسموح")
        self.assertFalse(Complaint.objects.exists())

    def test_settings_change_count_size_and_kinds(self):
        # the count: 0 = no videos at all (no box on the form, and the server refuses one)
        self.settings_set(videos_complaint=0)
        self.assertNotContains(self.client.get(reverse("complaint_new")), 'name="videos"')
        r = self.client.post(reverse("complaint_new"), self.data(videos=mp4()))
        self.assertContains(r, "رفع الفيديو مقفول")
        # two allowed
        self.settings_set(videos_complaint=2)
        r = self.client.post(reverse("complaint_new"), self.data(videos=[mp4("a.mp4"), mp4("b.mp4"), mp4("c.mp4")]))
        self.assertContains(r, "أقصى عدد فيديوهات 2")
        # the size
        self.settings_set(video_mb=1)
        r = self.client.post(reverse("complaint_new"), self.data(videos=mp4(size=2 * 1024 * 1024)))
        self.assertContains(r, "الفيديو أكبر من 1 ميجا")
        # the kinds: MOV off, then on
        self.settings_set(video_kinds=["mp4"])
        r = self.client.post(reverse("complaint_new"), self.data(videos=mp4("iphone.mov")))
        self.assertContains(r, "نوع الفيديو مش مسموح")
        self.settings_set(video_kinds=["mp4", "mov"])
        self.client.post(reverse("complaint_new"), self.data(videos=mp4("iphone.mov")))
        self.assertEqual(ComplaintVideo.objects.get().kind, "mov")

    def test_settings_page(self):
        url = reverse("general_settings")
        page = self.client.get(url)
        self.assertContains(page, "أقصى فيديوهات للشكوى")
        form = page.context["form"]
        data = {name: form[name].value() for name in form.fields if name != "logo"}   # the logo box left empty
        data = {k: v for k, v in data.items() if v is not None and v is not False}
        data.update(videos_complaint=3, video_mb=40, video_kinds=["mp4", "webm"])
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302)
        s = general()
        self.assertEqual((s.videos_complaint, s.video_mb, s.video_kinds), (3, 40, ["mp4", "webm"]))
        # too much for one request (nginx takes 300 MB)
        data.update(videos_complaint=5, video_mb=100)
        self.assertContains(self.client.post(url, data), "لازم تكون أقل من")
        # videos on but no kind chosen
        data.update(videos_complaint=1, video_mb=50, video_kinds=[])
        self.assertContains(self.client.post(url, data), "اختار نوع واحد على الأقل")

    def test_scoped_and_kept_out_of_others(self):
        self.client.post(reverse("complaint_new"), self.data(videos=mp4()))
        v = ComplaintVideo.objects.get()
        self.client.logout()
        self.assertNotEqual(self.client.get("/media/" + v.file.name).status_code, 200)
