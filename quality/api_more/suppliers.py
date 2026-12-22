"""Supplier (receiving) reports, their photos and the lists in the settings."""
from ..api import ApiError, _as_int, _user
from ..permissions import can
from .common import _need, _page, _range

# ---------------------------------------------------------------- supplier (receiving) evaluations

def _supplier_reports(user):
    from ..models import SupplierReport
    _need(user, "supplier.view")
    return SupplierReport.objects.select_related("created_by", "updated_by").prefetch_related("photos")


def _supplier_json(r, photo_ref=None):
    out = {"id": r.pk, "date": r.date, "product": r.product_name, "product_id": r.product_id, "unit": r.unit,
           "supplier": r.supplier_name, "supplier_id": r.supplier_id, "total_qty": r.total_qty,
           "accepted_qty": r.accepted_qty, "rejected_qty": r.rejected_qty, "reject_percent": r.reject_percent,
           "rejected_safety": r.rejected_safety, "safety_percent": r.safety_percent,
           "rejected_quality": r.rejected_quality, "quality_percent": r.quality_percent,
           "safety_reasons": r.safety_reasons, "quality_reasons": r.quality_reasons, "other_reason": r.other_reason,
           "accept_checks": r.accept_checks, "acceptance_notes": r.acceptance_notes,
           "created_by": _user(r.created_by), "updated_by": _user(r.updated_by),
           "created_at": r.created_at, "updated_at": r.updated_at}
    if photo_ref:
        out["photos"] = [photo_ref(p) for p in r.photos.all()]
    else:
        out["photos"] = len(r.photos.all())
    return out


def data_supplier_reports(bqs, supplier=None, product=None, date_from=None, date_to=None, rejected_only=False,
                          limit=100, offset=0, user=None):
    """Receiving evaluations (newest first) and, for the same filter, a summary per supplier: deliveries,
    quantities, rejection % (food safety / quality) and the reasons given most."""
    from ..general import current
    from ..suppliers import _summary
    qs = _supplier_reports(user)
    if (s := _as_int(supplier, "supplier")) is not None:
        qs = qs.filter(supplier_id=s)
    if (p := _as_int(product, "product")) is not None:
        qs = qs.filter(product_id=p)
    d_from, d_to = _range(date_from, date_to)
    if d_from:
        qs = qs.filter(date__gte=d_from)
    if d_to:
        qs = qs.filter(date__lte=d_to)
    if rejected_only in (True, "1", "true"):
        qs = qs.filter(rejected_qty__gt=0)
    rows, groups = _summary(list(qs))
    limit, offset, page = _page(qs, limit, offset)
    return {
        "count": qs.count(), "limit": limit, "offset": offset,
        "results": [_supplier_json(r) for r in page],
        "by_supplier": [{"supplier": s["name"], "supplier_id": s["supplier_id"], "deliveries": s["count"],
                         "deliveries_with_rejects": s["rejected_count"], "total_qty": s["total"],
                         "rejected_qty": s["rejected"], "reject_percent": s["percent"],
                         "safety_percent": s["safety_pct"], "quality_percent": s["quality_pct"],
                         "top_reasons": [{"reason": n, "times": c} for n, c in s["top"]]} for s in rows],
        "reasons": [{"group": g["key"], "title": g["title"],
                     "items": [{"reason": i["name"], "times": i["count"]} for i in g["items"]]} for g in groups],
        "grade_meaning": (f"reject percent: up to {current().reject_good}% good, "
                          f"up to {current().reject_mid}% mid, more is bad"),
    }


def data_supplier_report(bqs, pk, photo_ref, user=None):
    r = _supplier_reports(user).filter(pk=pk).first()
    if not r:
        raise ApiError(404, f"supplier report {pk} not found")
    return _supplier_json(r, photo_ref)


def supplier_photo_for(bqs, pk, user=None):
    from ..models import SupplierPhoto
    _need(user, "supplier.view")
    p = SupplierPhoto.objects.filter(pk=pk).first()
    if not p or not p.image:
        raise ApiError(404, f"supplier photo {pk} not found")
    return p


def data_supplier_lists(bqs, user=None):
    """Products, suppliers (with their contacts) and the rejection reasons / acceptance notes kept in the settings."""
    from ..models import REASON_GROUPS, Product, RejectReason, Supplier
    _need(user, "supplier_data.view", "supplier.view")
    contacts = user is None or can(user, "supplier_data.view")
    return {
        "products": [{"id": p.pk, "name": p.name, "unit": p.unit, "active": p.active} for p in Product.objects.all()],
        "suppliers": [{"id": s.pk, "name": s.name, "active": s.active,
                       **({"phone": s.phone, "contact": s.contact, "notes": s.notes} if contacts else {})}
                      for s in Supplier.objects.all()],
        "reasons": [{"id": r.pk, "group": r.group, "group_label": dict(REASON_GROUPS).get(r.group, r.group),
                     "name": r.name, "active": r.active} for r in RejectReason.objects.all()],
    }
