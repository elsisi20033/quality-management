"""Excel export of the visit report (same data and filters as the PDF)."""
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BRAND = "0D7F63"
FILLS = {"good": "D9F2EA", "mid": "FFF2CC", "bad": "F9D9DF"}
RATING_FILL = {2: "good", 1: "mid", 0: "bad"}
THIN = Side(style="thin", color="E1E6EE")


def _grade(pct):
    from .general import grade
    return grade(pct)


def _cell(v):
    """A value Excel accepts: numbers as they are, text without the control characters that make the file fail."""
    if isinstance(v, str):
        return ILLEGAL_CHARACTERS_RE.sub("", v)
    return float(v) if isinstance(v, Decimal) else v


def add_row(ws, values):
    """Adds a row to the sheet and returns its cells. Text typed by users ("=HYPERLINK(...)") is shown, never run as
    a formula. Every Excel file of the app adds its rows here."""
    ws.append([_cell(v) for v in values])
    cells = ws[ws.max_row]
    for c in cells:
        if c.data_type == "f":
            c.data_type = "s"
    return cells


def _sheet(wb, title, headers, rows, widths, pct_cols=(), tone=None, first=False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=BRAND)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30
    for r in rows:
        cells = add_row(ws, r)
        row = ws.max_row
        for c in cells:
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = Border(bottom=THIN)
        for col in pct_cols:
            ws.cell(row, col).number_format = '0.0"%"'
        if tone:
            col, key = tone(r)
            if key:
                ws.cell(row, col).fill = PatternFill("solid", fgColor=FILLS[key])
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


def workbook(data, date_from, date_to, title="تقرير الزيارات"):
    wb = Workbook()
    reports = data["reports"]

    _sheet(wb, "ملخص الفروع",
           ["الفرع", "عدد الزيارات", "متوسط %", "أول زيارة %", "آخر زيارة %", "التغيير",
            "مشاكل متكررة", "مشاكل مفتوحة", "مشاكل اتحلّت"],
           [[r["branch"].name, r["s"]["visits"], r["s"]["avg"], r["s"]["first"], r["s"]["last"], r["s"]["delta"],
             len(r["s"]["recurring"]), len(r["s"]["open"]), len(r["s"]["improved"])] for r in reports],
           [18, 12, 11, 12, 12, 10, 13, 13, 13], pct_cols=(3, 4, 5), tone=lambda r: (3, _grade(r[2])), first=True)

    visits = [(r["branch"].name, v) for r in reports for v in r["visits"]]
    visits.sort(key=lambda x: (x[1]["date"], x[0]))
    _sheet(wb, "الزيارات",
           ["التاريخ", "الفرع", "الدرجة", "من", "النسبة %", "بنود فيها مشكلة", "بنود صفر", "أدخله", "زيارة ليلية"],
           [[v["date"], b, v["score"], v["max"], v["pct"], v["problems"], v["zeros"], v["by"],
             "ليلية" if v["e"].night else ""] for b, v in visits],
           [12, 18, 9, 9, 10, 14, 10, 18, 11], pct_cols=(5,), tone=lambda r: (5, _grade(r[4])))

    _sheet(wb, "المشاكل",
           ["الفرع", "القسم", "البند", "الحالة", "اتكررت كام مرة", "من كام زيارة", "آخر تقييم", "آخر ملاحظة",
            "البند بالكامل"],
           [[r["branch"].name, p["section"], p["label"], p["status_label"], p["times"], p["seen"], p["last"],
             p["last_note"], p["full"]] for r in reports for p in r["problems"]],
           [16, 18, 30, 11, 13, 12, 10, 40, 60],
           tone=lambda r: (4, {"متكررة": "bad", "مفتوحة": "mid", "اتحلّت": "good"}.get(r[3])))

    details = []
    for b, v in visits:
        for l in v["lines"]:
            details.append([v["date"], b, l.section, l.item_name, l.rating, l.score, l.max_score, l.note,
                            len(l.photos.all())])
    _sheet(wb, "تفاصيل البنود",
           ["التاريخ", "الفرع", "القسم", "البند", "التقييم (0/1/2)", "الدرجة", "من", "ملاحظة", "صور"],
           details, [12, 16, 18, 60, 12, 9, 9, 40, 7], tone=lambda r: (5, RATING_FILL.get(r[4])))

    for ws in wb.worksheets:
        for row in ws.iter_rows(min_row=2, max_col=1):
            for c in row:
                if hasattr(c.value, "year"):
                    c.number_format = "yyyy-mm-dd"
    info = wb.create_sheet("عن التقرير")
    info.sheet_view.rightToLeft = True
    for row in ([f"إدارة الجودة — {title}"], ["من", date_from], ["إلى", date_to],
                ["عدد الزيارات", data["total_visits"]], ["المتوسط العام %", data["avg"]],
                [], ["التقييم: 2 = مطابق (الدرجة كاملة)، 1 = جزئي (50%)، 0 = غير مطابق"],
                ["الحالة: متكررة = مشكلة في زيارتين أو أكتر ولسه موجودة، مفتوحة = أول مرة تظهر، اتحلّت = اتقيّمت 2 في آخر زيارة"]):
        info.append(row)
    info["A1"].font = Font(bold=True, size=14, color=BRAND)
    info["B2"].number_format = info["B3"].number_format = "yyyy-mm-dd"
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 14

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
