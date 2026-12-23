"""The rules of DESIGN.md that a page can break without anyone noticing: the error pages, dashes, emoji in titles,
sizes outside the scale, and a page's title."""
import re
from pathlib import Path

from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings

from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

APP = Path(__file__).resolve().parent.parent          # quality/
COMMENTS = re.compile(r"\{#.*?#\}|\{% comment %\}.*?\{% endcomment %\}|<!--.*?-->|/\*.*?\*/", re.S)
SIZES = {"11", "12", "13", "14", "15", "16", "18", "20", "22", "24", "28", "40"}   # 40: the big number of a report
CORNERS = {"4", "8", "12", "18", "999", "0", "2"}
EMOJI = "(?![✓✗✎])[\U0001F000-\U0001FAFF☀-➿⬀-⯿⏩-⏺⌚⌛]"   # ✓ ✗ ✎ are plain signs


def templates():
    """(name, text without the comments) of every page, not the PDFs."""
    for path in (APP / "templates").rglob("*.html"):
        if "pdf" not in path.name:
            yield path.name, COMMENTS.sub("", path.read_text(encoding="utf-8"))


class DesignRuleTests(SimpleTestCase):
    def test_no_long_dash_in_the_pages(self):
        self.assertEqual([name for name, text in templates() if "—" in text], [])

    def test_no_emoji_at_the_start_of_titles_and_buttons(self):
        start = re.compile(r'<(?:h[123]|legend|(?:div|span|summary) class="card-title[^>]*|(?:a|button)[^<>]* '
                           r'class="btn[^<>]*)(?: [^<>]*)?>\s*' + EMOJI + r"\uFE0F?\s+[^<\s]")
        self.assertEqual([(name, m.group(0)[-30:]) for name, text in templates() for m in start.finditer(text)], [])

    def test_sizes_and_corners_come_from_the_scale(self):
        styles = [(p.name, COMMENTS.sub("", p.read_text(encoding="utf-8")))
                  for p in (APP / "static" / "quality").glob("*.css")]
        wrong = []
        for name, text in [*styles, *templates()]:
            wrong += [(name, "font", s) for s in re.findall(r"font-size:([\d.]+)px", text) if s not in SIZES]
            for value in re.findall(r"border-radius:([^;}\"]+)", text):
                wrong += [(name, "corner", s) for s in re.findall(r"([\d.]+)px", value) if s not in CORNERS]
        self.assertEqual(wrong, [])

    def test_the_server_error_page_stands_alone(self):
        page = render_to_string("500.html")   # no request, no context: as Django shows it
        self.assertIn("<h1>حصل عطل عندنا</h1>", page)
        self.assertNotIn("/static/", page)


class ErrorPageTests(LoggedIn):
    @override_settings(DEBUG=False)
    def test_a_missing_page_says_so_in_arabic(self):
        r = self.client.get("/no-such-page/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "<h1>الصفحة دي مش موجودة</h1>", status_code=404)

    def test_every_main_page_has_one_title(self):
        for url in ("/evaluations/", "/dashboard/", "/plan/", "/trash/", "/setup/", "/settings/security/"):
            page = self.client.get(url, follow=True).content.decode()
            levels = [int(n) for n in re.findall(r"<h([1-6])[ >]", page)]
            self.assertEqual(levels.count(1), 1, url)
            self.assertTrue(all(b - a <= 1 for a, b in zip(levels, levels[1:])), f"{url} skips a level: {levels}")
