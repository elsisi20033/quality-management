"""The WhatsApp message the call centre sends for a complaint."""
from decimal import Decimal

from django.db.models import Q

from ..models import Complaint
from .phone import HIDDEN

# ── the WhatsApp message ───────────────────────────────────────────────────────────────────────────────────────

LINE = "━━━━━━━━━━━━━━"


def _t12(t):
    if not t:
        return "—"
    return t.strftime("%I:%M %p")


def whatsapp(c, history=None, show_phone=True):
    """The message the call centre sends to the branch group, the same shape as the sheet's. `show_phone` False: the
    customer's number as stars (for whoever lacks «complaint_phone.view», complaints/phone.py)."""
    history = past_count(c) if history is None else history
    rows = [
        "*شكوى عميل*", LINE,
        f"*رقم الشكوى:* {c.pk}" if c.pk else None,
        f"*التاريخ:* {c.date:%d/%m/%Y}",
        f"*الفرع:* {c.branch}",
        f"*اسم العميل:* {c.customer or '—'}",
        f"*رقم العميل:* {c.phone if show_phone else HIDDEN}",
        f"*شكاوى سابقة:* {history}" if history else None,
        f"*طريقة الطلب:* {c.channel}",
        f"*رقم الأوردر:* {c.order_no}" if c.order_no else None,
        f"*تنفيذ الطلب:* {_t12(c.order_time)} | *تلقي الشكوى:* {_t12(c.complaint_time)}", LINE,
        f"*نوع المشكلة:* {c.type} | *المسؤول:* {c.responsibles_text} | *السبب الأولي:* {c.causes_text}",
        f"*المندوب:* {c.driver}" if c.driver else None,
        f"*تفاصيل الشكوى:* {c.details}", LINE,
        f"*الإجراء المتخذ:* {c.action}",
        f"*رد العميل:* {c.reply}",
        f"*نوع التعويض:* {c.comp_type if c.compensated else 'لا يوجد'}",
        f"*تكلفة التعويض:* {_plain(c.comp_cost) if c.compensated else 0}",
        f"*شكوى موثقة:* {'نعم' if c.documented else 'لا'}",
        f"*التحميل:* {c.charge_label}",
        "*الشكوى تنبيه* ⚠️" if c.warning else None,
        f"*ملاحظات إضافية:* {c.notes}" if c.notes else None, LINE,
        f"*الإدارة المسؤولة:* {c.department}" if c.department else None,
    ]
    return "\n".join(r for r in rows if r is not None)


def _plain(q):
    return format(Decimal(q).normalize(), "f") if q else "0"


def past_count(c):
    """How many complaints this customer made before this one."""
    qs = Complaint.objects.filter(phone=c.phone)
    if c.pk:
        qs = qs.filter(Q(date__lt=c.date) | Q(date=c.date, pk__lt=c.pk))
    return qs.count()
