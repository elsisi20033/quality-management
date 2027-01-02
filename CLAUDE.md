# CLAUDE.md

Rules for working on this app («إدارة الجودة», Django). Follow them in every change.

## Keep it readable for a beginner

- Write code a beginner can follow: clear names, short functions, a docstring at the top of each file saying
  what it is for. Add a comment where the reason for something isn't obvious.
- Prefer plain, simple code over clever code.

## Each task in its related folder

- Put code in the folder of the part of the app it belongs to, next to the code it works with.
- Templates go in `quality/templates/quality/`, static files (CSS / JS) in `quality/static/quality/`,
  migrations in `quality/migrations/`, deployment files in `deploy/`, documentation in `docs/`.
- When a group of files grows around one task, give it its own folder (as `quality/templates/quality/suppliers/`)
  instead of piling more into a flat folder.

## One job per file

- Each file does one job, and its name says what that job is (e.g. `plans.py` = the visit plan,
  `digest.py` = the weekly report, `insights.py` = targets and company-wide analysis).
- Don't add unrelated code to a file because it is already open; put it in the file whose job it is, or a new one.

## No file over 500 lines

- A file must stay under 500 lines. If a change would push a file over, split it by job first
  (for example a package `quality/views/` with one file per page) and then make the change.
- Big parts of the app are packages (folders) with one file per job and an `__init__.py` that imports their names,
  so the rest of the app imports from the package (`from .models import Branch`, `from . import workflow`):
  `models/`, `views/`, `permissions/`, `accounts/`, `workflow/`, `approval/`, `api/`, `api_more/`, `monitor/`,
  `complaints/`, `stockouts/`, `stoppages/`, `bakery/`, `alerts/`, `deleted/`, `exports/`, `causes/`, `owned/`, `early/`, `claims/`, `errors/`, `previous/`,
  `absent/`, `spelling/`, `live/`, `passkeys/`, `maint/`, `legal/`, `guides/`, `hr/` and `hub/`.
  The `__init__.py` of each lists its files and what each one does: read it first.
  A new file in a package: add its names to the package's `__init__.py`.
- Tests are in `quality/tests/`, one `test_<part>.py` per part of the app (that `__init__.py` imports nothing).
- Inside a package, a file imports what it needs from the other files of the package. If two files need each
  other, the import goes at the bottom of the file, under the comment «imported last» (see `workflow/people.py`).
- A file that finds other files from its own place (`Path(__file__)`) must count the folders again if it moves.
- Templates and CSS follow the same rule where possible: split big templates into `_partial.html` includes.

## Every page fits a phone

- Most people use the app on a phone. No page may be wider than the screen: nothing cut off at the edge and no
  sideways scrolling, in light and dark mode, down to a 320 px wide phone.
- A grid column or flex child grows to fit its content (a date box, a long name, a row of buttons) unless it may
  shrink: use `minmax(0,1fr)` instead of `1fr`, and `min-width:0` on children (`base.css` already does this for
  `.grid`, `.field`, `.input` and `*filters` forms: reuse those classes).
- A row of buttons or chips gets `flex-wrap:wrap`. No fixed `width` / `min-width` wider than about 280 px outside
  a wide-screen `@media`. A wide table becomes `.table.stack` or sits in a box with `overflow-x:auto`.
- Every photo is shown the same way, in the whole app: put it in a `.thumbs` row with an `alt` that says what it is, and
  `photo-viewer.js` opens it large and moves between the page's photos. No other viewer and no photo opening in a new tab
  (`quality/tests/test_photo_viewer.py`).
- Don't hide the problem with `overflow-x:hidden` on the page: fix the element that is too wide.
- `quality/tests/test_mobile_layout.py` opens every page at phone width and fails when one is too wide
  (needs Playwright; CI installs it). Run it after any template or CSS change.

## Every feature is dynamic: editable from settings

- Nothing a manager might want to change is hard-coded: numbers (deadlines, limits, targets, days, times),
  lists (choices, reasons, jobs that get something), on/off switches, who is told and what text is shown.
  Each such value lives in the database and can be edited and changed from a settings page in the app.
- Keep a value's default in code only as the starting value of its settings field, never as the value used.
- Reuse what exists: a one-row settings model (as `DigestSettings`, `MonthlySettings`, `SecuritySettings`),
  its settings page, and a card on «الإعدادات» (a line in `quality/hub/groups.py`) shown only to people
  with its permission (`quality/permissions/`). A new setting goes in the existing settings of its part first;
  make a new settings model / page only when none fits.
- Every alert (notification) is listed in its part's alert list and sent with `alerts.text("part.code", …)`
  (`quality/alerts/`): it can then be switched off, its text changed and, when it goes to a group, its people
  changed, from its part's settings page (`{% part_alerts "part" %}`) and «الإعدادات › التنبيهات».
- A settings page shows the few settings people change often; the rest go under «اختيارات أكتر», and what a stopped
  switch doesn't need is hidden (`settings.css`: `set-row`, `set-more`, `set-step`; `SECTIONS` in `general_page.py`).
- A change in settings takes effect without a code change or a restart. Add a test that changing the setting
  changes the behaviour.

## Every new page shows on the users page

- The users page («المستخدمين») says what each person online is doing, by the page they have open.
  Every new page (a named URL in `quality/urls.py`) gets its text in `quality/presence_labels.py`, in the same change:
  in `PAGES` (Egyptian Arabic, as «بيتصفح الشكاوى»), or in `ACTIONS` when it is a button or a background call that
  sends the person back to a page (delete, save, a lookup the page fetches).
- `quality/tests/test_presence_labels.py` fails when a page is missing, so it can't fall back to «بيستخدم البرنامج».
- A page about one branch or record may name it (see `presence.describe`), but only for someone allowed to open it.

## Everything deleted shows in «المحذوفات»

- Whatever a person deletes (a complaint, a user, a branch, a supplier, a setting's list item …) must show in
  «المحذوفات» for the system admin, who can restore it or delete it for good. Reports have their own trash
  (`Evaluation.deleted_at`); everything else is kept by `quality/deleted/` (a copy taken just before the delete).
- Every model is listed in `quality/deleted/registry.py`: in `KEPT` (with its Arabic name), or in `NOT_KEPT` with
  the reason (logs, caches, one-row settings …). A new model goes in one of them in the same change;
  `quality/tests/test_deleted.py` fails when a model is in neither.
- Delete with the ordinary `.delete()` so the copy is taken: no raw SQL deletes and no `_raw_delete` for kept data.
- After a delete, tell the person with `undo.deleted(request, text)` (`quality/undo.py`) instead of `messages.success`:
  it adds «تراجع» for a few seconds. The question before deleting shows only when `general.easy_undo` is off.
- Use `with deleted.for_good():` only where nothing should be kept: deleting from the trash itself, or rows the app
  made by itself and nobody filled in (see `workflow/capa_items.sync_actions`).

## Before writing anything new, check if it already exists

- Search the code first (`grep`) for a function, template, CSS class, permission or setting that already does it,
  and reuse or extend it instead of writing a second one.
- Places to check first:
  - `quality/dashboard.py`: loading visits (`load_visits`), periods, grades, averages, the trend chart.
  - `quality/insights.py`: targets, company-wide problems, branches with few visits, plan compliance.
  - `quality/permissions/`: permissions (`can`, `require`, `perm_map`, the `AREAS` list), branch scope.
  - `quality/workflow/`: approval steps, who gets told (`resolve`, `notify`), corrective-action deadlines.
  - `quality/live/`: what changes while a page stays open (a list becomes live with `data-fresh` and one function), and
    the next page asked for before the tap (`data-ahead` on its link).
  - `quality/page_memo.py`: `once(key, read)`, reading a setting once per page instead of once per row;
    `quality/clock.py`: the work done every minute (a new timed job is called from `reminders.run_soon`).
  - `quality/models/`: the data; `quality/labels.py`, `quality/scales.py`: labels and rating scales.
  - Templates starting with `_` in `quality/templates/quality/`: shared pieces to include.
  - `quality/static/quality/base.css`, `pages.css`, `features.css` (loaded in this order): existing classes
    (`card`, `badge g-good/g-mid/g-bad`, `rank-row`, `bar` …).
  - `quality/tests/helpers.py`: what the tests share (`LoggedIn`, `make_item`, `ApprovalSetup` …);
    `quality/tests/browser.py`: `BrowserTests`, what every test in a real browser is made from.

## Working on this repo

- Tests: `DJANGO_DB_ENGINE=sqlite DJANGO_SECRET_KEY=x python manage.py test quality --parallel 4`
  (all must pass); lint: `ruff check --select F,E9 quality`; `python manage.py makemigrations --check --dry-run`.
- When a static file changes, bump its number in `ASSET_VERSIONS` in `quality/pwa.py` (a new CSS / JS file is
  added there too, so the phone keeps it for working offline).
- The «new report» page's script is in three files sharing `window.QAEntry`: `entry.js` (rating and checks),
  `entry-photos.js` (photos) and `entry-save.js` (drafts and saving).
- Arabic UI text is Egyptian Arabic. Wrap numbers and Latin words inside Arabic text in `<bdi>` (or LRI/PDI).
- Add a test for every new behaviour.
- No database query per row: `quality/tests/test_query_count.py` opens every page with little and with much data and
  fails when the number of queries grows. Use `select_related` / `prefetch_related`, or `page_memo.once`.
- Whoever changes a record that others change too locks it first (`select_for_update` inside `transaction.atomic`, as
  `complaints/common.locked`), and reads it again after the lock.
- The mobile layout test needs a browser: `pip install playwright && playwright install chromium`
  (or set `CHROMIUM_PATH` to a Chromium you already have); without one it is skipped.
