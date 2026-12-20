"""The branch's complaints next to its quality visits (complaints/visits.py): listed on the new report page and a
visit's page, the items linked to their type marked «فيه شكوى», the link edited in «إعدادات الشكاوى», and switched
off from «الإعدادات العامة»."""
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Complaint, ComplaintType, Evaluation, GeneralSettings
from ..permissions import forget_roles
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintVisitTests(ApprovalSetup):

    def setUp(self):
        super().setUp()
        # the inspector sees the branch's complaints in these tests
        from ..models import Role
        r = Role.objects.get(code="inspector")
        r.caps = [*r.caps, "complaint.view"]
        r.save()
        forget_roles()
        self.type = ComplaintType.objects.get(name="جودة")
        self.type.items.add(self.a)
        Complaint.objects.create(date=timezone.localdate(), branch=self.branch, phone="01000000000",
                                 channel="Hotline", type="جودة", cause="البرودة", responsible="الفرع - تجهيز",
                                 details="بارد", action="اعتذار وتوضيح فقط", reply="تقبل الاعتذار")

    def setting(self, **values):
        self.addCleanup(general.forget)
        GeneralSettings.objects.filter(pk=GeneralSettings.get().pk).update(**values)
        general.forget()

    def entry_page(self):
        self.client.force_login(self.insp)
        return self.client.get(reverse("entry"), {"branch": self.branch.pk,
                                                  "date": timezone.localdate().isoformat()}).content.decode()

    def test_the_new_report_page_lists_them_and_marks_the_item(self):
        page = self.entry_page()
        self.assertIn("شكاوى الفرع في آخر", page)
        self.assertEqual(page.count("💬 فيه شكوى"), 1)   # only item A is linked

    def test_a_visits_page_marks_the_item(self):
        self.save_visit(ra=2, rb=2, date=timezone.localdate())
        e = Evaluation.objects.get(date=timezone.localdate())
        page = self.client.get(reverse("detail", args=[e.pk])).content.decode()
        self.assertIn("💬 فيه شكوى", page)

    def test_switched_off_from_the_settings(self):
        self.setting(complaint_days=0)
        self.assertNotIn("💬 فيه شكوى", self.entry_page())

    def test_without_the_complaints_permission_nothing_shows(self):
        self.client.force_login(self.bm)   # branch managers see complaints by default: take it away
        from ..models import Role
        r = Role.objects.get(code="inspector")
        r.caps = [c for c in r.caps if c != "complaint.view"]
        r.save()
        forget_roles()
        self.assertNotIn("شكاوى الفرع في آخر", self.entry_page())

    def test_the_link_is_edited_in_the_complaint_settings(self):
        self.client.force_login(self.qm)
        self.client.post(reverse("complaint_settings") + "?tab=types",
                         {"what": "type", "action": "save", "pk": self.type.pk, "name": self.type.name,
                          "active": "1", "items_set": "1", "item": [str(self.b.pk)], "tab": "types"})
        self.assertEqual(list(self.type.items.all()), [self.b])
