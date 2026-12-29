# DESIGN.md

How the app looks, and why. Read it before changing a template or a CSS file. The values themselves live in
`quality/static/quality/base.css` (light) and the dark block of `pages.css`; this file says which one to use.

Dial: ENERGY 1 / RHYTHM 1 / MOTION 2. It is a work tool, used on a phone, often one-handed in a kitchen or a shop:
calm, the same shape on every page, and nothing moves unless the person did something.

## Movement

- One place: `motion.css` and `motion.js`, on every page through `_motion.html`, while «حركة الواجهة» is on in
  «الإعدادات العامة». A new page gets it by using the existing classes (`btn`, `card`, `bar`, `ring`, `stat`, `q-row` …).
- Short (up to 0.3s for touch and pages, 0.8s for a chart filling up), only `transform`, `scale` and `opacity`, never in
  a loop except the ring in a button that is saving and the grey shapes (below). Nothing moves for a person who turned
  movement off on their device.
- A dialog that belongs to a page is a sheet on a phone: `class="dlg{% if general.sheets %} sheet{% endif %}"` (`sheet.css`,
  `sheet.js`). It rises from the bottom, is pulled down to close, stays above the keyboard and clear of the iPhone's line.
  It is the only thing that springs past its place (0.4s); don't add a spring to what people see all day.
- Grey shapes (`skeleton.js`) only where the page is there and a part of it is still coming: search results, photos.
- A change shows before the server's answer (`notifications.js`) only when it is small and can be put back. Never an
  approval, a refusal or a report: nobody may read «اتقبل» for something the server refused.
- `window.QAHaptic` (`haptics.js`, Android only) follows something the person did, never something that arrives.
- What comes by itself while a page is open (a new report to approve) never moves the page: it waits behind the button
  of `live.js`, «وصل 2 جداد، اعرضهم», and takes its place, marked «جديد», when the person presses it.
- One exception: the bars on top of the page (`stockouts.js`: the products that ran out, the places that stopped working)
  show and go by themselves, because the call centre must not sell what is finished or from a closed branch.
- A filter form (`method="get"`) gets `data-live`: the result changes without loading the page (`live-filter.js`).
  Only on a page whose scripts are inside its content or listen on `document`, because the content is replaced.

## Colours: each has one meaning

| Token | Meaning |
|---|---|
| `--brand` with `--on-brand` | the main action, the chosen tab, links |
| `--brand-2`, `--accent`, `--brand-red` | the logo's green, yellow and red: the line on top, bars |
| `--good`, `--mid`, `--bad` | the rating: good, partly, bad. Text uses the `-ink` one, a background the `-soft` one |
| `--mid-strong` | yellow that fills or borders something |
| `--info` | something to know, or waiting for someone |
| `--night` | the night visit, the system admin |
| `--maint` | the maintenance report and branch visits |

- No new colour in a rule: use a token, so light and dark both work. Text needs a contrast of 4.5:1
  (`quality/tests/test_dark_theme.py` checks the main pairs).
- Colour never says something alone: a word goes with it.

## Text

Cairo, because it reads well in Arabic at small sizes and has clear digits.
Sizes: 11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 28 px, and 40 for the one big number of a page. Nothing in between.
One `h1` per page, then `h2` for a card's title, then `h3`; no level is skipped.

## Corners, shadow, spacing

- Corners: 4 (the bars of a chart), 8 (small things), 12 (buttons, fields), 18 (cards), 999 (badges, chips), 50% (round).
- A shadow (`--shadow-lg`) only on what floats over the page: menus, dialogs, messages, the bars stuck to the bottom.
  Cards and buttons are flat, with a border.
- Spacing in steps of 2, mostly 8 / 10 / 14. In a template use the small classes of `util.css` (`mt-14`, `mb-8`, `m-0`,
  `fw-600` …) instead of `style="…"`; `style` stays for a value that comes from the data (`--w:40%`).

## Touch and keyboard

- On a touch screen a button is 44 px high at least. Everything works with the keyboard, and the focus shows.
- A long form keeps its save button in sight (`.form-actions`), and asks before losing changes (`data-warn-unsaved`).
- An error message stays until it is closed, and a form's error is written next to its field.

## Words and signs

- Egyptian Arabic, short. No long dash (—): use a comma, a colon or a full stop.
- No emoji in titles and buttons. An emoji stays only where it marks a state inside a list (⚠️ 📍 🌙), or where a
  manager chose it from settings.
