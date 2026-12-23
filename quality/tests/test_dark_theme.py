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
    texts = [p.read_text(encoding="utf-8") for p in STATIC.glob("*.css")]
    for p in TEMPLATES.rglob("*.html"):
        if "pdf" in p.name:
            continue
        texts += re.findall(r"<style>(.*?)</style>", p.read_text(encoding="utf-8"), re.S)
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
        page = (STATIC / "capa.css").read_text(encoding="utf-8")
        self.assertIn(".capa-disp.no{background:var(--bad-soft)}", page)
        self.assertIn(".capa-disp.ok{background:var(--good-soft)}", page)


class ContrastTests(SimpleTestCase):
    """The colours of texts can be read on their backgrounds, in both themes (WCAG AA: 4.5 or more)."""
    # (text, background): both are names of the colours at the top of base.css and in the dark theme of pages.css
    PAIRS = [("muted", "surface"), ("muted", "bg"), ("muted", "surface-2"), ("on-brand", "brand"),
             ("on-brand-2", "brand-2"), ("on-brand-2", "good"), ("brand", "surface"), ("bad-ink", "surface")]

    @staticmethod
    def light(hex_code):
        """How bright a colour is, from 0 (black) to 1 (white), as WCAG counts it."""
        parts = [int(hex_code[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        r, g, b = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def colours(self, name, start):
        """The «--name:#colour» lines of the block that opens with `start` in the file `name`."""
        css = (STATIC / name).read_text(encoding="utf-8")
        block = css.split(start, 1)[1].split("}", 1)[0]
        found = dict(re.findall(r"--([\w-]+):\s*#([0-9a-fA-F]{3,6})\b", block))
        return {k: v if len(v) == 6 else "".join(ch * 2 for ch in v) for k, v in found.items()}

    def test_text_colours_can_be_read(self):
        day = self.colours("base.css", ":root{")
        night = {**day, **self.colours("pages.css", 'html[data-theme="dark"]{')}
        for theme, colours in (("light", day), ("dark", night)):
            for text, back in self.PAIRS:
                a, b = sorted((self.light(colours[text]), self.light(colours[back])), reverse=True)
                with self.subTest(theme=theme, text=text, back=back):
                    self.assertGreaterEqual((a + 0.05) / (b + 0.05), 4.5)
