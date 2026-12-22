"""The people list, adding / editing a person, switching them off and deleting them."""
import json

from axes.utils import reset as axes_reset
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..models import Branch, Department
from ..permissions import (
    DEPT_PREFIX,
    all_caps,
    can,
    can_mcp,
    cap_matrix,
    caps_of,
    department_jobs,
    require,
    role_caps,
    role_choices,
    role_of,
    roles,
)
from .delegation import _delegation_context
from .rules import _guard_admin, _outranks
from .user_form import UserForm, _initial, tidy_code


@require("users.view")
def user_list(request):
    from ..presence import is_online
    g = request.GET
    f = {k: g.get(k, "").strip() for k in ("q", "dept", "role", "branch", "status", "online")}
    users = User.objects.select_related("profile").prefetch_related("profile__branches").order_by("-is_active", "first_name")
    if f["q"]:
        users = users.filter(Q(username__icontains=f["q"]) | Q(first_name__icontains=f["q"])
                             | Q(profile__employee_code__icontains=tidy_code(f["q"])))
    if f["role"]:
        users = users.filter(profile__role=f["role"])
    if f["dept"].isdigit():   # the people of every job in that department
        users = users.filter(profile__role__in=department_jobs(f"{DEPT_PREFIX}{f['dept']}"))
    if f["status"] == "active":
        users = users.filter(is_active=True)
    elif f["status"] == "off":
        users = users.filter(is_active=False)
    if f["branch"].isdigit():
        # people who work in that branch: ticked on their page, or all branches
        users = [u for u in users if (can(u, "view_all") or getattr(getattr(u, "profile", None), "all_branches", False)
                                      or any(b.pk == int(f["branch"]) for b in u.profile.branches.all()))]
    now = timezone.now()
    jobs = roles()
    rows = [{"u": u, "role": role_of(u), "mcp": can_mcp(u),
             "dept": getattr(jobs.get(role_of(u)), "department", None),
             "all": can(u, "view_all") or bool(getattr(getattr(u, "profile", None), "all_branches", False)),
             "custom": getattr(getattr(u, "profile", None), "caps", None) is not None,
             "online": u.is_active and is_online(getattr(u, "profile", None), now)} for u in users]
    if f["online"] == "1":
        rows = [r for r in rows if r["online"]]
    rows.sort(key=lambda r: (not r["online"], not r["u"].is_active))
    everyone = list(User.objects.select_related("profile").filter(is_active=True))
    return render(request, "quality/users.html", {
        "rows": rows, "f": f, "filtered": any(f.values()),
        "roles": role_choices(), "branches": Branch.objects.all(), "departments": Department.in_order().filter(cost_only=False),
        "online_count": sum(1 for u in everyone if is_online(getattr(u, "profile", None), now)),
    })


@require("users.view")
def user_edit(request, pk=None):
    user = get_object_or_404(User, pk=pk) if pk else None
    _guard_admin(request.user, user)
    if request.method == "POST":
        if not can(request.user, "users.edit"):
            raise PermissionDenied
        form = UserForm(request.POST, instance=user, actor=request.user)
        if form.is_valid():
            if user == request.user and form.cleaned_data["role"] != "admin":
                form.add_error("role", "مينفعش تشيل صلاحية مدير النظام من حسابك انت.")
            else:
                saved = form.save(actor=request.user)
                messages.success(request, f"تم حفظ «{saved.first_name}».")
                if form.cleaned_data.get("invite"):
                    # the invite link is made on the share page, ready to send by WhatsApp
                    request.session["share_creds"] = {"uid": saved.pk, "invite": True}
                    return redirect("user_share", pk=saved.pk)
                if form.cleaned_data["password"] and saved != request.user:
                    # show the temporary password once, on the share page (kept in the session, never in a URL)
                    request.session["share_creds"] = {"uid": saved.pk, "pwd": form.cleaned_data["password"]}
                    return redirect("user_share", pk=saved.pk)
                return redirect("users")
    else:
        form = (UserForm(initial=_initial(user), actor=request.user) if user else
                UserForm(initial={"role": "inspector", "is_active": True,
                                  "caps": [c for c in all_caps() if c in role_caps("inspector")]}, actor=request.user))
    if form.is_bound:
        selected = {int(x) for x in form.data.getlist("branches") if x.isdigit()}
        ticked = set(form.data.getlist("caps"))
    else:
        selected = {b.pk for b in form.initial.get("branches", [])}
        ticked = set(form.initial.get("caps", []))
    mine = caps_of(request.user)
    return render(request, "quality/user_form.html", {
        "form": form, "obj": user, "role_help": {c: r.help for c, r in roles().items()}, "selected_branches": selected,
        "account_fields": [form[n] for n in ("full_name", "username", "employee_code", "phone", "password")],
        "awaiting_signup": bool(user and getattr(getattr(user, "profile", None), "awaiting_signup", False)),
        "delete_blockers": _delete_blockers(user, request.user) if user else [],
        "role_caps_json": json.dumps({r: [c for c in all_caps() if c in role_caps(r)] for r in roles()}),
        **cap_matrix(ticked, mine),
        "can_save": can(request.user, "users.edit"),
        "is_admin_actor": role_of(request.user) == "admin",
        **(_delegation_context(user) if user else {}),
    })


def _delete_blockers(target, actor):
    """Reasons a user can't be deleted (empty list = OK)."""
    from ..models import Evaluation

    reasons = []
    if target == actor:
        reasons.append("مينفعش تمسح حسابك انت.")
    if role_of(target) == "admin" and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
        reasons.append("ده آخر مدير نظام، لازم يفضل واحد على الأقل.")
    n = Evaluation.objects.filter(Q(created_by=target) | Q(updated_by=target)).distinct().count()
    if n:
        reasons.append(f"عليه {n} تقييم باسمه، ومسحه هيضيّع مين عمل الزيارات دي. استخدم «إيقاف الحساب» بدل المسح.")
    return reasons


@require("users.delete")
def user_delete(request, pk):
    target = get_object_or_404(User, pk=pk)
    _guard_admin(request.user, target)
    if _outranks(target, request.user):
        raise PermissionDenied
    if request.method != "POST":
        return redirect("user_edit", pk=pk)
    blockers = _delete_blockers(target, request.user)
    if blockers:
        for b in blockers:
            messages.error(request, b)
        return redirect("user_edit", pk=pk)
    name = target.first_name or target.username
    target.delete()
    messages.success(request, f"تم مسح «{name}».")
    return redirect("users")


@require("users.edit")
def user_toggle(request, pk):
    """Deactivate / reactivate a login with one button."""
    target = get_object_or_404(User, pk=pk)
    _guard_admin(request.user, target)
    if _outranks(target, request.user):
        raise PermissionDenied
    back = request.POST.get("next") or "users"
    if request.method != "POST":
        return redirect("user_edit", pk=pk)
    name = target.first_name or target.username
    if target.is_active:
        if target == request.user:
            messages.error(request, "مينفعش توقف حسابك انت.")
            return redirect(back) if back == "users" else redirect("user_edit", pk=pk)
        if role_of(target) == "admin" and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
            messages.error(request, "ده آخر مدير نظام نشط، لازم يفضل واحد على الأقل.")
            return redirect(back) if back == "users" else redirect("user_edit", pk=pk)
        target.is_active = False
        target.save(update_fields=["is_active"])
        # end any open sessions of that user right away
        from django.contrib.sessions.models import Session
        for s in Session.objects.all():
            if s.get_decoded().get("_auth_user_id") == str(target.pk):
                s.delete()
        messages.success(request, f"تم إيقاف «{name}». مش هيقدر يدخل، وتقييماته القديمة بتفضل باسمه.")
    else:
        target.is_active = True
        target.save(update_fields=["is_active"])
        # tries while it was stopped count as wrong passwords: without this it stays locked out after turning it on
        axes_reset(username=target.username)
        messages.success(request, f"تم تفعيل «{name}».")
    return redirect("users") if back == "users" else redirect("user_edit", pk=pk)
