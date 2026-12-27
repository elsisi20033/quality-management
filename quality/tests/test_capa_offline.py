"""The corrective action written with no connection, the server's side (approval/capa_phone.py, offline_visits.py): which pages
the phone keeps, what they carry for it, and the answers to what it uploads late, twice, or after the stage has ended.
The phone's side, in a real browser: test_capa_offline_browser.py."""
import datetime

from django.contrib.messages import get_messages
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..approval import missing_of, need_labels
from ..models import ApprovalPolicy, Branch, Evaluation, EvaluationLine
from .helpers import (  # noqa: F401  (setUpModule, tearDownModule: run before / after this file's tests)
    TMP_MEDIA,
    ApprovalSetup,
    _jpeg,
    set_general,
    setUpModule,
    tearDownModule,
)

PHONE = {"HTTP_X_ENTRY_SYNC": "1"}        # how offline.js sends what was waiting
COPY = {"HTTP_X_OFFLINE_COPY": "1"}       # how the service worker asks for a page to keep


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class CapaFromThePhoneTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)
        self.save_visit(ra=0, rb=2)
        self.e = self.visit()
        self.approve(self.e)
        self.a = self.e.actions.get()
        self.page = reverse("capa", args=[self.e.pk])
        self.item_url = reverse("capa_item_save", args=[self.e.pk, self.a.pk])
        self.photo_url = reverse("capa_photo_add", args=[self.e.pk, self.a.pk])
        self.client.force_login(self.bm)

    def send(self, url, data, **extra):
        """As the phone uploads it: the answer's status and JSON."""
        r = self.client.post(url, {**data, **extra}, **PHONE)
        return r.status_code, r.json()

    def written(self):
        pk = self.a.pk
        return {f"answer_{pk}": "action", f"cause_{pk}": "مفيش جدول تنظيف", f"immediate_{pk}": "اتنضفت",
                f"preventive_{pk}": "جدول تنظيف يومي موقّع", f"owner_{pk}": "مشرف الوردية",
                f"due_{pk}": (self.date + datetime.timedelta(days=3)).isoformat()}

    # ---------- which pages the phone keeps ----------
    def kept(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("offline_capa")).json()["pages"]

    def test_only_who_writes_the_action_keeps_its_page(self):
        page = self.kept(self.bm)[0]
        self.assertEqual((page["url"], page["branch"], page["date"]), (self.page, "البستان", self.date.isoformat()))
        self.assertEqual(self.kept(self.qm), [])

    def test_a_returned_action_is_a_new_stage_so_its_copy_is_made_again(self):
        before = self.kept(self.bm)[0]["stage"]
        self.e.refresh_from_db()
        self.e.status, self.e.stage_at = "capa_returned", timezone.now()
        self.e.save()
        self.assertNotEqual(self.kept(self.bm)[0]["stage"], before)

    def test_the_setting_says_how_many_and_zero_stops_it(self):
        other = Evaluation.objects.create(branch=self.branch, date=self.date - datetime.timedelta(days=3), status="capa",
                                          created_by=self.insp, stage_at=timezone.now())
        other.actions.create(line=EvaluationLine.objects.create(evaluation=other, item_name="بند", max_score=1, rating=0, problem=True))
        set_general(offline_capa=4)
        self.assertEqual(len(self.kept(self.bm)), 2)
        self.assertContains(self.client.get(self.page), 'data-keep-capa="4"')
        set_general(offline_capa=1)
        self.assertEqual(len(self.kept(self.bm)), 1)
        self.assertContains(self.client.get(self.page), "capa-offline.js")
        set_general(offline_capa=0)
        self.assertEqual(self.kept(self.bm), [])
        page = self.client.get(self.page)
        for part in ("capa-offline.js", "capaInfo", "capaNet"):
            self.assertNotContains(page, part)

    def test_the_help_page_speaks_of_it_only_while_it_is_on(self):
        question = "أكتب الإجراء التصحيحي من غير نت؟"
        self.assertContains(self.client.get(reverse("help")), question)
        set_general(offline_capa=0)
        self.assertNotContains(self.client.get(reverse("help")), question)

    def test_a_copy_says_so_in_the_pages_own_banner(self):
        copy = self.client.get(self.page, **COPY)
        self.assertContains(copy, 'data-copy="1"')
        self.assertContains(copy, 'data-net="copy"')
        self.assertNotContains(copy, 'id="copyBar"')
        self.assertNotContains(self.client.get(self.page), 'data-net="copy"')

    def test_the_reader_of_an_action_has_nothing_to_keep(self):
        self.client.force_login(self.qm)
        self.assertNotContains(self.client.get(self.page), "capaInfo")

    def test_the_page_carries_the_words_of_what_is_missing(self):
        """The phone has no server to ask, so it must say the same words the server would."""
        words = set(need_labels().values())
        pol = ApprovalPolicy.get("quality")
        for answer in ("", "action", "dept", "dispute"):
            self.a.answer, self.a.dispute = answer, "open" if answer == "dispute" else ""
            missing = missing_of(self.e, self.a, True, pol)
            self.assertTrue(missing)
            self.assertLessEqual(set(missing), words)

    # ---------- what the phone uploads ----------
    def test_a_photo_sent_twice_is_kept_once(self):
        first = self.send(self.photo_url, {"photo": _jpeg()}, uid="a1b2")
        again = self.send(self.photo_url, {"photo": _jpeg()}, uid="a1b2")
        self.assertEqual(first, again)
        self.send(self.photo_url, {"photo": _jpeg()}, uid="another")
        self.assertEqual(self.a.photos.count(), 2)

    def test_a_photo_that_cannot_be_read_says_why(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        status, data = self.send(self.photo_url, {"photo": SimpleUploadedFile("x.jpg", b"not a photo")})
        self.assertEqual(status, 422)
        self.assertTrue(data["errors"][0])

    def test_sending_answers_with_words_for_whatever_page_is_open(self):
        self.send(self.item_url, self.written())
        self.send(self.photo_url, {"photo": _jpeg()})
        status, data = self.send(self.page, {"action": "submit"}, offline="1")
        self.assertEqual((status, data["url"]), (200, reverse("detail", args=[self.e.pk])))
        self.assertIn("اتبعت الإجراء التصحيحي", data["text"])
        self.assertFalse(list(get_messages(self.client.get(self.page).wsgi_request)))   # said once
        self.e.refresh_from_db()
        self.assertNotIn(self.e.status, ("capa", "capa_returned"))

        # the phone didn't hear the answer and sends it again: nothing went wrong, so nothing is refused
        status, data = self.send(self.page, {"action": "submit"}, offline="1")
        self.assertEqual((status, data["text"]), (200, "الإجراء التصحيحي اتبعت."))

    def test_from_the_open_page_the_words_wait_for_the_next_one(self):
        self.send(self.item_url, self.written())
        self.send(self.photo_url, {"photo": _jpeg()})
        _, data = self.send(self.page, {"action": "submit"})
        self.assertEqual(data["text"], "")
        self.assertContains(self.client.get(data["url"]), "اتبعت الإجراء التصحيحي")

    def test_sent_with_something_missing_goes_back_to_the_page(self):
        status, data = self.send(self.page, {"action": "submit"}, offline="1")
        self.assertEqual(status, 200)
        self.assertIn(self.page, data["url"])
        self.e.refresh_from_db()
        self.assertEqual(self.e.status, "capa")

    def test_what_comes_after_the_stage_ended_is_refused_with_the_reason(self):
        self.e.status = "closed"
        self.e.save()
        status, data = self.send(self.item_url, self.written())
        self.assertEqual(status, 422)
        self.assertIn(f"«{self.e.status_label}»", data["errors"][0])
        self.assertEqual(self.send(self.photo_url, {"photo": _jpeg()})[0], 422)
        self.a.refresh_from_db()
        self.assertEqual((self.a.cause, self.a.photos.count()), ("", 0))
        # a page's own save is answered as before
        self.assertIn(self.client.post(self.item_url, self.written()).status_code, (403, 404))

    def test_an_item_that_closed_meanwhile(self):
        self.a.superseded = "clean"
        self.a.save()
        status, data = self.send(self.item_url, self.written())
        self.assertEqual(status, 422)
        self.assertIn("البند ده اتقفل", data["errors"][0])

    def test_a_visit_the_person_may_not_see_any_more(self):
        self.bm.profile.branches.set([Branch.objects.create(name="فرع تاني")])
        status, data = self.send(self.item_url, self.written())
        self.assertEqual((status, data["errors"]), (422, ["الزيارة دي مابقتش متاحة ليك."]))

    def test_only_what_changed_is_sent_so_the_rest_stays(self):
        self.send(self.item_url, self.written())
        self.send(self.item_url, {f"answer_{self.a.pk}": "action", f"cause_{self.a.pk}": "السبب اتغيّر"})
        self.a.refresh_from_db()
        self.assertEqual((self.a.cause, self.a.immediate, self.a.owner), ("السبب اتغيّر", "اتنضفت", "مشرف الوردية"))
