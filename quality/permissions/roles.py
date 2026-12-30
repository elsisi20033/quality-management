"""Jobs in the organisation chart (above / below), and the permissions a person ends up with (`can`)."""
import time

from .caps import AREAS, ROLES, _defaults, admin_caps, all_caps


def role_of(user):
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return "admin"
    profile = getattr(user, "profile", None)
    return profile.role if profile else None


_roles = {"at": 0.0, "rows": None}


def forget_roles():
    _roles["rows"] = None


def roles():
    """Live jobs as {code: Role}, in chart order. Cached for a few seconds per process
    (and dropped at once in the process that changes a job)."""
    if _roles["rows"] is None or time.monotonic() - _roles["at"] > 5:
        from ..models import Role
        _roles["rows"] = {r.code: r for r in Role.objects.select_related("department")}
        _roles["at"] = time.monotonic()
    return _roles["rows"]


def role_name(code):
    r = roles().get(code)
    return r.name if r else dict(ROLES).get(code, "")


def role_caps(code):
    if code == "admin":
        return set(admin_caps())
    r = roles().get(code)
    return with_view(set(r.caps) & set(all_caps()) if r else set(_defaults().get(code, set())))


def role_choices():
    return [(code, r.name) for code, r in roles().items()]


# a whole department in a list of jobs (who gets an alert, who a complaint goes to): «dept:<id>»
DEPT_PREFIX = "dept:"


def department_choices():
    """Every working department as («dept:<id>», «كل إدارة …»), to choose next to the jobs."""
    from ..models import Department
    return [(f"{DEPT_PREFIX}{d.pk}", f"كل إدارة {d.name}") for d in Department.working()]


def department_jobs(token):
    """The job codes in the department named by «dept:<id>» and in the ones under it (read live, so a job moved to
    it counts at once)."""
    pk = token[len(DEPT_PREFIX):]
    if not pk.isdigit():
        return []
    return [code for code, r in roles().items()
            if r.department and int(pk) in (r.department_id, r.department.parent_id)]


def own_jobs(dept_id):
    """The job codes in this department itself, without the departments under it."""
    return [code for code, r in roles().items() if r.department_id == dept_id]


def also_answers(code):
    """The ids of the other departments whose items the job `code` answers too (chosen on the job's page)."""
    r = roles().get(code)
    return set(r.also_answers or ()) if r else set()


def jobs_also_answering(dept_id):
    """The job codes of other departments that answer this department's items too."""
    return [code for code, r in roles().items() if dept_id in (r.also_answers or ()) and r.department_id != dept_id]


def department_family(job):
    """The id of the biggest department `job` (a Role) is in: التشغيل for a job in الصيانة under it. None when it has
    no department."""
    return (job.department.parent_id or job.department_id) if job.department else None


def expand_jobs(codes):
    """`codes` with every «dept:<id>» replaced by the jobs in that department (other codes kept as they are)."""
    out = []
    for c in codes or ():
        for code in (department_jobs(c) if c.startswith(DEPT_PREFIX) else [c]):
            if code not in out:
                out.append(code)
    return out


def descendants(code):
    """Codes of the jobs under `code` in the chart (not including it)."""
    rs = roles()
    by_parent = {}
    for r in rs.values():
        if r.parent_id:
            by_parent.setdefault(r.parent_id, []).append(r)
    out, todo = [], list(by_parent.get(rs[code].pk, [])) if code in rs else []
    while todo:
        r = todo.pop()
        if r.code == code or r.code in out:
            continue   # two jobs saved at the same moment, each under the other
        out.append(r.code)
        todo += by_parent.get(r.pk, [])
    return out


def ancestors(code):
    """Codes above `code`, nearest first."""
    rs = roles()
    by_pk = {r.pk: r for r in rs.values()}
    out, r = [], rs.get(code)
    while r is not None and r.parent_id and r.parent_id in by_pk and len(out) < 50:
        r = by_pk[r.parent_id]
        out.append(r.code)
    return out


def managers_of(user):
    """Active people in the nearest job above this user's job that has anyone in it."""
    from django.contrib.auth import get_user_model
    for code in ancestors(role_of(user)):
        people = list(get_user_model().objects.filter(is_active=True, profile__role=code).exclude(pk=user.pk))
        if people:
            return people
    return []


def caps_of(user):
    """Effective capabilities: system admins have all; others their own ticked list, or their role's defaults."""
    role = role_of(user)
    if role is None:
        return set()
    if role == "admin":
        return set(admin_caps())
    custom = getattr(getattr(user, "profile", None), "caps", None)
    return with_view(set(custom) & set(all_caps()) if custom is not None else role_caps(role))


# parts of the system (not report rows) where «يعدّل» / «يمسح» need «يشوف»: the page itself is behind «يشوف»
_VIEW_AREAS = {code for code, _, _, acts in AREAS if "view" in acts}


def with_view(caps):
    """«يعدّل» or «يمسح» of a part of the system also gives its «يشوف» (as the permission table ticks it), so
    a box ticked without «يشوف» (old data, or an editor who couldn't tick it) still shows the page. Report rows
    are left as they are: «يعدّل» there means filling in, which doesn't mean seeing everyone's reports."""
    out = set(caps)
    for c in caps:
        area, _, action = c.rpartition(".")
        if action in ("edit", "delete") and area in _VIEW_AREAS:
            out.add(f"{area}.view")
    return out


def can(user, cap):
    return cap in caps_of(user)


def can_mcp(user):
    """Remote MCP (Claude connector): system admins always; others when ticked on their user page."""
    if not user or not user.is_active or role_of(user) is None:
        return False
    return role_of(user) == "admin" or bool(getattr(getattr(user, "profile", None), "mcp_access", False))
