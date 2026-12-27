"""Bring the complaints of the old Google Sheet («Complaints Tracking System») into the app.

Download the sheet as Excel (File › Download › Microsoft Excel) and run:

    python manage.py import_complaints complaints.xlsx --dry-run      # check first: nothing is saved
    python manage.py import_complaints complaints.xlsx

The columns are read by their header (التاريخ، الفرع، اسم العميل، رقم العميل، ...), from the sheet named «Sheet1»
(--sheet to change it). Fixed on the way in:
- dates: a year typed wrong (03/11/2025 among November 2026) or day and month swapped (11/07/2026 for 07/11/2026),
  worked out from the rows around it (the sheet is in date order);
- phone numbers that lost their leading 0, or start with +20;
- the same responsible written several ways («الفرع- تجهيز»، «الفرع التجيهز» → «الفرع - تجهيز»);
- a cause written another way («جوده»، «إرضاء عميل») gets the name it has in «إعدادات الشكاوى»;
- two costs in one cell (one per line) are added up;
- the follow-up call: its result gets the app's name, and whatever else was written goes to the feedback note;
- «الحالة النهائية»: «ارضاء» = customer satisfaction pays (not counted against the branch), «تنبيه» = a warning;
- branch names: Bahr / Shorouk / Nakheel / Bustan → the app's branches (--branch Bahr=البحر to say otherwise).
Imported complaints are marked «منقولة من الشيت», send no notifications and ask no corrective action. A row already
imported (same date, phone, branch and details) is skipped, so the command can be run again on a newer download;
so is one the call centre already recorded in the app itself.
An old complaint with no follow-up call would wait for one («مستنية الفيد باك»): --close-feedback-before 2026-12-01
closes those dated before that day.
"""
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

BRANCHES = {"bahr": "البحر", "shorouk": "الشروق", "nakheel": "النخيل", "bustan": "البستان"}
HEADERS = {
    "date": "التاريخ", "branch": "الفرع", "customer": "اسم العميل", "phone": "رقم العميل", "channel": "طريقة الطلب",
    "order_time": "وقت تنفيذ الطلب", "complaint_time": "وقت تلقي الشكوى", "type": "نوع المشكلة",
    "responsible": "المسؤول", "cause": "السبب الاولي", "details": "التفاصيل النصية للشكوى",
    "action": "الإجراء المتخذ", "reply": "الرد النهائي للعميل", "compensated": "هل تم تعويض العميل؟",
    "comp_type": "نوع التعويض", "comp_cost": "تكلفة التعويض", "documented": "شكوي موثقة",
    "notes": "ملاحظات إضافية", "final_status": "الحالة النهائية", "ops_rating": "تقييم التشغيل",
    "feedback": "فيد باك ومتابعه", "department": "الادارة المسئولة",
}
REQUIRED = ("date", "branch", "phone", "type", "details")
NO_ANSWER, SOLVED = "العميل مش بيرد", "تم حل الشكوى بشكل مرضي"   # names of «نتيجة الفيد باك» in the app
OTHER_FEEDBACK = "تم التواصل (شوف الملاحظة)"                    # anything else that was written: kept in the note
CLOSED_FEEDBACK = "اتقفلت من غير فيد باك (شكوى قديمة)"           # --close-feedback-before
# «تم حل المشكله بشكل مرضي» as it was typed in the sheet (also «بالشكل المرضي»، «االمشكله»، «الشكوى»)
SOLVED_RE = re.compile(r"^(تم عمل فيد ?باك مع العميل و ?)?تم حل ا+ل(مشكل[هة]|شكو[ىي]) (بشكل مرض[ىي]|بالشكل المرض[ىي])")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norm(text):
    """Header / name compare: no spaces, hamza and ya/alef maqsura alike, no tatweel."""
    t = str(text or "").strip().translate(str.maketrans("أإآىةـ", "ااايه "))
    return re.sub(r"\s+", "", t).lower()


def clean_text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"[ \t]+", " ", str(v)).strip()


def parse_date(v):
    """A date cell: a real date, or «dd/mm/yyyy» text. Returns (day, month, year) or None."""
    if isinstance(v, datetime.datetime):
        v = v.date()
    if isinstance(v, datetime.date):
        return v.day, v.month, v.year
    m = re.match(r"^\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", clean_text(v).translate(_DIGITS))
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    return d, mo, y + 2000 if y < 100 else y


def candidates(dmy):
    d, m, y = dmy
    out = []
    for dd, mm in ((d, m), (m, d)):
        for yy in (y, y + 1, y - 1):
            try:
                out.append(datetime.date(yy, mm, dd))
            except ValueError:
                pass
    return out


def fix_dates(raw, today):
    """The sheet is in date order: a date more than 20 days from the rows just before it (the rows after it, for
    the first rows) is read again with the day and month swapped and the year ±1, and the reading nearest them
    is kept. Returns ([date or None], [(row index, typed, used)])."""
    typed = [(candidates(r) or [None])[0] if r else None for r in raw]
    out, fixes = [], []
    for i, r in enumerate(raw):
        cands = [c for c in (candidates(r) if r else []) if c <= today]
        near = [x for x in out[-5:] if x] or [x for x in typed[i + 1:i + 6] if x and x <= today]
        if not cands or not near:
            out.append(cands[0] if cands else None)
            continue
        mid = sorted(near)[len(near) // 2]
        best = cands[0]
        if abs((best - mid).days) > 20:
            best = min(cands, key=lambda c: abs((c - mid).days))
        if best != typed[i]:
            fixes.append((i, "%02d/%02d/%d" % r, best))
        out.append(best)
    return out, fixes


def parse_time(v):
    if v is None or v == "":
        return None
    if isinstance(v, datetime.datetime):
        return v.time().replace(second=0, microsecond=0)
    if isinstance(v, datetime.time):
        return v.replace(second=0, microsecond=0)
    if isinstance(v, float) and 0 <= v < 1:   # an Excel time
        mins = round(v * 24 * 60)
        return datetime.time(mins // 60 % 24, mins % 60)
    t = clean_text(v).translate(_DIGITS).replace(" ", " ").lower()
    m = re.match(r"^(\d{1,2}):(\d{1,2})(?::\d{1,2})?\s*(am|pm|ص|م)?", t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if ap in ("pm", "م") and h < 12:
        h += 12
    if ap in ("am", "ص") and h == 12:
        h = 0
    return datetime.time(h, mi) if h < 24 and mi < 60 else None


def phone_of(v):
    from quality.complaints import clean_phone
    return clean_phone(clean_text(v))


def money(v):
    try:
        q = Decimal(clean_text(v).translate(_DIGITS).replace(",", "") or "0")
    except InvalidOperation:
        return Decimal("0")
    return q if q.is_finite() and q >= 0 else Decimal("0")


def cost(v):
    """The compensation's cost; two costs in one cell («78» and under it «33») are added up."""
    return sum((money(line) for line in clean_text(v).splitlines()), Decimal("0"))


def read_feedback(v):
    """What the follow-up cell says: (result, note). Dots only = nothing was written."""
    text = clean_text(v)
    if not text.strip(". \n"):
        return "", ""
    if text.lower() == "no answer":
        return NO_ANSWER, ""
    m = SOLVED_RE.match(text)
    if m:
        return SOLVED, text[m.end():].strip()
    return OTHER_FEEDBACK, text


def yes(v):
    return clean_text(v).upper() in ("TRUE", "نعم", "YES", "1", "اه", "أيوه")


class Command(BaseCommand):
    help = "استيراد شكاوى العملاء من شيت جوجل (منزّل Excel)"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--sheet", default="Sheet1")
        parser.add_argument("--branch", action="append", default=[], metavar="SHEET_NAME=APP_NAME",
                            help="اسم الفرع في الشيت = اسمه في السيستم (ممكن تتكرر)")
        parser.add_argument("--user", help="اسم دخول اللي هتتسجل باسمه الشكاوى (اختياري)")
        parser.add_argument("--close-feedback-before", type=datetime.date.fromisoformat, metavar="YYYY-MM-DD",
                            help="الشكاوى اللي قبل اليوم ده ومالهاش فيد باك متستناش فيد باك")
        parser.add_argument("--dry-run", action="store_true", help="يراجع بس من غير ما يحفظ")

    def handle(self, path, sheet, branch, user, dry_run, close_feedback_before=None, **opts):
        from openpyxl import load_workbook
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from quality.complaints import PHONE_RE
        from quality.models import Branch, Complaint, ComplaintCause, ComplaintResponsible, Department

        try:
            wb = load_workbook(path, read_only=True, data_only=True)
        except Exception as e:   # not an xlsx file, can't be read
            raise CommandError(f"مش قادر أفتح الملف: {e}") from e
        if sheet not in wb.sheetnames:
            raise CommandError(f"مفيش شيت اسمه «{sheet}». الموجود: {', '.join(wb.sheetnames)}")
        rows = list(wb[sheet].iter_rows(values_only=True))
        if not rows:
            raise CommandError("الشيت فاضي.")
        head = {norm(h): i for i, h in enumerate(rows[0]) if h}
        col = {k: head.get(norm(h)) for k, h in HEADERS.items()}
        missing = [HEADERS[k] for k in REQUIRED if col[k] is None]
        if missing:
            raise CommandError("أعمدة ناقصة: " + "، ".join(missing))
        cell = lambda r, k: r[col[k]] if col[k] is not None and col[k] < len(r) else None
        # (row number in the sheet, row) for the rows that hold a complaint
        data = [(n, r) for n, r in enumerate(rows[1:], start=2)
                if any(clean_text(cell(r, k)) for k in ("phone", "details", "type"))]

        app_branches = {norm(b.name): b for b in Branch.objects.all()}
        names = dict(BRANCHES)
        for pair in branch:
            if "=" not in pair:
                raise CommandError(f"--branch لازم تكون كده: Bahr=البحر (مش «{pair}»)")
            k, v = pair.split("=", 1)
            names[k.strip().lower()] = v.strip()
        resp_names = {norm(r.name): r.name for r in ComplaintResponsible.objects.all()}
        resp_names[norm("الفرع التجيهز")] = resp_names.get(norm("الفرع - تجهيز"), "الفرع - تجهيز")
        cause_names = {norm(c.name): c.name for c in ComplaintCause.objects.all()}
        resp_dept = {r.name: r.department for r in ComplaintResponsible.objects.select_related("department")}
        depts = {}
        for d in Department.objects.all():   # the sheet may say «إدارة التشغيل» for «التشغيل»
            depts[norm(d.name)] = depts[norm(f"إدارة {d.name}")] = d
        by = None
        if user:
            by = get_user_model().objects.filter(username=user).first()
            if by is None:
                raise CommandError(f"مفيش مستخدم اسمه «{user}».")

        dates, fixes = fix_dates([parse_date(cell(r, "date")) for _, r in data], timezone.localdate())
        # recorded in the app by the call centre, not imported: not brought a second time
        in_app = {(c.date, c.phone, c.branch_id, norm(c.details)): c.pk for c in Complaint.objects.filter(imported=False)}
        made, skipped, recorded, problems, unknown_branches = [], 0, [], [], {}
        for i, (line, r) in enumerate(data):
            sheet_branch = clean_text(cell(r, "branch"))
            b = app_branches.get(norm(names.get(sheet_branch.lower(), sheet_branch))) or app_branches.get(norm(sheet_branch))
            if b is None:
                unknown_branches[sheet_branch] = unknown_branches.get(sheet_branch, 0) + 1
                continue
            if dates[i] is None:
                problems.append(f"صف {line}: التاريخ «{clean_text(cell(r, 'date'))}» مش مفهوم، اتساب.")
                continue
            phone = phone_of(cell(r, "phone"))
            if not PHONE_RE.match(phone):
                problems.append(f"صف {line}: رقم العميل «{clean_text(cell(r, 'phone'))}» مش صح، اتسجل زي ما هو.")
                phone = phone or "—"
            details = clean_text(cell(r, "details")) or "—"
            if Complaint.objects.filter(imported=True, date=dates[i], phone=phone, branch=b,
                                        details=details).exists():
                skipped += 1
                continue
            same = in_app.get((dates[i], phone, b.pk, norm(details)))
            if same:
                recorded.append(f"صف {line} = شكوى {same}")
                continue
            resp = clean_text(cell(r, "responsible"))
            resp = resp_names.get(norm(resp), resp)
            cause = clean_text(cell(r, "cause"))
            cause = cause_names.get(norm(cause)) or resp_names.get(norm(cause), cause)
            dept = resp_dept.get(resp) or depts.get(norm(cell(r, "department")))
            comp_type = clean_text(cell(r, "comp_type"))
            compensated = yes(cell(r, "compensated"))
            fb, fb_note = read_feedback(cell(r, "feedback"))
            if not fb and close_feedback_before and dates[i] < close_feedback_before:
                fb = CLOSED_FEEDBACK
            final = clean_text(cell(r, "final_status"))
            care = norm(final) == norm("إرضاء")   # customer satisfaction pays = it couldn't be verified (followup.py)
            made.append(Complaint(
                date=dates[i], branch=b, phone=phone[:20], customer=clean_text(cell(r, "customer"))[:120],
                channel=clean_text(cell(r, "channel"))[:100], order_time=parse_time(cell(r, "order_time")),
                complaint_time=parse_time(cell(r, "complaint_time")), type=clean_text(cell(r, "type"))[:100],
                cause=cause[:100], responsible=resp[:100], department_ref=dept,
                department=(dept.name if dept else clean_text(cell(r, "department")))[:100],
                details=details, action=clean_text(cell(r, "action"))[:100],
                reply=clean_text(cell(r, "reply"))[:100], compensated=compensated,
                comp_type="" if comp_type == "لا يوجد" else comp_type[:100], comp_cost=cost(cell(r, "comp_cost")),
                documented=yes(cell(r, "documented")), notes=clean_text(cell(r, "notes")),
                charge_to="care" if care else "dept", verified="no" if care else "",
                warning=norm(final) == norm("تنبيه"), final_status=final[:100], ops_rating=clean_text(cell(r, "ops_rating"))[:100],
                feedback=fb[:100], feedback_note=fb_note, imported=True, created_by=by, updated_by=by))

        for c in made:
            c.settle_charge()   # «إرضاء العملاء» as the department = customer satisfaction pays

        out = self.stdout.write
        out(f"صفوف فيها بيانات: {len(data)}")
        out(f"هتتنقل: {len(made)} · اتسابت لأنها اتنقلت قبل كده: {skipped}")
        if recorded:
            out(f"اتسابت لأنها متسجلة في السيستم ({len(recorded)}): " + "، ".join(recorded))
        out(f"على إرضاء العملاء: {sum(c.charge_to == 'care' for c in made)} · تنبيه: {sum(c.warning for c in made)}"
            f" · مستنية الفيد باك: {sum(not c.feedback for c in made)}"
            f" · التعويضات: {sum((c.comp_cost for c in made), Decimal('0'))}")
        if fixes:
            out(f"تواريخ اتصلحت ({len(fixes)}):")
            for i, typed, used in fixes:
                out(f"  صف {data[i][0]}: {typed} ← {used:%d/%m/%Y}")
        for p in problems:
            out("  " + p)
        if unknown_branches:
            out(self.style.WARNING("فروع مش موجودة في السيستم (الصفوف دي اتسابت): " + "، ".join(
                f"{k or '(فاضي)'} ({n})" for k, n in unknown_branches.items())))
            out("  قول اسمها في السيستم كده: --branch Bahr=البحر")
        if dry_run:
            out(self.style.WARNING("مراجعة بس (--dry-run): متحفظش حاجة."))
            return
        with transaction.atomic():
            Complaint.objects.bulk_create(made, batch_size=200)
        out(self.style.SUCCESS(f"اتنقلت {len(made)} شكوى."))
