"""The front proxy's settings (deploy/nginx/default.conf): pages and styles leave compressed, live answers and the pages that
carry one-time codes don't. (That nginx accepts the file is checked by CI, in the docker job.)"""
import re

from django.conf import settings
from django.test import SimpleTestCase

COMMENT = re.compile(r"#[^\n]*")


class CompressionTests(SimpleTestCase):
    def setUp(self):
        self.text = COMMENT.sub("", (settings.BASE_DIR / "deploy" / "nginx" / "default.conf").read_text(encoding="utf-8"))

    def test_pages_styles_and_scripts_are_compressed(self):
        before_the_server = self.text.split("server {")[0]
        self.assertRegex(before_the_server, r"\n\s*gzip on;")
        self.assertRegex(before_the_server, r"\n\s*gzip_proxied any;")   # Tailscale stands in front of it
        kinds = re.search(r"gzip_types ([^;]+);", self.text).group(1).split()
        for kind in ("application/json", "application/javascript", "text/css"):
            self.assertIn(kind, kinds)

    def test_live_answers_and_ready_compressed_files_are_left_alone(self):
        kinds = re.search(r"gzip_types ([^;]+);", self.text).group(1).split()
        for kind in ("text/event-stream", "image/jpeg", "image/png", "application/pdf", "*"):
            self.assertNotIn(kind, kinds)

    def test_pages_with_a_one_time_code_are_not_compressed(self):
        block = re.search(r"location ~ \^/\(login\|invite\|oauth\)/ \{([^}]+)\}", self.text).group(1)
        self.assertIn("gzip off;", block)
