"""«المحاضر»: the legal reports written against the branches, their hearings and rulings."""
from ..api import ApiError, _branch, _user
from .common import _need, _page


def _case(c):
    return {"id": c.pk, "made_on": c.made_on, "branch": _branch(c.branch), "kind": c.kind, "authority": c.authority,
            "partial_case_no": c.partial_no, "appeal_case_no": c.appeal_no, "hearing_on": c.hearing_on,
            "stage": c.stage, "stage_label": c.get_stage_display(),
            "rulings": [{k: r[k] for k in ("degree", "text", "ending", "penalties")} for r in c.rulings if r["given"]],
            "created_by": _user(c.created_by), "updated_by": _user(c.updated_by),
            "created_at": c.created_at, "updated_at": c.updated_at}


def _cases(bqs, user):
    """The records on the branches this key may see."""
    from ..models import LegalCase
    _need(user, "legal.view")
    return LegalCase.objects.filter(branch__in=bqs).select_related("branch", "created_by", "updated_by")


def data_legal_cases(bqs, branch=None, stage=None, q=None, limit=100, offset=0, user=None):
    """The records, newest first, and the penalties and endings a ruling may have."""
    from ..legal import filtered
    from ..models import LegalCase, LegalEnding, LegalPenalty
    if stage and stage not in dict(LegalCase.STAGES):
        raise ApiError(400, "'stage' must be " + " | ".join(dict(LegalCase.STAGES)))
    qs = filtered(_cases(bqs, user), str(branch or ""), stage or "", (q or "").strip())
    limit, offset, page = _page(qs, limit, offset)
    return {"count": qs.count(), "limit": limit, "offset": offset, "results": [_case(c) for c in page],
            "penalties": [{"name": p.name, "units": p.unit_list, "may_be_open": p.may_be_open, "active": p.active}
                          for p in LegalPenalty.objects.all()],
            "endings": list(LegalEnding.objects.values("name", "active"))}


def data_legal_case(bqs, pk, user=None):
    c = _cases(bqs, user).filter(pk=pk).first()
    if c is None:
        raise ApiError(404, f"legal case {pk} not found")
    return _case(c)
