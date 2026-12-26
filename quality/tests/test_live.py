"""«البرنامج يتحدّث لوحده»: what a page left open gets every minute (live/numbers.py), and a page asked for before the tap
(live/ahead.py). What the person sees of it is in test_live_browser.py."""
import datetime
import re

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .. import general
from ..models import Claim, GeneralSettings, Notification, Profile
from .helpers import TMP_MEDIA, ApprovalSetup, setUpModule, tearDownModule  # noqa: F401
from .test_query_count import Growth

AHEAD = {"HTTP_X_PAGE_AHEAD": "1"}   # how the service worker asks for a page before the tap


def switch(**values):
    s = GeneralSettings.get()
    for name, value in values.items():
        setattr(s, name, value)
    s.save()


def ids_on(page, name):
    """The rows of the list `name` in a page's HTML."""
    text = page.content.decode()
    start = text.index(f'data-fresh="{name}"')
    end = text.index("data-fresh-copy", start) if name.startswith("approvals") else len(text)
    return re.findall(r'data-fresh-id="(\w+)"', text[start:end])


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class NumbersTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)

    def asked(self, *lists, who=None):
        if who:
            self.client.force_login(who)
        return self.client.post(reverse("presence"), {"page": "/approvals/", "list": lists}).json()

    def test_what_waits_reaches_the_open_page(self):
        self.assertEqual(self.asked("approvals:all", who=self.qm), {"unread": 0, "lists": {"approvals:all": []}})
        self.save_visit(ra=0)
        e = self.visit()
        now = self.asked("approvals:all", "todo", who=self.qm)
        self.assertEqual(now["lists"], {"approvals:all": [f"visit{e.pk}"], "todo": []})
        self.assertEqual(now["unread"], self.qm.notifications.filter(read=False).count())
        self.assertGreater(now["unread"], 0)
        self.approve(e)
        self.assertEqual(self.asked("approvals:all", who=self.qm)["lists"], {"approvals:all": []})
        # now it is the branch manager's: on top of every page, and in their «الاعتماد»
        now = self.asked("todo", "approvals:visits", who=self.bm)
        self.assertEqual(now["lists"], {"todo": [f"t{e.pk}"], "approvals:visits": [f"visit{e.pk}"]})
        self.assertEqual(ids_on(self.client.get(reverse("list")), "todo"), [f"t{e.pk}"])
        self.assertContains(self.client.get(reverse("todo_bar")), reverse("capa", args=[e.pk]))

    def test_the_answer_is_what_the_page_shows_in_every_tab(self):
        self.save_visit(ra=0)
        self.save_visit(ra=0, date=self.date - datetime.timedelta(days=1))
        for kind in ("maintenance", "operations"):
            Claim.objects.create(branch=self.branch, kind=kind, equipment="تلاجة", problem="عطلانة",
                                 opened_by=self.bm, state="approve", deadline=self.visit().created_at)
        boss = self.user("boss", "admin")
        self.client.force_login(boss)
        tabs = [code for code, _, _ in self.client.get(reverse("approvals")).context["tabs"]]
        self.assertIn("maintenance", tabs)
        for tab in ["visits", *tabs]:
            with self.subTest(tab=tab):
                page = self.client.get(reverse("approvals"), {"show": tab})
                name = f"approvals:{tab}"
                self.assertEqual(self.asked(name)["lists"][name], ids_on(page, name))
        self.assertGreater(len(self.asked("approvals:all")["lists"]["approvals:all"]), 2)

    def test_only_lists_that_exist_and_only_this_persons(self):
        self.save_visit(ra=0)
        self.assertEqual(self.asked("approvals:all", "secret", "todo:x", who=self.ops)["lists"],
                         {"approvals:all": [], "todo:x": []})
        Notification.objects.create(user=self.ops, text="ليه هو")
        self.assertEqual(self.asked("notifications", who=self.insp)["lists"]["notifications"],
                         [f"n{pk}" for pk in self.insp.notifications.values_list("pk", flat=True)])

    def test_the_switch(self):
        switch(easy_live=False, live_seconds=45)
        self.client.force_login(self.qm)
        r = self.client.post(reverse("presence"), {"page": "/approvals/", "list": "approvals:all"})
        self.assertEqual((r.status_code, r.content), (204, b""))
        self.assertContains(self.client.get(reverse("approvals")), 'data-seconds="45"')


class QuestionsTests(Growth, TestCase):
    def test_the_same_number_of_questions_however_much_waits(self):
        self.client.force_login(self.boss)
        counts = []
        for more in (1, 6):
            self.add(more)
            with CaptureQueriesContext(connection) as asked:
                r = self.client.post(reverse("presence"), {"page": "/approvals/", "list": ["approvals:all", "todo"]})
            counts.append(len(asked))
        self.assertGreater(len(r.json()["lists"]["approvals:all"]), 10)
        self.assertLessEqual(counts[1], counts[0] + 5, counts)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class AheadTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)

    def test_a_page_nobody_looks_at_yet_leaves_no_trace(self):
        self.save_visit(ra=0)
        e = self.visit()
        self.client.force_login(self.qm)
        self.client.get(reverse("approvals"))
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "approve"})   # leaves a message waiting
        before = Profile.objects.get(user=self.qm).activity
        page = self.client.get(reverse("detail", args=[e.pk]), **AHEAD)
        self.assertContains(page, ' data-ahead="1"')
        self.assertNotContains(page, 'class="toast ')
        self.assertEqual(Profile.objects.get(user=self.qm).activity, before)
        page = self.client.get(reverse("detail", args=[e.pk]))   # opened for real: the message was kept for it
        self.assertContains(page, 'class="toast ')
        self.assertNotContains(page, ' data-ahead="1"')
        self.assertNotEqual(Profile.objects.get(user=self.qm).activity, before)

    def test_how_many_pages_is_a_setting(self):
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("approvals")), 'data-most="2"')
        switch(pages_ahead=0)
        self.assertNotContains(self.client.get(reverse("approvals")), "ahead.js")

    def test_the_service_worker_has_its_part(self):
        self.assertContains(self.client.get("/sw.js"), "function takeAhead")
