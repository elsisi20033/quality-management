"""Reading «المتابعات» of a complaint in one list, oldest first: what was asked of each department and the corrective
action it wrote (responsibility.py), the branch's corrective action, what the departments, the call centre and the branch
wrote to each other, and the calls to the customer (replies.py)."""


def _line(kind, side, author, by, at, text="", **more):
    return {"kind": kind, "side": side, "author": author, "by": by, "at": at, "text": text, **more}


def _department_lines(c):
    """For each department the complaint is put on: what it was asked, then what it wrote. When the complaint asks for
    no corrective action: only that it is responsible, with the note to it."""
    out, asks = [], c.dept_action_required
    for a in c.dept_actions.select_related("department", "asked_by", "written_by"):
        out.append(_line("طلب إجراء تصحيحي" if asks else "تحديد المسؤولية", "care", "الكول سنتر",
                         a.asked_by, a.asked_at, a.note, to=a.department.name, to_word="من" if asks else "على"))
        if asks and a.action:
            out.append(_line("إجراء تصحيحي", "dept", a.department.name, a.written_by, a.written_at, a.action,
                             cause=a.cause))
    return out


def timeline(c, sees_who):
    """The lines of the list. The names of the call centre's people only when `sees_who` («complaint_who.view»)."""
    out = _department_lines(c)
    if c.capa_action:
        out.append(_line("إجراء تصحيحي", "branch", f"فرع {c.branch}", c.capa_by, c.capa_at, c.capa_action,
                         cause=c.capa_cause))
    for r in c.dept_replies.select_related("department", "by"):
        author = f"فرع {c.branch}" if r.side == "branch" else r.author
        out.append(_line("مكالمة العميل" if r.call_result else "", r.side, author, r.by, r.at, r.text,
                         result=r.call_result))
    if c.feedback and not any(x.get("result") for x in out):   # a call from before the calls had their own lines
        out.append(_line("مكالمة العميل", "care", "الكول سنتر", c.feedback_by, c.feedback_at or c.created_at,
                         c.feedback_note, result=c.feedback))
    for line in out:
        if line["side"] == "care" and not sees_who:
            line["by"] = None
    # an action brought from an old record may have no time: it goes first
    return sorted(out, key=lambda x: (x["at"] is not None, x["at"] or 0))
