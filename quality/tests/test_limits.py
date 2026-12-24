"""Limits that keep one request from holding the whole app: dates, numbers, pictures, exports and PDF files."""
import datetime
import io
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from PIL import Image

from .. import images, pdf
from ..builder.run import _typed
from ..dates import day_of
from ..exports import direct, runner
from ..models import Branch, Evaluation, GeneralSettings, ReportExport
from ..templatetags.quality_tags import css_text
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401


class ReadingTests(TestCase):
    def test_a_far_day_is_not_a_day(self):
        self.assertEqual(day_of("2026-12-01"), datetime.date(2026, 12, 1))
        for bad in ("0001-01-01", "9999-12-31", "x", "", None):
            self.assertIsNone(day_of(bad))

    def test_numbers_the_database_cannot_compare(self):
        class Money:
            kind = "num"
        self.assertEqual(_typed(Money, "٥٠.٥"), Decimal("50.5"))
        for bad in ("1e999999", "NaN", "Infinity", "1e-9999"):
            self.assertIsNone(_typed(Money, bad))

    def test_too_many_pixels_refused_before_opening(self):
        out = io.BytesIO()
        Image.new("1", (100, 100)).save(out, "PNG")
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 5000), self.assertRaises(images.InvalidImage):
            images.shrink(SimpleUploadedFile("a.png", out.getvalue()))


class PdfReadsOnlyItsPicturesTests(SimpleTestCase):
    def test_addresses(self):
        media = Path(settings.MEDIA_ROOT).resolve()
        self.assertTrue(pdf.allowed("data:image/png;base64,AAAA"))
        self.assertTrue(pdf.allowed((media / "thumbs" / "a b.jpg").as_uri()))
        for bad in ("http://127.0.0.1/", "https://example.com/a.png", (media / "exports" / "x.pdf").as_uri(),
                    (media / "thumbs" / ".." / "x").as_uri(), "file://server/share/x", "file:///etc/passwd"):
            self.assertFalse(pdf.allowed(bad), bad)

    def test_a_name_cannot_end_the_style(self):
        self.assertEqual(css_text("فرع المعادي 1"), "فرع المعادي 1")
        out = css_text('a"}</style>\\')
        self.assertFalse(set('"<>}') & set(out))


class ExportLimitTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="فرع")
        self.user = make_user("boss", "admin")
        self.client.force_login(self.user)

    def test_waiting_limit_from_settings(self):
        GeneralSettings.objects.update_or_create(pk=1, defaults={"export_waiting": 1})
        ReportExport.objects.create(user=self.user, source="list", fmt="xlsx", status="waiting", title="x")
        r = self.client.post(reverse("export_start"), {"source": "list", "fmt": "xlsx"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(ReportExport.objects.count(), 1)

    def test_too_many_reports_for_one_file(self):
        from ..views import export
        Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 1), created_by=self.user)
        with mock.patch.object(export, "general", lambda: GeneralSettings(export_reports=0)):
            r = self.client.get(reverse("report_xlsx"), {"from": "2026-12-01", "to": "2026-12-02"})
        self.assertRedirects(r, reverse("exports"))

    def test_a_file_is_closed_after_losing_a_branch(self):
        job = ReportExport(user=self.user, scope=runner._scope(self.user))
        self.assertTrue(runner.still_sees(job))
        job.scope["branches"].append(999999)
        self.assertFalse(runner.still_sees(job))

    def test_one_direct_file_at_a_time(self):
        request = self.client.get(reverse("exports")).wsgi_request
        request._messages = mock.Mock()
        with direct._one:
            self.assertEqual(direct.made_now(request, lambda: "file").url, reverse("exports"))
        self.assertEqual(direct.made_now(request, lambda: "file"), "file")
