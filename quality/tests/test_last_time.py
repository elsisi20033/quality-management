"""«التقرير فاكر الفرع» (quality/previous/beside.py, ready_notes.py): beside each item of a new report what it had in the
branch's last one, and the notes written on it before. What a tap does is in test_last_time_browser.py."""
import datetime

from django.test import override_settings
from django.urls import reverse
from PIL import Image

from .. import general
from ..models import Branch, Evaluation, EvaluationLine, GeneralSettings, LinePhoto
from .helpers import TMP_MEDIA, ApprovalSetup, _jpeg, big_photo, setUpModule, tearDownModule  # noqa: F401


def switch(**values):
    s = GeneralSettings.get()
    for name, value in values.items():
        setattr(s, name, value)
    s.save()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class LastTimeTests(ApprovalSetup):
    """Items `a` and `b` of the branch, rated a week ago: `a` a problem with a note, `b` fine."""

    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)
        self.last = self.report(7, note="بقايا أكل على الرف الأوسط")
        self.client.force_login(self.insp)

    def report(self, days_ago, note="", branch=None, rating=0, **values):
        """A report of `days_ago` days, with `rating` and `note` on item `a`."""
        e = Evaluation.objects.create(branch=branch or self.branch, date=self.date - datetime.timedelta(days=days_ago),
                                      **{"status": "closed", "created_by": self.insp, **values})
        for item, r, n in ((self.a, rating, note), (self.b, 2, "")):
            EvaluationLine.objects.create(evaluation=e, item=item, section=item.section, item_name=item.name,
                                          max_score=10, rating=r, problem=r < 2, note=n)
        return e

    def form(self, **query):
        return self.client.get(reverse("entry"), {"branch": self.branch.pk, "date": self.date.isoformat(), "night": 0, **query})

    def tips(self, **query):
        return self.form(**query).context["beside"]["notes"].get(self.a.pk, [])

    def test_the_last_visit_beside_each_item(self):
        photo = LinePhoto.objects.create(line=self.last.lines.get(item=self.a), image=_jpeg())
        page = self.form()
        self.assertEqual({k: v.rating for k, v in page.context["beside"]["lines"].items()}, {self.a.pk: 0, self.b.pk: 2})
        self.assertContains(page, "<b>المرة اللي فاتت</b>", 2)
        self.assertContains(page, "بقايا أكل على الرف الأوسط")
        self.assertContains(page, f'<a href="{photo.image.url}"><img src="{photo.image.url}?small=1"')
        self.assertContains(page, "والصورة لازم تكون من النهارده")
        self.assertContains(page, "زي المرة اللي فاتت</button>", 1)   # only where there was a problem
        # nothing is filled in by itself: no rating chosen, an empty note, no photo
        self.assertEqual(page.context["selected"], {})
        self.assertNotContains(page, "checked>")
        self.assertContains(page, f'id="note_{self.a.pk}"')
        self.assertEqual(page.context["item_notes"], {})

    def test_the_forms_kept_for_no_connection_have_it_too(self):
        self.assertContains(self.form(blank=1), "<b>المرة اللي فاتت</b>", 2)

    def test_a_first_visit_and_a_report_being_corrected(self):
        first = (self.last.date - datetime.timedelta(days=1)).isoformat()
        self.assertIsNone(self.form(date=first).context["beside"]["report"])   # nothing before it
        again = self.report(0, status="returned")
        self.assertEqual(self.form().context["existing"], again)
        self.assertEqual(self.form().context["beside"]["report"], self.last)   # not itself

    def test_notes_written_before_the_most_used_first(self):
        for days, note in ((20, "الرف محتاج تنظيف"), (21, " الرف  محتاج تنظيف "), (22, "المطهر ناقص"), (15, "الباب مش بيقفل"),
                           (30, "بقايا أكل على الرف الأوسط"), (31, "ك" * 200), (32, "تمام")):
            self.report(days, note, rating=2 if note == "تمام" else 1)
        # last time's own note, a very long one and a note on a fine item aren't offered
        self.assertEqual(self.tips(), ["الرف محتاج تنظيف", "الباب مش بيقفل", "المطهر ناقص"])
        switch(note_tips=2)
        self.assertEqual(self.tips(), ["الرف محتاج تنظيف", "الباب مش بيقفل"])
        switch(note_tips=3, note_tips_days=30)
        self.report(40, "قديمة خالص")
        self.assertNotIn("قديمة خالص", self.tips())
        switch(note_tips=0)
        self.assertEqual(self.tips(), [])

    def test_only_from_reports_this_person_may_open(self):
        other = Branch.objects.create(name="الشروق")
        self.report(3, "ملاحظة فرع تاني", branch=other)
        self.report(2, "لسه ماتعتمدتش", status="pending", created_by=self.qm)
        self.assertNotIn("ملاحظة فرع تاني", self.tips())
        self.client.force_login(self.user("boss", "admin"))
        self.assertIn("ملاحظة فرع تاني", self.tips())

    def test_the_switch(self):
        switch(easy_last_time=False)
        page = self.form()
        self.assertNotContains(page, "المرة اللي فاتت")
        self.assertNotContains(page, "tips.js")

    def test_a_small_copy_of_a_photo(self):
        self.client.force_login(self.qm)
        line = self.last.lines.get(item=self.a)
        photo = LinePhoto.objects.create(line=line, image=big_photo(size=(1200, 900)))
        whole = b"".join(self.client.get(photo.image.url).streaming_content)
        r = self.client.get(photo.image.url + "?small=1")
        small = b"".join(r.streaming_content)
        self.assertLess(len(small), len(whole) / 4)
        import io
        self.assertEqual(max(Image.open(io.BytesIO(small)).size), 240)
        with self.settings(MEDIA_ACCEL_PREFIX="/_protected_media/"):   # behind nginx: the small one's name
            r = self.client.get(photo.image.url + "?small=1")
            self.assertRegex(r["X-Accel-Redirect"], r"^/_protected_media/thumbs/\w+_240\.jpg$")
        # the same people as the photo itself
        self.client.force_login(self.user("other", "inspector", [Branch.objects.create(name="الزهراء")]))
        self.assertEqual(self.client.get(photo.image.url + "?small=1").status_code, 404)
