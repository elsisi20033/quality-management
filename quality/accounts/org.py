"""Jobs and the organisation chart (add / edit / delete a job), and «فريقي»: the people under me and what they are
doing."""
from django import forms
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..permissions import (
    FREE_CAPS,
    LANDINGS,
    all_caps,
    can,
    cap_matrix,
    caps_of,
    caps_summary,
    descendants,
    report_choices,
    require,
    role_caps,
    role_of,
    roles,
)


def _job_tree(people=True, under=None):
    """The organisation chart as nested rows: [{"role", "depth", "people": [...]}], parents first
    (only the jobs below the job `under`, when given)."""
    from ..presence import is_online
    rs = list(roles().values())
    by_parent = {}
    for r in rs:
        by_parent.setdefault(r.parent_id if r.parent_id in {x.pk for x in rs} else None, []).append(r)
    members = {}
    if people:
        now = timezone.now()
        for u in User.objects.filter(is_active=True).select_related("profile").prefetch_related(
                "profile__branches").order_by("first_name"):
            p = getattr(u, "profile", None)
            if p:
                members.setdefault(p.role, []).append({"u": u, "p": p, "online": is_online(p, now),
                                                       "activity": p.activity})
    out = []

    def walk(parent, depth):
        for r in by_parent.get(parent, []):
            out.append({"role": r, "depth": depth, "people": members.get(r.code, []),
                        "caps": caps_summary(role_caps(r.code)), "home": r.home})
            walk(r.pk, depth + 1)
    top = roles().get(under) if under else None
    walk(top.pk if top else None, 0)
    return out


def has_team(user):
    """There are jobs under this person's in the chart."""
    from ..permissions import descendants
    mine = role_of(user)
    return bool(mine and descendants(mine))


def team_tree(user):
    """(the jobs under this person's with their people, the week's first and last day): online or not, what they're
    doing, their branches and what each one evaluated this week (also given by the API: api_more/team_data.py)."""
    from datetime import timedelta

    from ..models import Evaluation, report_types, week_start
    tree = _job_tree(under=role_of(user))
    for n in tree:
        n["people"] = sorted((m for m in n["people"] if m["u"].pk != user.pk), key=lambda m: not m["online"])
        for m in n["people"]:
            p = m["p"]
            m["all"] = can(m["u"], "view_all") or p.all_branches
            m["branches"] = [] if m["all"] else [b.name for b in p.branches.all()]
    people = [m for n in tree for m in n["people"]]
    # what each one evaluated this week (Saturday to Friday), per branch: quality visits and maintenance reports
    week = week_start(timezone.localdate())
    types = report_types()
    done = {}
    for uid, branch, kind in (Evaluation.objects
                              .filter(created_by__in=[m["u"] for m in people], date__range=(week, week + timedelta(days=6)))
                              .values_list("created_by", "branch__name", "kind")):
        row = done.setdefault(uid, {}).setdefault(branch, {"branch": branch, **{k: 0 for k in types}})
        row[kind] = row.get(kind, 0) + 1
    for m in people:
        rows = sorted(done.get(m["u"].pk, {}).values(), key=lambda r: r["branch"])
        for r in rows:   # per report type, in tab order: (icon, count)
            r["counts"] = [(t.icon, r[k]) for k, t in types.items() if r.get(k)]
        m["week"] = rows
        m["week_q"] = sum(r.get("quality", 0) for r in rows)
        m["week_m"] = sum(r.get("maintenance", 0) for r in rows)
        m["week_v"] = sum(r.get("visit", 0) for r in rows)
        # every type, also those added from the app: [(name, count)] for the ones done this week
        m["week_all"] = [(t.name, n) for k, t in types.items() if (n := sum(r.get(k, 0) for r in rows))]
        m["evaluates"] = bool(report_choices(m["u"]))
    return tree, week, week + timedelta(days=6)


def team(request):
    """A manager's team: everyone in the jobs under theirs in the chart, online or not, and what they're doing."""
    if not has_team(request.user) or not can(request.user, "team.view"):
        raise PermissionDenied
    tree, start, end = team_tree(request.user)
    people = [m for n in tree for m in n["people"]]
    from ..absent import visible
    return render(request, "quality/team.html", {
        "absent": visible(request.user),   # who doesn't open the app, and the work stopped at them
        "tree": tree, "total": len(people), "online": sum(1 for m in people if m["online"]),
        "week_from": start, "week_to": end,
    })


def _departments(tree):
    """The departments for the top of the chart: each with its jobs and how many people are in them."""
    from ..models import Department
    out = []
    for d in Department.in_order():
        nodes = [n for n in tree if n["role"].department_id == d.pk]
        codes = {n["role"].pk for n in nodes}
        # the department's head: its jobs whose own boss is outside it (they see everyone under them in the chart)
        heads = [n for n in nodes if n["role"].parent_id not in codes]
        out.append({"dept": d, "jobs": [n["role"] for n in nodes], "people": sum(len(n["people"]) for n in nodes),
                    "heads": [{"role": n["role"], "people": n["people"]} for n in heads]})
    return out


def _only_department(tree, dept_id):
    """The chart's rows of one department and the ones under it, moved left so its top job starts the page."""
    from ..permissions import DEPT_PREFIX, department_jobs
    codes = department_jobs(f"{DEPT_PREFIX}{dept_id}")
    rows = [dict(n) for n in tree if n["role"].code in codes]
    top = min((n["depth"] for n in rows), default=0)
    for n in rows:
        n["depth"] -= top
    return rows


@require("jobs.view")
def org_chart(request):
    from ..models import Department
    tree = _job_tree()
    departments = _departments(tree)
    dept = request.GET.get("dept", "")
    shown = Department.objects.filter(pk=dept).first() if dept.isdigit() else None
    return render(request, "quality/org.html", {
        "tree": _only_department(tree, shown.pk) if shown else tree, "departments": departments, "shown": shown})


class JobForm(forms.Form):
    name = forms.CharField(label="اسم الوظيفة", max_length=80)
    help = forms.CharField(label="وصف قصير", max_length=200, required=False)
    parent = forms.ChoiceField(label="تتبع مين في الهيكل", required=False)
    department = forms.ChoiceField(label="الإدارة", required=False)
    # other departments whose items («بنود الإدارات») this job answers besides its own
    also_answers = forms.TypedMultipleChoiceField(label="بيرد كمان على بنود", required=False, coerce=int)
    caps = forms.MultipleChoiceField(label="الصلاحيات", required=False, widget=forms.CheckboxSelectMultiple)
    home = forms.ChoiceField(label="الصفحة الأساسية", required=False, widget=forms.Select(attrs={"class": "input"}),
                             choices=[("", "لوحة التحكم"), *[x for x in LANDINGS if x[0] != "dashboard"]])

    def __init__(self, *args, instance=None, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance, self.actor = instance, actor
        from ..permissions import descendants
        blocked = {instance.code, *descendants(instance.code)} if instance else set()
        self.fields["caps"].choices = [(c, c) for c in all_caps()]
        self.fields["parent"].choices = [("", "أعلى الهيكل")] + [
            (str(r.pk), r.name) for code, r in roles().items() if code not in blocked]
        from ..models import Department
        # a switched-off department stays in the list for the job already in it
        current = instance.department_id if instance else None
        self.fields["department"].choices = [("", "من غير إدارة")] + [
            (str(d.pk), d.full_name) for d in Department.in_order()
            if (d.active and not d.cost_only) or d.pk == current]
        picked = instance.also_answers if instance else []
        self.fields["also_answers"].choices = [
            (d.pk, d.full_name) for d in Department.in_order() if (d.active and not d.cost_only) or d.pk in picked]

    def clean_name(self):
        from ..models import Role
        name = " ".join(self.cleaned_data["name"].split())
        qs = Role.objects.filter(name=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("فيه وظيفة بنفس الاسم.")
        return name

    def clean(self):
        data = super().clean()
        caps = set(data.get("caps") or [])
        if role_of(self.actor) != "admin":
            # permissions the actor doesn't have stay as they were on this job
            locked = set(all_caps()) - caps_of(self.actor) - FREE_CAPS
            current = set(self.instance.caps) if self.instance else set()
            caps = (caps - locked) | (current & locked)
            # moving a job in the chart changes whose people/branches a manager reaches: a non-admin may only
            # rearrange jobs already under theirs, and only to places still under theirs
            if self.instance is not None and (data.get("parent") or "") != str(self.instance.parent_id or ""):
                from ..models import Role
                own = role_of(self.actor)
                below = set(descendants(own))
                new = Role.objects.filter(pk=data["parent"]).values_list("code", flat=True).first() if data.get("parent") else None
                if self.instance.code not in below or new not in below | {own}:
                    self.add_error("parent", "تقدر تنقل بس الوظايف اللي تحتك، ولمكان لسه تحتك.")
            # the department decides whose claims and items a job sees: only for a job under theirs, and only a
            # department they already cover
            before = str(getattr(self.instance, "department_id", None) or "")
            if (data.get("department") or "") != before:
                self._check_department(data.get("department") or "")
        self._clean_also_answers(data)
        data["caps"] = [c for c in all_caps() if c in caps]
        return data

    def _clean_also_answers(self, data):
        """The other departments' items: never the job's own department (it answers those already)."""
        before = set(self.instance.also_answers if self.instance else [])
        if "also_sent" not in self.data:   # a page opened before this choice existed: keep what is saved
            data["also_answers"] = sorted(before)
            return
        picked = {pk for pk in data.get("also_answers") or [] if str(pk) != (data.get("department") or "")}
        if role_of(self.actor) != "admin":
            for pk in picked ^ before:
                self._check_department(str(pk), "also_answers")
        data["also_answers"] = sorted(picked)

    def _check_department(self, dept, field="department"):
        own = role_of(self.actor)
        below = set(descendants(own))
        covered = {str(r.department_id) for code, r in roles().items() if code in below | {own} and r.department_id}
        if (self.instance is not None and self.instance.code not in below) or (dept and dept not in covered):
            self.add_error(field, "تقدر تغيّر بس إدارة وظيفة تحتك، ولإدارة عندك.")


def _start_department(params):
    """The department a new job starts in: the one it was opened from, else the department of the job it goes under."""
    from ..models import Role
    dept = params.get("department", "")
    if not dept and params.get("parent", "").isdigit():
        dept = str(Role.objects.filter(pk=params["parent"]).values_list("department_id", flat=True).first() or "")
    return dept


def _department_caps(dept_id):
    """A new job opened from a department starts with that department's starting permissions."""
    from ..models import Department
    dept = Department.objects.filter(pk=dept_id).first() if dept_id.isdigit() else None
    return list(dept.caps) if dept else []


def _makes_circle(job, parent_pk):
    """Would the job end up under itself? Read from the database, not the short-lived copy in memory."""
    from ..models import Role
    parents = dict(Role.objects.values_list("pk", "parent_id"))
    up, seen = int(parent_pk) if job and parent_pk else None, set()
    while up and up not in seen:
        if up == job.pk:
            return True
        seen.add(up)
        up = parents.get(up)
    return False


@require("jobs.view")
def job_edit(request, pk=None):
    from ..models import Profile, Role
    job = get_object_or_404(Role, pk=pk) if pk else None
    if job and job.code == "admin":
        messages.info(request, "وظيفة «مدير النظام» ثابتة: ليها كل الصلاحيات وهي أعلى الهيكل.")
        return redirect("org")
    if request.method == "POST":
        if not can(request.user, "jobs.edit"):
            raise PermissionDenied
        form = JobForm(request.POST, instance=job, actor=request.user)
        if form.is_valid():
            d = form.cleaned_data
            with transaction.atomic():
                list(Role.objects.select_for_update())   # two moves at once can't put two jobs under each other
                if _makes_circle(job, d["parent"]):
                    messages.error(request, "الهيكل اتغيّر دلوقتي: المكان ده بقى تحت الوظيفة نفسها. جرّب تاني.")
                    return redirect("job_edit", pk=job.pk)
                if job is None:
                    import uuid
                    job = Role(code="job_" + uuid.uuid4().hex[:8], order=Role.objects.count())
                job.name, job.help, job.caps, job.home = d["name"], d["help"], d["caps"], d.get("home") or ""
                job.parent = Role.objects.filter(pk=d["parent"]).first() if d["parent"] else None
                job.department_id = int(d["department"]) if d.get("department") else None
                job.also_answers = d["also_answers"]
                job.save()
            messages.success(request, f"تم حفظ وظيفة «{job.name}».")
            return redirect("org")
    else:
        initial = {"name": job.name, "help": job.help, "caps": job.caps, "home": job.home,
                   "also_answers": job.also_answers, "parent": str(job.parent_id or ""),
                   "department": str(job.department_id or "")} if job else {
            "parent": request.GET.get("parent", ""), "department": _start_department(request.GET),
            "caps": _department_caps(_start_department(request.GET))}
        form = JobForm(initial=initial, instance=job, actor=request.user)
    ticked = set(form.data.getlist("caps")) if form.is_bound else set(form.initial.get("caps") or [])
    mine = caps_of(request.user)
    people = list(Profile.objects.filter(role=job.code).select_related("user")) if job else []
    return render(request, "quality/job_form.html", {
        "form": form, "obj": job, "people": people,
        **cap_matrix(ticked, mine),
        "also_picked": {str(pk) for pk in form["also_answers"].value() or []},
        "can_save": can(request.user, "jobs.edit"),
    })


@require("jobs.delete")
def job_delete(request, pk):
    from ..models import Profile, Role
    job = get_object_or_404(Role, pk=pk)
    if request.method != "POST":
        return redirect("job_edit", pk=pk)
    if job.builtin:
        messages.error(request, "دي وظيفة أساسية في البرنامج، مينفعش تتمسح (تقدر تغيّر اسمها ومكانها).")
    elif Profile.objects.filter(role=job.code).exists():
        messages.error(request, f"فيه مستخدمين على وظيفة «{job.name}». انقلهم لوظيفة تانية الأول.")
    else:
        Role.objects.filter(parent=job).update(parent=job.parent)   # the jobs under it move up one level
        job.delete()
        messages.success(request, f"اتمسحت وظيفة «{job.name}».")
        return redirect("org")
    return redirect("job_edit", pk=pk)
