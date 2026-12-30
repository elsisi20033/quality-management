"""«تصحيح الكتابة» (quality/spelling/): what leaves the app, which service is asked, which changes are shown, the settings
and their keys, and keeping what was typed. No test calls a real service."""
import io
import json
import urllib.error
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from ..models import AuditEntry, Branch, Complaint, Evaluation, SpellingSettings
from ..spelling import changes, hiding, secret, services
from .helpers import LoggedIn, make_item, make_user, setUpModule, tearDownModule  # noqa: F401  (run around this file's tests)

URLOPEN = "quality.spelling.services.urllib.request.urlopen"


def answer(text, ask=()):
    """What a service sends back."""
    content = json.dumps({"text": text, "ask": [{"from": a, "to": b} for a, b in ask]})
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())


def refused(code):
    return urllib.error.HTTPError("https://x", code, "no", {}, io.BytesIO(b""))


def fixes(typed, corrected, ask=(), **more):
    """([(old, new)] of the changes, the same of the questions)."""
    parts, found, asked = changes.compare(typed, corrected, list(ask), **more)
    read = lambda rows: [("".join(parts[c["at"]:c["at"] + c["n"]]), c["to"]) for c in rows]
    return read(found), read(asked)


class ChangesTests(SimpleTestCase):
    def test_wrong_words_are_found_and_the_rest_stays(self):
        self.assertEqual(fixes("سرعة  تفيذ\nالطلب", "سرعة تنفيذ الطلب"), ([("تفيذ", "تنفيذ")], []))
        self.assertEqual(fixes("عدد لاصناف وانها ناقصه", "عدد الأصناف وأنها ناقصة")[0],
                         [("لاصناف", "الأصناف"), ("وانها", "وأنها"), ("ناقصه", "ناقصة")])

    def test_text_starting_with_a_space(self):
        self.assertEqual(fixes(" تفيذ الطلب", "تنفيذ الطلب")[0], [("تفيذ", "تنفيذ")])

    def test_two_words_that_are_one(self):
        self.assertEqual(fixes("نزل علطول من هنا", "نزل على طول من هنا")[0], [("علطول", "على طول")])

    def test_what_is_not_spelling_is_refused(self):
        for typed, corrected in [("العميلة رفضت", "الزبونة رفضت"),      # another word
                                 ("2 فول عادي", "3 فول عادي"),           # a number
                                 ("الاكل بارد", "الاكل كان بارد جدا"),   # words added
                                 ("الاكل بارد جدا", "الاكل بارد"),       # a word dropped
                                 ("كلم N1N تاني", "كلم N2N تاني")]:      # a hidden name
            self.assertEqual(fixes(typed, corrected), ([], []), typed)

    def test_opposite_meaning_is_asked_never_changed(self):
        ask = ([], [("بعد", "بعدم")])
        self.assertEqual(fixes("افاد بعد استلامه", "افاد بعدم استلامه"), ask)
        self.assertEqual(fixes("افاد بعد استلامه", "افاد بعد استلامه", [("بعد استلامه", "بعدم استلامه")]),
                         ([], [("بعد استلامه", "بعدم استلامه")]))

    def test_plain_slip_listed_as_a_question_is_an_ordinary_change(self):
        self.assertEqual(fixes("سرعة تفيذ", "سرعة تنفيذ", [("تفيذ", "تنفيذ")]), ([("تفيذ", "تنفيذ")], []))

    def test_kept_words_and_hamzas(self):
        self.assertEqual(fixes("كومبوو تفيذ", "كومبو تنفيذ", keep={"كومبوو"})[0], [("تفيذ", "تنفيذ")])
        self.assertEqual(fixes("العميله تفيذ", "العميلة تنفيذ", minor=False)[0], [("تفيذ", "تنفيذ")])


class HidingTests(SimpleTestCase):
    def test_names_and_long_numbers_are_hidden_and_come_back(self):
        text = "العميل محمد علي رقمه 01000000055 ولمحمد 2 فول"
        hidden, back = hiding.hide(text, ["محمد علي", ""])
        self.assertNotIn("محمد", hidden)
        self.assertNotIn("0100", hidden)
        self.assertIn("2 فول", hidden)
        self.assertEqual(hiding.show(hidden, back), text)


class SpellingSetup(LoggedIn):
    def setUp(self):
        services.wake()
        self.addCleanup(services.wake)
        self.set(gemini_key=secret.lock("gem-key"), groq_key=secret.lock("groq-key"))

    def set(self, **values):
        SpellingSettings.objects.filter(pk=SpellingSettings.get().pk).update(**values)

    def check(self, *answers, text="سرعة تفيذ الطلب", **more):
        """(what the page gets, the requests sent to the services, in order)."""
        with mock.patch(URLOPEN, side_effect=list(answers)) as sent:
            r = self.client.post(reverse("spelling_check"), {"place": "quality_notes", "text": text, **more})
        return r.json(), [c.args[0] for c in sent.call_args_list]


class CheckTests(SpellingSetup):
    good = "سرعة تنفيذ الطلب"

    def test_first_service_answers(self):
        got, sent = self.check(answer(self.good))
        self.assertEqual(got, {"ok": True, "parts": ["سرعة", " ", "تفيذ", " ", "الطلب"],
                               "changes": [{"at": 2, "n": 1, "to": "تنفيذ"}], "ask": []})
        self.assertEqual([r.host for r in sent], ["generativelanguage.googleapis.com"])
        self.assertEqual(sent[0].get_header("Authorization"), "Bearer gem-key")

    def test_other_service_when_the_first_is_late_or_finished(self):
        for problem in (TimeoutError(), refused(503), refused(429)):
            services.wake()
            got, sent = self.check(problem, answer(self.good))
            self.assertTrue(got["ok"])
            self.assertEqual([r.host for r in sent], ["generativelanguage.googleapis.com", "api.groq.com"])

    def test_service_whose_limit_ran_out_is_left_alone(self):
        self.check(refused(429), answer(self.good))
        _, sent = self.check(answer(self.good))
        self.assertEqual([r.host for r in sent], ["api.groq.com"])

    def test_no_service_answers(self):
        self.assertEqual(self.check(refused(429), TimeoutError())[0], {"ok": False})
        services.wake()
        self.assertEqual(self.check(io.BytesIO(b"oops"), io.BytesIO(b'{"choices": []}'))[0], {"ok": False})

    def test_settings_change_what_happens(self):
        self.set(first="groq", groq_model="other-model")
        _, sent = self.check(answer(self.good))
        self.assertEqual((sent[0].host, json.loads(sent[0].data)["model"]), ("api.groq.com", "other-model"))
        self.set(keep_words="تفيذ")
        self.assertEqual(self.check(answer(self.good))[0]["changes"], [])
        for off in ({"places": []}, {"places": ["quality_notes"], "enabled": False}):
            self.set(**off)
            self.assertEqual(self.check(), ({"ok": False}, []))

    def test_names_of_branches_are_kept(self):
        Branch.objects.create(name="البستانن")
        self.assertEqual(self.check(answer("فرع البستان"), text="فرع البستانن")[0]["changes"], [])

    def test_the_customer_is_not_sent(self):
        text = "سالي اتصلت من 01000000055"
        got, sent = self.check(answer("N2N اتصلت من N1N"), text=text, name=["سالي سلامة", ""])
        body = json.loads(sent[0].data)["messages"][1]["content"]
        self.assertNotIn("سالي", body)
        self.assertNotIn("0100", body)
        self.assertEqual("".join(got["parts"]), text)

    def test_only_for_who_may_write_there(self):
        self.client.force_login(make_user("viewer1", "viewer"))
        self.assertEqual(self.check(), ({"ok": False}, []))


class SettingsPageTests(SpellingSetup):
    def data(self, **more):
        return {"enabled": "on", "places": ["quality_notes"], "first": "gemini", "minor": "on", "wait_seconds": 12, "save_wait": 8,
                "rest_minutes": 10, "gemini_model": "g", "groq_model": "q", **more}

    def test_keys_are_encrypted_and_never_shown(self):
        r = self.client.post(reverse("spelling_settings"), self.data(gemini_key="new-key"))
        self.assertRedirects(r, reverse("spelling_settings"))
        s = SpellingSettings.get()
        self.assertNotIn("new-key", s.gemini_key)
        self.assertEqual((secret.unlock(s.gemini_key), secret.unlock(s.groq_key)), ("new-key", "groq-key"))
        page = self.client.get(reverse("spelling_settings")).content.decode()
        for hidden in ("new-key", "groq-key", s.gemini_key, s.groq_key):
            self.assertNotIn(hidden, page)
        log = json.dumps(list(AuditEntry.objects.values()), default=str)
        self.assertNotIn("new-key", log)
        self.assertNotIn(s.gemini_key, log)

    def test_wrong_key_is_refused_and_the_saved_one_stays(self):
        r = self.client.post(reverse("spelling_settings"), self.data(gemini_key="مفتاح غلط"))
        self.assertContains(r, "المفتاح مش صح")
        self.assertEqual(secret.unlock(SpellingSettings.get().gemini_key), "gem-key")

    def test_key_can_be_removed(self):
        self.client.post(reverse("spelling_settings"), self.data(drop_groq="on"))
        self.assertEqual(SpellingSettings.get().groq_key, "")

    def test_trying_the_keys(self):
        with mock.patch(URLOPEN, side_effect=[answer("تمام"), refused(401)]):
            r = self.client.post(reverse("spelling_try"), follow=True)
        self.assertContains(r, "Gemini: شغال")
        self.assertContains(r, "Groq: المفتاح مش صح")

    def test_only_for_who_changes_the_settings(self):
        self.client.force_login(make_user("insp1", "inspector"))
        self.assertNotEqual(self.client.get(reverse("spelling_settings")).status_code, 200)


class ComplaintTests(SpellingSetup):
    def save(self, url, **more):
        return self.client.post(url, {
            "phone": "01000000055", "customer": "عميل", "branch": self.branch.pk, "channel": "Talabat", "type": "نقص عدد",
            "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "تنفيذ", "action": "إرسال النواقص",
            "reply": "تقبل الاعتذار", "compensated": "0", **more})

    def setUp(self):
        super().setUp()
        self.branch = Branch.objects.create(name="الشروق")
        self.set(places=["complaint_details"])

    def test_off_until_chosen_in_the_settings(self):
        self.assertEqual(SpellingSettings().places, ["quality_notes"])
        self.set(places=SpellingSettings().places)
        self.assertNotContains(self.client.get(reverse("complaint_new")), "data-spelling")

    def test_panel_only_while_it_is_on(self):
        self.assertContains(self.client.get(reverse("complaint_new")), 'data-spelling="complaint_details"')
        self.assertNotContains(self.client.get(reverse("complaint_new")), 'data-spelling="complaint_notes"')
        self.set(gemini_key="", groq_key="")
        self.assertNotContains(self.client.get(reverse("complaint_new")), "data-spelling")

    def test_what_was_typed_is_kept_and_shown(self):
        self.save(reverse("complaint_new"), typed_details="تفيذ")
        c = Complaint.objects.get()
        self.assertEqual((c.details, c.typed), ("تنفيذ", {"details": "تفيذ"}))
        page = self.client.get(reverse("complaint_detail", args=[c.pk]))
        self.assertContains(page, "النص قبل التصحيح")
        # corrected again on an edit: the first text stays
        self.save(reverse("complaint_edit", args=[c.pk]), date=c.date.isoformat(), details="تنفيذ الطلب", typed_details="تنفيذ الطلبب")
        c.refresh_from_db()
        self.assertEqual((c.details, c.typed), ("تنفيذ الطلب", {"details": "تفيذ"}))

    def test_nothing_kept_with_no_correction(self):
        self.save(reverse("complaint_new"))
        self.assertEqual(Complaint.objects.get().typed, {})


class QualityNotesTests(SpellingSetup):
    def setUp(self):
        super().setUp()
        self.branch = Branch.objects.create(name="الشروق")
        self.item = make_item("نظافة الثلاجة", section="النظافة")
        self.page = reverse("entry") + f"?branch={self.branch.pk}"

    def save(self, note, typed="", **more):
        self.client.post(reverse("entry"), {
            "branch": self.branch.pk, "date": "2026-12-01", f"item_{self.item.pk}": "2", "night_set": "1",
            f"note_{self.item.pk}": note, f"typed_note_{self.item.pk}": typed, **more})
        return Evaluation.objects.get()

    def test_panel_under_every_note_while_it_is_on(self):
        page = self.client.get(self.page)
        self.assertContains(page, f'data-for="note_{self.item.pk}"')
        self.assertContains(page, 'data-for="notes"')
        self.set(places=["complaint_details"])
        self.assertNotContains(self.client.get(self.page), "data-spelling")

    def test_only_on_the_quality_report(self):
        self.assertNotContains(self.client.get(self.page + "&report=maintenance"), "data-spelling")

    def test_what_was_typed_is_kept_and_shown(self):
        e = self.save("تنفيذ", "تفيذ", notes="العميلة", typed_notes="العميله")
        self.assertEqual((e.notes, e.typed_notes), ("العميلة", "العميله"))
        self.assertEqual(e.lines.get().typed_note, "تفيذ")
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "النص قبل التصحيح", count=2)
        # corrected again on an edit: the first text stays, and an emptied note keeps none
        e = self.save("تنفيذ الطلب", "تنفيذ الطلبب", typed_notes="العميله")
        self.assertEqual((e.typed_notes, e.lines.get().typed_note), ("", "تفيذ"))

    def test_nothing_kept_with_no_correction(self):
        e = self.save("تنفيذ")
        self.assertEqual((e.typed_notes, e.lines.get().typed_note), ("", ""))
        self.assertNotContains(self.client.get(reverse("detail", args=[e.pk])), "النص قبل التصحيح")

    def test_typed_text_comes_back_when_the_form_has_a_mistake(self):
        r = self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-12-01", "notes": "تنفيذ", "typed_notes": "تفيذ"})
        self.assertContains(r, 'name="typed_notes" value="تفيذ"')
