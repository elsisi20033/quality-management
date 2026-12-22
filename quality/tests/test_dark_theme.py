"""The dark theme: a box with a fixed light background must also get a dark-theme colour, or its text
(light in the dark theme) can't be read on it."""
import re
from pathlib import Path

from django.test import SimpleTestCase

APP = Path(__file__).resolve().parent.parent          # quality/
STATIC = APP / "static" / "quality"
TEMPLATES = APP / "templates" / "quality"

# white knobs and map pins: they hold no text, so they look the same in both themes
NO_TEXT = {".switch .sw::after", ".theme-tgl .sw::after", ".push-sw span", ".lm-branch span", ".lm-ev span",
           ".set-row input[type=checkbox]:not(.chip-chk input)::after"}
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
LIGHT_BG = re.compile(r"background(?:-color)?:\s*#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


def _is_light(hex_code):
    """True for a near-white colour (every channel 0xE0 or more)."""
    if len(hex_code) == 3:
        hex_code = "".join(ch * 2 for ch in hex_code)
    return all(int(hex_code[i:i + 2], 16) >= 0xE0 for i in (0, 2, 4))


def _css_texts():
    """All the CSS the app pages load: the static files and each template's own <style> block (not the PDFs)."""
    texts = [p.read_text() for p in STATIC.glob("*.css")]
    for p in TEMPLATES.rglob("*.html"):
        if "pdf" in p.name:
            continue
        texts += re.findall(r"<style>(.*?)</style>", p.read_text(), re.S)
    return [re.sub(r"/\*.*?\*/", "", t, flags=re.S) for t in texts]   # comments out


class DarkThemeTests(SimpleTestCase):
    def test_every_light_box_has_a_dark_colour(self):
        css = "\n".join(_css_texts())
        missing = []
        for selectors, body in RULE.findall(css):
            found = LIGHT_BG.search(body)
            if not found or not _is_light(found.group(1)):
                continue
            for sel in (s.strip() for s in selectors.split(",")):
                if sel.startswith("html[data-theme") or sel in NO_TEXT or sel.startswith("@"):
                    continue
                if f'html[data-theme="dark"] {sel}' not in css:
                    missing.append(sel)
        self.assertEqual(missing, [], "these have a fixed light background and no dark-theme colour")

    def test_capa_notes_use_theme_colours(self):
        """The «objection rejected» and «repeated» notes on the corrective-action page (unreadable in dark before)."""
        page = (STATIC / "capa.css").read_text()
        self.assertIn(".capa-disp.no{background:var(--bad-soft)}", page)
        self.assertIn(".capa-disp.ok{background:var(--good-soft)}", page)
