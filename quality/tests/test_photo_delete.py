"""Deleting a photo uploaded by mistake: on a report (whoever may edit it; a problem keeps its last required
photo) and on a complaint (whoever may edit complaints); the corrective action's photo is ticked on its form."""
from django.test import TestCase
from django.urls import reverse

from ..models import ComplaintEvent, LinePhoto
from .helpers import LoggedIn, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from . import test_approval   # the module, so its tests don't run twice from here
from . import test_complaint_followup   # the module, so its tests don't run twice from here


class ReportPhotoDeleteTests(TestCase):
    setUp = test_approval.ApprovalTests.setUp
    user = test_approval.ApprovalTests.user
    save_visit = test_approval.ApprovalTests.save_visit
    visit = test_approval.ApprovalTests.visit
    approve = test_approval.ApprovalTests.approve
    write_capa = test_approval.ApprovalTests.write_capa

    def two_photos(self):
        self.save_visit(ra=0)
        e = self.visit()
        line = e.lines.get(item=self.a)
        LinePhoto.objects.create(line=line, image=_jpeg("second.jpg"))
        return e, line

    def delete(self, photo, who):
        self.client.force_login(who)
        return self.client.post(reverse("line_photo_delete", args=[photo.pk]))

    def test_author_deletes_a_photo(self):
        e, line = self.two_photos()
        self.client.force_login(self.insp)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "امسح الصورة")
        self.delete(line.photos.last(), self.insp)
        self.assertEqual(line.photos.count(), 1)
        self.assertTrue(any(d["kind"] == "photos_removed" for h in e.changes.all() for d in h.details))

    def test_last_required_photo_stays(self):
        e, line = self.two_photos()
        self.delete(line.photos.first(), self.insp)
        self.delete(line.photos.first(), self.insp)
        self.assertEqual(line.photos.count(), 1)

    def test_who_may_not_edit_cannot_delete(self):
        e, line = self.two_photos()
        self.delete(line.photos.first(), self.bm)   # doesn't even see it before the approval
        self.assertEqual(line.photos.count(), 2)
        self.approve(e)   # approved: locked for the supervisor, and the branch manager never edits it
        for who in (self.insp, self.bm):
            self.client.force_login(who)
            self.assertNotContains(self.client.get(reverse("detail", args=[e.pk])), "امسح الصورة")
            self.delete(line.photos.first(), who)
        self.assertEqual(line.photos.count(), 2)

    def test_corrective_action_photo_is_ticked_off(self):
        self.save_visit(ra=0)
        e = self.visit()
        self.approve(e)
        self.write_capa(e, action="save")
        a = e.actions.get()
        self.assertEqual(a.photos.count(), 1)
        self.client.force_login(self.bm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "save", f"del_aphoto_{a.pk}": a.photos.get().pk})
        self.assertEqual(a.photos.count(), 0)


class ComplaintPhotoDeleteTests(LoggedIn):
    setUp = test_complaint_followup.ComplaintFollowupTests.setUp
    user = test_complaint_followup.ComplaintFollowupTests.user
    new = test_complaint_followup.ComplaintFollowupTests.new

    def test_delete_a_complaint_photo(self):
        c = self.new(photos=_jpeg())
        self.assertEqual((c.photos.count(), c.documented), (1, True))
        r = self.client.get(reverse("complaint_detail", args=[c.pk]))
        self.assertContains(r, "امسح الصورة")
        # a branch manager may not edit complaints
        self.client.force_login(self.bm)
        self.client.post(reverse("complaint_photo_delete", args=[c.photos.get().pk]))
        self.assertEqual(c.photos.count(), 1)
        self.client.force_login(self.admin_user)
        self.client.post(reverse("complaint_photo_delete", args=[c.photos.get().pk]))
        c.refresh_from_db()
        self.assertEqual((c.photos.count(), c.documented), (0, False))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="مسح صورة").exists())


class PhotoPickerTests(LoggedIn):
    """The forms pick photos with «صوّر» and «من الملفات», added to each other (photo-picker.js)."""

    def test_forms_use_the_picker(self):
        from ..models import Branch
        Branch.objects.create(name="البحر")
        for url in (reverse("complaint_new"), reverse("supplier_new")):
            r = self.client.get(url)
            self.assertContains(r, "data-picker")
            self.assertContains(r, 'capture="environment"')
            self.assertContains(r, "من الملفات")
            self.assertContains(r, 'name="photos" id="f-photos"')

