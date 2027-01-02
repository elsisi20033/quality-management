"""On a phone no page may be wider than the screen (no sideways scrolling, nothing cut off at the edge).

Opens every page of the app in a phone-size browser (Playwright + Chromium), in light and dark mode, and checks
that the page is not wider than the screen. Skipped when Playwright is not installed
(`pip install playwright && playwright install chromium` to run it on your machine, or set CHROMIUM_PATH
to a Chromium you already have).
"""
import datetime
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client
from django.urls import NoReverseMatch, reverse

from ..models import BUILTIN_REPORTS, Branch, Evaluation, GeneralSettings, Item, ItemScope, ReportType, SecuritySettings
from ..presence_labels import PAGES
from .browser import BrowserTests
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # not installed (as on the CI server): the test is skipped
    sync_playwright = None

# Pages that are not an ordinary screen of the app (files, the login screen …)
NOT_SCREENS = {"login", "report_pdf", "report_xlsx", "builder_pdf", "maint_pdf", "bakery_pdf", "builder_xlsx"}

# Screens that show more with choices in the address: «صانع التقارير» with a report listed, then grouped
WITH_QUERY = [("builder", "?data=complaints&run=1&c=date&c=branch&c=type&c=details&fk=type&fo=eq&fv=x"),
              ("builder", "?data=evaluations&run=1&g1=branch&g2=date&p2=week&m=avg:pct&m=min:pct"),
              ("complaint_settings", "?tab=time"), ("complaints", "?verified=none"), ("settings", "?g=system"),
              ("general_settings", "?s=analysis,dashboard"), ("general_settings", "?s=menu"), ("approval_settings", "?report=maintenance"),
              ("dashboard", "?report=maintenance&p=year")]

# The narrowest phones in use are 320 px wide (iPhone SE); 393 px is a common Android phone.
PHONES = [{"width": 320, "height": 640}, {"width": 393, "height": 851}]

# Says which elements stick out of the screen, so a failure names what to fix.
FIND_WIDE = """() => {
  const w = document.documentElement.clientWidth, out = [];
  // the menu at the bottom is fixed: a link pushed off the screen doesn't make the page wider, so it is checked by itself
  document.querySelectorAll('.topbar .nav a').forEach(a => {
    const r = a.getBoundingClientRect();
    if (r.width && (r.left < -1 || r.right > w + 1)) out.push('menu link «' + a.textContent.trim() + '»');
  });
  if (out.length) return out;
  if (document.documentElement.scrollWidth <= w) return out;
  document.querySelectorAll('main *').forEach(e => {
    const r = e.getBoundingClientRect();
    if (r.width && (r.left < -1 || r.right > w + 1)) out.push(e.tagName + '.' + e.className);
  });
  return out.length ? out.slice(0, 5) : ['(the page is wider than the screen)'];
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class MobileLayoutTests(BrowserTests):
    maxDiff = None  # show every page that is too wide, not only the first

    def setUp(self):
        # Playwright runs its own event loop; Django's database calls are safe here (one thread per test)
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        # the database is emptied after each browser test, and with it the module's security settings: without this
        # row the browser can be signed out half way («جهاز واحد») and a test then looks at the login page
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        user = User.objects.create_superuser("phone", "", "x")
        branch = Branch.objects.create(name="فرع باسم طويل شوية علشان نجرب العرض")
        self.evaluation = Evaluation.objects.create(branch=branch, date=datetime.date.today(), created_by=user,
                                                   status="capa")
        self.followup_data(user, branch)
        # «اتعمل ولا لأ» on the dashboard, with a year of weeks (report_days.py)
        for key, spec in BUILTIN_REPORTS.items():   # the database may have been emptied by a browser test before
            ReportType.objects.update_or_create(key=key, defaults={**spec, "builtin": True, "follow": True})
        ItemScope.objects.create(item=Item.objects.create(name="التكييف", kind="maintenance"),
                                 location_type=branch.type, max_score=1)
        Evaluation.objects.create(branch=branch, date=datetime.date.today() - datetime.timedelta(days=300),
                                  kind="maintenance", created_by=user)
        client = Client()
        client.force_login(user)
        self.session = client.cookies["sessionid"].value

    def bread_orders(self, user, branch):
        """Every order with a fixed schedule, and the next open one changed by the branch."""
        from django.utils import timezone

        from ..bakery.closing import locked_batch, write_lines
        from ..bakery.sheet import sheet
        from ..bakery.slots import coming
        from ..models import BakeryRound, BreadGroup, BreadOrder, BreadStanding, BreadType
        # the starting rows of the migrations may be gone: the database is emptied after each browser test
        BreadType.objects.get_or_create(name="حبة كاملة بالسمسم وحبة البركة للسندوتشات الكبيرة", defaults={"unit": "طاولة كبيرة"})
        BakeryRound.objects.get_or_create(time=datetime.time(6), defaults={"deadline": datetime.time(1), "fixed": True})
        store = BakeryRound.objects.create(name="الفينيسيا والباجت الكبير", time=datetime.time(12), deadline=datetime.time(16), to_store=True,
                                           opens_hours=44, fixed=True)
        group = BreadGroup.objects.create(name="العيش الفرنساوي والفينيسيا والكايزر", order=1)
        store.groups.set([group])
        BreadType.objects.create(name="كايزر بالسمسم وحبة البركة", group=group)
        for bakery_round in BakeryRound.objects.filter(fixed=True):
            for bread in BreadType.objects.all():
                for day in range(7):
                    BreadStanding.objects.create(round=bakery_round, branch=branch, bread=bread, weekday=day, quantity=100000)
        now = timezone.now()
        slot = next((slot for slot in coming(now) if slot.fixed and slot.open(now)), None)
        if slot:
            slot.batch = locked_batch(slot)
            order = BreadOrder.objects.create(batch=slot.batch, branch=branch, saved_by=user, saved_at=now)
            cells = sheet([slot], [branch])[0]["rows"][0]["cells"]
            write_lines(order, [{**cell, "quantity": 99999} for cell in cells])

    def followup_data(self, user, branch):
        """A long item routed to a department («بنود الإدارات») and an earlier closed visit whose action is checked on
        the test report's page («اتنفذ فعلاً؟»), so those parts are on the screens too."""
        from django.utils import timezone

        from ..models import CauseType, CorrectiveAction, Department, EvaluationLine
        above = Department.objects.create(name="إدارة التشغيل والخدمات المساندة")
        dept = Department.objects.create(name="إدارة الصيانة والمعدات", parent=above)
        kind = CauseType.objects.create(name="عطل في المعدات أو الصيانة", department=dept)
        name = "نظافة الثلاجة الكبيرة من جوه ومن بره والرفوف والجوانات وتاريخ الصلاحية"
        older = Evaluation.objects.create(branch=branch, date=datetime.date.today() - datetime.timedelta(days=5),
                                          created_by=user, status="closed", approved_at=timezone.now(),
                                          capa_submitted_at=timezone.now())   # in «متابعة الإجراءات التصحيحية» too
        for e in (older, self.evaluation):
            line = EvaluationLine.objects.create(evaluation=e, item_name=name, max_score=2, rating=0, problem=True)
            CorrectiveAction.objects.create(
                evaluation=e, line=line, cause="الكمبروسر بيفصل", immediate="اتنقلت المنتجات",
                preventive="جدول صيانة شهري موقّع من الفني والمدير", cause_type=kind, dept=dept,
                dept_at=timezone.now(), updated_at=timezone.now(), review="accepted")
        # complaints at several hours: the tables of the complaints dashboard (complaints/by_time.py)
        from ..models import Complaint
        for hour in (1, 9, 14, 22):
            Complaint.objects.create(branch=branch, date=datetime.date.today(), order_time=datetime.time(hour),
                                     phone="01000000055", channel="Hotline", type="نقص عدد", cause="خطأ موظف فرع",
                                     responsible="الفرع", details=name, action="اعتذار", reply="تقبل")
        # one complaint's page with its «المتابعات» (complaints/updates.py), and an address with no spaces in it
        complaint = Complaint.objects.order_by("pk").first()
        complaint.dept_actions.create(department=dept, note=name, asked_by=user, cause=name, action=name * 2,
                                      written_by=user, written_at=timezone.now())
        complaint.dept_replies.create(side="care", text="https://example.com/" + "x" * 90, by=user)
        complaint.dept_replies.create(side="dept", department=dept, text=name * 2, by=user)
        complaint.dept_replies.create(side="care", call_result="تم حل الشكوى بشكل مرضي", text=name, by=user)
        # early warnings: the card on the dashboard and their page (quality/early/)
        from ..models import EarlyWarning
        EarlyWarning.objects.create(branch=branch, kind="score", report="quality", before=95.5, now=70.5, span=2)
        EarlyWarning.objects.create(branch=branch, kind="complaints", before=1.5, now=12, span=7)
        EarlyWarning.objects.create(branch=branch, kind="score", report="maintenance", before=90, now=75, span=2,
                                    ended_at=timezone.now())
        # someone who doesn't open the app, with work stopped at them: the list in «فريقي» (quality/absent/)
        from ..models import AbsentPerson, Profile
        away = User.objects.create_user("away", first_name=name[:60])
        Profile.objects.create(user=away, role="branch_manager")
        AbsentPerson.objects.create(user=away, reports=120, claims=85, items=40, late=99)
        # explainer videos (quality/guides/): the card, the button of a page, «مين اتفرج» with someone who didn't
        from ..guides.places import PLACES
        from ..models import GuideVideo
        for_all = {"file": "guides/x.mp4", "jobs": ["admin", "branch_manager"], "seconds": 100}
        GuideVideo.objects.create(title=name, for_job=True, **for_all)
        GuideVideo.objects.create(title=name, places=[key for key, _ in PLACES], **for_all)
        # claims (quality/claims/): waiting on maintenance and late, and waiting for the branch; one in the report
        from ..models import Claim, ClaimSettings
        ClaimSettings.objects.update_or_create(pk=ClaimSettings.get().pk, defaults={"department": dept})
        opened = timezone.now() - datetime.timedelta(days=4)
        claim = Claim.objects.create(pk=self.evaluation.pk, branch=branch, equipment=name, problem=name * 3, interim=name,
                                     urgency_name="عاجل", opened_by=user, opened_at=opened, deadline=opened)
        claim.events.create(user=user, text=name * 2)
        Claim.objects.create(branch=branch, equipment="فرن", problem=name, opened_by=user, state="fixed")
        EvaluationLine.objects.create(evaluation=self.evaluation, item_name=name, max_score=3, rating=0, problem=True,
                                      department=dept, claim=claim, claimed_at=opened)
        # the problems on maintenance (quality/maint/): one sorted, one not, and a type with a long name
        from ..models import MaintenanceType
        long_type = MaintenanceType.objects.create(name="تكييف وتبريد وثلاجات العرض والمخازن", order=9)
        Claim.objects.create(branch=branch, equipment=name, problem=name * 3, opened_by=user, maint_type=long_type)
        # a legal record with long names and every penalty, and a unit list on its form (quality/legal/)
        from ..models import LegalCase, LegalPenalty
        for n, (penalty, units) in enumerate((("النشر في جريدة رسمية واسعة الانتشار", "جنيه"), ("الغلق", "يوم، أسبوع، شهر"))):
            LegalPenalty.objects.update_or_create(name=penalty, defaults={"units": units, "may_be_open": n == 1})
        ruled = [{"name": p.name, "value": "150000", "unit": p.unit_list[0], "open": False} for p in LegalPenalty.objects.all()]
        LegalCase.objects.create(pk=self.evaluation.pk, branch=branch, made_on=opened.date(), kind=name, authority=name,
                                 partial_no="1204/2026" * 5, appeal_no="311/2026", hearing_on=opened.date(), first_text=name * 3,
                                 first_penalties=ruled, second_penalties=ruled, created_by=user)
        # an operations claim waiting for its manager (this admin): the form that sends it to a department
        self.ops_claim = Claim.objects.create(branch=branch, kind="operations", equipment=name, problem=name * 2,
                                              opened_by=user, state="approve", suggested=dept, deadline=opened)
        # claims sent together, one of them about staff, and the tabs of «الاعتماد» with them
        from ..models import ClaimBatch, Department as D
        ClaimSettings.objects.update(hr_department=D.objects.create(name="إدارة الموارد البشرية وشؤون العاملين"))
        batch = ClaimBatch.objects.create(pk=self.evaluation.pk, branch=branch, opened_by=user)
        for kind in ("operations", "staff", "maintenance"):
            Claim.objects.create(branch=branch, kind=kind, equipment=name, problem=name * 2, opened_by=user, batch=batch,
                                 state="approve", deadline=opened, staff_count=2 if kind == "staff" else None)
        self.claim_item = Item.objects.create(name=name, section="الصيانة", order=1)
        ItemScope.objects.create(item=self.claim_item, location_type=branch.type, max_score=3)
        # the employees' names inside an item, on the form and in the report (quality/hr/)
        from ..models import HealthCheck, HrBranch, HrEmployee, HrSettings
        HrSettings.objects.all().delete()
        HrSettings.objects.create(item=self.claim_item, address="https://hr.example.com", api_key="x", problem=name)
        place = HrBranch.objects.create(hr_id=1, name=name, branch=branch)
        line = EvaluationLine.objects.create(evaluation=self.evaluation, item_name=name, max_score=3, rating=0, problem=True)
        for n, state in enumerate(("works", "absent")):
            HrEmployee.objects.create(hr_id=n, name=name, title=name, code="E1050", hr_branch=place, state=state)
            HealthCheck.objects.create(line=line, hr_id=n, name=name, title=name, branch_name="x", there=bool(n))
        self.branch = branch
        # products that ran out (quality/stockouts/): the bar on top of every page, their page and settings
        from ..models import MenuProduct, ProductGroup, Stockout
        group = ProductGroup.objects.create(name=name[:60])
        for product_name in (name, "x" * 60, "كفتة"):
            product = MenuProduct.objects.create(name=product_name, group=group)
            Stockout.objects.create(branch=branch, product=product, product_name=product_name, started_at=opened,
                                    until=timezone.now() + timezone.timedelta(hours=2), reported_by=user)
        # stoppages (quality/stoppages/): of the branch (its number opens the edit page) and of the call centre
        from ..models import Stoppage, StoppageReason
        StoppageReason.objects.create(name=name[:100])
        Stoppage.objects.create(pk=self.evaluation.pk, branch=branch, reason_name="x" * 60, note=name * 2, started_at=opened,
                                created_by=user)
        Stoppage.objects.create(started_at=opened, ended_at=timezone.now(), created_by=user)
        # bread orders (quality/bakery/): a long name, big quantities, and one changed by the branch
        self.bread_orders(user, branch)
        # a long paragraph on «ملخص الشهر» (of the month that ended: the page opens on it)
        from .. import monthly_summary
        from ..models import MonthlySummary
        MonthlySummary.objects.create(branch=branch, month=monthly_summary.default_month(), text=name * 4)
        # a device that signs in with a finger (quality/passkeys/)
        from ..models import Passkey
        Passkey.objects.create(user=user, credential="x" * 43, public_key="x", device=name[:60], last_used_at=timezone.now())
        # an item the department answers for (quality/owned/): its level on the report, its form and its board
        from ..models import DeptAction
        line = EvaluationLine.objects.create(evaluation=self.evaluation, item_name=name, max_score=3, rating=1,
                                             problem=True, section="التغليف والتوصيل لطلبات العملاء", department=dept)
        DeptAction.objects.create(evaluation=self.evaluation, line=line, dept=dept, review_note="مش كفاية",
                                  state="returned")

    def page_urls(self):
        """Every screen of the app that can be opened: without arguments, or with the test report's number."""
        urls = []
        for name in sorted(PAGES):
            if name in NOT_SCREENS:
                continue
            for args in ([], [self.evaluation.pk]):
                try:
                    urls.append(reverse(name, args=args))
                    break
                except NoReverseMatch:
                    continue
        # a department under another one: its page and the bigger one's board
        from ..models import Department
        dept = Department.objects.get(parent__isnull=False)
        urls += [reverse("department_edit", args=[dept.pk]), reverse("department_board", args=[dept.parent_id])]
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)   # a new visit: nothing saved on it yet
        return (urls + [reverse(name) + query for name, query in WITH_QUERY]
                + [reverse("entry") + f"?branch={self.branch.pk}&date={tomorrow}",   # with the claims of the branch
                   reverse("claim_detail", args=[self.ops_claim.pk]), reverse("claims") + "?tab=approve", reverse("claims") + "?tab=charge",
                   reverse("claim_new") + f"?kind=operations&branch={self.branch.pk}",
                   reverse("claim_new") + f"?kind=staff&branch={self.branch.pk}",
                   *(reverse("claim_policy", args=[kind]) for kind in ("maintenance", "operations", "staff")),
                   *(reverse("approvals") + f"?show={tab}" for tab in ("r-quality", "maintenance", "operations", "staff")),
                   reverse("claim_new") + f"?branch={self.branch.pk}"])

    def test_no_page_is_wider_than_a_phone(self):
        wide = []
        with sync_playwright() as pw:
            # CHROMIUM_PATH: a Chromium already on the machine, when Playwright's own download is not there
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            for dark in (False, True):
                for phone in PHONES:
                    context = browser.new_context(viewport=phone, is_mobile=True, has_touch=True)
                    context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
                    if dark:  # the app keeps the dark mode choice in the phone's storage
                        context.add_init_script("localStorage.setItem('theme', 'dark')")
                    page = context.new_page()
                    for url in self.page_urls():
                        response = page.goto(self.live_server_url + url)
                        if not response or response.status != 200 or "html" not in response.headers.get(
                                "content-type", ""):
                            continue
                        found = page.evaluate(FIND_WIDE)
                        if found:
                            mode = "dark" if dark else "light"
                            wide.append(f"{url} ({phone['width']}px, {mode}): {', '.join(found)}")
                    context.close()
            browser.close()
        self.assertEqual(wide, [], "these pages scroll sideways on a phone")

    def test_a_menu_of_any_length_fits(self):
        """People see 2 to 7 links in the bottom menu, by their permissions: every length fits the narrowest phone.
        (With «كل الأيقونات» in the settings, so none of them is in «المزيد».)"""
        general = GeneralSettings.get()
        general.menu_phone = 0
        general.save()
        drop_first = "() => document.querySelector('.topbar .nav a').remove()"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport=PHONES[0], is_mobile=True, has_touch=True)
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            page.goto(self.live_server_url + reverse("settings"))
            links = page.locator(".topbar .nav a").count()
            self.assertGreaterEqual(links, 6)   # the system admin sees them all
            while links > 1:
                self.assertEqual(page.evaluate(FIND_WIDE), [], f"{links} links")
                page.evaluate(drop_first)
                links -= 1
            browser.close()

    def test_the_main_menu_with_every_link_fits_phones_and_tablets(self):
        """The admin's menu, the longest one: every link inside the menu with its icon showing, and the page no wider
        than the screen."""
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            page = browser.new_page()
            page.context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page.goto(self.live_server_url + reverse("help"))
            for width in (320, 393, 721, 768, 781, 801, 821, 901, 961, 1001, 1024, 1061, 1181, 1220, 1281, 1420):
                page.set_viewport_size({"width": width, "height": 700})
                page.wait_for_timeout(50)
                page.wait_for_function("() => !document.getAnimations().length")   # the links finished resizing
                out = page.evaluate("""() => [Math.max(document.documentElement.scrollWidth - innerWidth,
                        ...[...document.querySelectorAll('.topbar .in')].map(bar => bar.scrollWidth - bar.clientWidth)),
                    [...document.querySelectorAll('.topbar .nav a')].filter(a => a.scrollWidth > a.clientWidth + 1)
                        .map(a => a.textContent.trim())]""")
                self.assertEqual((out[0] <= 0, out[1]), (True, []), f"{width}: {out}")
                without_icon = page.evaluate("""() => [...document.querySelectorAll('.topbar .nav a')]
                    .filter(a => a.checkVisibility() && a.querySelector('svg').getBoundingClientRect().width < 14)
                    .map(a => a.textContent.trim())""")
                self.assertEqual(without_icon, [], f"{width}: links with no icon")
                outside = page.evaluate("""() => { const box = document.querySelector('.topbar .nav').getBoundingClientRect();
                    return [...document.querySelectorAll('.topbar .nav a')].filter(a => a.checkVisibility())
                        .filter(a => { const r = a.getBoundingClientRect(); return r.left < box.left || r.right > box.right; })
                        .map(a => a.textContent.trim()); }""")
                self.assertEqual(outside, [], f"{width}: links outside the menu's box")
            self.assertGreaterEqual(page.locator(".topbar .nav a").count(), 7)
            browser.close()

    def test_more_opens_and_the_order_page_changes_the_menu(self):
        """«المزيد» on the narrowest phone: its links are hidden, a tap shows them inside the screen, Escape closes
        it. On «ترتيب القايمة» moving a row moves the link in the menu at once (saving it: test_main_menu.py)."""
        inside = """() => [...document.querySelectorAll('#navRest a')].every(a => {
            const r = a.getBoundingClientRect();
            return r.width > 100 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; })"""
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport=PHONES[0], is_mobile=True, has_touch=True)
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            page.goto(self.live_server_url + reverse("menu_order"))
            self.assertEqual(page.evaluate(FIND_WIDE), [])
            self.assertFalse(page.locator("#navRest a").first.is_visible())
            page.tap("#navMore")
            self.assertTrue(page.evaluate(inside))
            page.keyboard.press("Escape")
            self.assertFalse(page.locator("#navRest a").first.is_visible())
            # the fifth row goes up: it takes the fourth's place in the menu, which goes to «المزيد»
            fifth = page.locator("[data-rt-order] input").nth(4).get_attribute("value")
            page.locator("[data-rt-up]").nth(4).tap()
            page.wait_for_function("k => document.querySelectorAll('.topbar .nav > a')[3].dataset.key === k", arg=fifth)
            self.assertEqual(page.locator(".rt-row.in-more").count(), 1)
            browser.close()

    def test_the_account_menu_fits_and_closes(self):
        """The menu under the name on the narrowest phone: no wider than the screen, «تسجيل خروج» can be reached, and
        it closes with a tap outside, the × and Escape."""
        is_open = "() => document.getElementById('accountMenu').open"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport=PHONES[0], is_mobile=True, has_touch=True)
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            page.goto(self.live_server_url + reverse("help"))
            name = page.locator("#accountMenu summary")
            closers = {"outside": lambda: page.touchscreen.tap(160, 30),
                       "x": lambda: page.locator("[data-menu-close]").click(),
                       "escape": lambda: page.keyboard.press("Escape")}
            for how, close in closers.items():
                name.click()
                self.assertTrue(page.evaluate(is_open), how)
                close()
                self.assertFalse(page.evaluate(is_open), how)
            name.click()
            page.wait_for_function("() => !document.querySelector('.me-menu').getAnimations().length")   # it finished rising
            wide = page.evaluate("""() => [...document.querySelectorAll('.me-menu, .me-menu *')].filter(e => {
                const r = e.getBoundingClientRect(); return r.width && (r.left < -1 || r.right > innerWidth + 1);
            }).map(e => e.className || e.tagName)""")
            self.assertEqual(wide, [])
            page.locator(".me-out").scroll_into_view_if_needed()
            self.assertTrue(page.evaluate("""() => { const r = document.querySelector('.me-out').getBoundingClientRect();
                return r.bottom <= innerHeight + 1 && r.top >= 0; }"""))
            browser.close()

    def test_the_parts_of_the_dashboard_hold_their_cards(self):
        """With items of two departments, «بنود الإدارات» has two cards: they stay inside their part, not over the
        buttons at the end of the page, and with no big empty space in them."""
        from ..models import Department, EvaluationLine
        delivery = Department.objects.create(name="إدارة توصيل الطلبات")
        EvaluationLine.objects.create(evaluation=self.evaluation, item_name="شنطة التوصيل", max_score=2, rating=1,
                                      problem=True, section="التوصيل", department=delivery)
        # cards that end below their part, or are much taller than what is written in them
        find_bad = """() => [...document.querySelectorAll('.dash-block > .card')].filter(card => {
            const box = card.getBoundingClientRect(), last = card.lastElementChild.getBoundingClientRect();
            const part = card.parentElement.getBoundingClientRect();
            return box.bottom > part.bottom + 1 || box.bottom - last.bottom > 60;
        }).map(card => card.parentElement.dataset.block)"""
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            for phone in PHONES:
                context = browser.new_context(viewport=phone, is_mobile=True, has_touch=True)
                context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
                page = context.new_page()
                page.goto(self.live_server_url + reverse("dashboard"))
                self.assertEqual(page.locator("[data-block=owned] > .card").count(), 2)
                self.assertEqual(page.evaluate(find_bad), [], phone)
                context.close()
            browser.close()

    def test_filters_start_folded_on_a_phone_and_open_on_a_wide_screen(self):
        is_open = "() => document.querySelector('details[data-phone-fold]').open"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport=PHONES[0], service_workers="block")
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            # no background calls: beside a page load they can lose the sign-in on the test server's in-memory database
            page.route("**/*", lambda route: route.abort() if route.request.resource_type in ("fetch", "xhr", "ping")
                       else route.continue_())
            for name in ("dashboard", "complaints", "users"):
                page.set_viewport_size(PHONES[0])
                page.goto(self.live_server_url + reverse(name))
                self.assertFalse(page.evaluate(is_open), name)
                page.click("details[data-phone-fold] > summary")
                self.assertTrue(page.evaluate(is_open), name)
                self.assertEqual(page.evaluate(FIND_WIDE), [], f"{name}, filter open")
                page.set_viewport_size({"width": 1200, "height": 800})
                page.goto(self.live_server_url + reverse(name))
                self.assertTrue(page.evaluate(is_open), name)
            browser.close()
