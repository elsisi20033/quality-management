"""The form to add or edit a person: name, job, branches, permissions and password (or an invite link)."""
from axes.utils import reset as axes_reset
from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.db import transaction

from ..models import Branch, Profile
from ..permissions import (
    FREE_CAPS,
    LANDINGS,
    admin_caps,
    all_caps,
    allowed_branches,
    can_mcp,
    caps_of,
    role_caps,
    role_choices,
    role_of,
    roles,
)
from .invite import start_invite
from .rules import _outranks, _sees_all, job_too_strong

# a code typed on an Arabic keyboard («٤٥») is saved as «45», so searching finds it either way
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def tidy_code(typed):
    """An employee code as it is saved: no spaces at the ends, and Arabic digits as ordinary ones."""
    return (typed or "").strip().translate(_DIGITS)


def role_of_target(user):
    """The job an existing account has now (None for a new one)."""
    return role_of(user) if user is not None else None


class UserForm(forms.Form):
    full_name = forms.CharField(label="الاسم", max_length=150)
    username = forms.RegexField(
        label="اسم الدخول", max_length=150, regex=r"^[\w.@+-]+$",
        error_messages={"invalid": "حروف إنجليزي وأرقام و . _ - بس، من غير مسافات."},
    )
    employee_code = forms.CharField(label="كود الموظف (اختياري)", max_length=30, required=False)
    phone = forms.CharField(label="الموبايل", max_length=30, required=False)
    role = forms.ChoiceField(label="الوظيفة", choices=[])
    all_branches = forms.BooleanField(label="كل الفروع", required=False)
    branches = forms.ModelMultipleChoiceField(
        label="الفروع", queryset=Branch.objects.all(), required=False, widget=forms.CheckboxSelectMultiple)
    is_active = forms.BooleanField(label="الحساب مفعّل", required=False, initial=True)
    mcp_access = forms.BooleanField(label="يقدر يربط Claude (MCP)", required=False)
    country_rule = forms.ChoiceField(label="الدخول من", required=False, choices=Profile.COUNTRY_RULES)
    countries = forms.CharField(label="الدول المسموحة له", max_length=200, required=False)
    caps = forms.MultipleChoiceField(label="الصلاحيات", required=False, widget=forms.CheckboxSelectMultiple)
    home = forms.ChoiceField(label="الصفحة الأساسية", required=False, widget=forms.Select(attrs={"class": "input"}),
                             choices=[("", "زي الوظيفة"), *LANDINGS])
    password = forms.CharField(label="كلمة السر", required=False, widget=forms.PasswordInput(render_value=False),
                               strip=False)
    # new accounts only: no password; the person picks one from an invite link (accounts/invite.py)
    invite = forms.BooleanField(label="هو اللي يختار كلمة السر (لينك دعوة)", required=False)

    def __init__(self, *args, instance=None, actor=None, **kwargs):
        self.instance = instance
        self.actor = actor
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = role_choices()
        self.fields["caps"].choices = [(c, c) for c in all_caps()]
        if instance is not None:
            self.fields["password"].label = "كلمة سر جديدة (اختياري)"

    def clean_username(self):
        username = self.cleaned_data["username"].lower()
        qs = User.objects.filter(username__iexact=username)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("اسم الدخول ده مستخدم قبل كده.")
        return username

    def clean_employee_code(self):
        """Not everyone has a code, but no two people may have the same one."""
        code = tidy_code(self.cleaned_data["employee_code"])
        if not code:
            return ""
        same = Profile.objects.filter(employee_code__iexact=code).select_related("user")
        if self.instance:
            same = same.exclude(user=self.instance)
        other = same.first()
        if other:
            raise forms.ValidationError(f"الكود ده متسجل لـ«{other.user.first_name or other.user.username}».")
        return code

    def _keep_what_gives_power(self, data):
        """An account stronger than the person editing it keeps its sign-in name, job, branches and switches.
        Otherwise they could weaken it first, then set its password."""
        prof = self.instance.profile
        data.update(username=self.instance.username, role=prof.role, all_branches=prof.all_branches,
                    branches=list(prof.branches.all()), mcp_access=prof.mcp_access)

    def clean(self):
        data = super().clean()
        if self.actor is not None and _outranks(self.instance, self.actor):
            self._keep_what_gives_power(data)
        role = data.get("role")
        if "caps_sent" not in self.data and role in roles():
            # form without the permission boxes (older page / script): keep the job's defaults
            data["caps"] = [c for c in all_caps() if c in role_caps(role)]
        caps = self.effective_caps()
        if self.actor is not None and role_of(self.actor) != "admin":
            # someone who manages users but isn't a system admin can't hand out more than they have
            if role == "admin":
                self.add_error("role", "مدير النظام بس هو اللي يقدر يعمل مدير نظام.")
            elif role and role != role_of_target(self.instance) and job_too_strong(role, self.actor):
                self.add_error("role", "الوظيفة دي أعلى منك أو بتشوف فروع مش عندك، مدير النظام بس اللي يقدر يديها.")
            # permissions they don't have themselves stay exactly as they were on this user
            locked = set(all_caps()) - caps_of(self.actor) - FREE_CAPS
            current = caps_of(self.instance) if self.instance is not None else set()
            data["caps"] = [c for c in all_caps() if c in (caps - locked) | (current & locked)]
            caps = self.effective_caps()
            # branch reach and the MCP switch follow the same rule: only what the actor has themselves
            prof = getattr(self.instance, "profile", None) if self.instance is not None else None
            if data.get("all_branches") and not (prof and prof.all_branches) and not _sees_all(self.actor):
                data["all_branches"] = False
            mine = set(allowed_branches(self.actor).values_list("pk", flat=True))
            kept = set(prof.branches.values_list("pk", flat=True)) if prof else set()
            data["branches"] = [b for b in (data.get("branches") or []) if b.pk in mine or b.pk in kept]
            if data.get("mcp_access") and not (prof and prof.mcp_access) and not can_mcp(self.actor):
                data["mcp_access"] = False
        prof = getattr(self.instance, "profile", None) if self.instance is not None else None
        if self.actor is not None and role_of(self.actor) != "admin":
            # where an account may sign in from is a system admin's call (like the rest of «الحماية»)
            data["country_rule"] = prof.country_rule if prof else ""
            data["countries"] = prof.countries if prof else ""
        elif data.get("country_rule") == "list":
            from ..security import parse_countries
            try:
                data["countries"] = ", ".join(parse_countries(data.get("countries")))
            except ValueError as e:
                self.add_error("countries", str(e))
            else:
                if not data["countries"]:
                    self.add_error("countries", "اكتب دولة واحدة على الأقل (زي EG)، أو اختار «من أي دولة».")
        else:
            data["countries"] = ""
        if self.instance is not None and self.instance == self.actor and role != "admin" and "users.edit" not in caps:
            self.add_error("caps", "مينفعش تشيل صلاحية «المستخدمين: يعدّل» من حسابك انت.")
        scoped = role and "view_all" not in caps
        if scoped and not data.get("all_branches") and not data.get("branches"):
            self.add_error("branches", "الدور ده محتاج فرع واحد على الأقل (أو علّم «كل الفروع»).")
        if self.instance is not None:
            data["invite"] = False   # an existing account gets a new link from its own button (user_invite)
        if data.get("invite"):
            data["password"] = ""    # with an invite link the person picks the password, not the admin
        elif self.instance is None and not data.get("password"):
            self.add_error("password", "اكتب كلمة سر مؤقتة، أو علّم «هو اللي يختار كلمة السر (لينك دعوة)».")
        pwd = data.get("password")
        if pwd and self.actor is not None and _outranks(self.instance, self.actor):
            # a new password would hand the actor this stronger account
            self.add_error("password", "مينفعش تغيّر كلمة سر حساب عنده صلاحيات أو فروع أكتر منك.")
        elif pwd:
            probe = self.instance or User(username=data.get("username", ""), first_name=data.get("full_name", ""))
            try:
                password_validation.validate_password(pwd, probe)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return data

    def effective_caps(self):
        """What the ticked boxes give (system admin: everything)."""
        if self.cleaned_data.get("role") == "admin":
            return set(admin_caps())
        return set(self.cleaned_data.get("caps") or [])

    def save(self, actor=None):
        d = self.cleaned_data
        with transaction.atomic():
            user = self.instance or User(username=d["username"])
            user.username = d["username"]
            user.first_name = d["full_name"]
            if not self.instance:
                user.is_active = True  # existing users: activate/deactivate with the dedicated button
            # admins also get Django admin access; everyone else uses the app only
            user.is_staff = user.is_superuser = d["role"] == "admin"
            if d["password"]:
                user.set_password(d["password"])
            elif d.get("invite"):
                user.set_unusable_password()   # nobody can sign in with a password until the link is used
            user.save()
            if d["password"] and self.instance:
                axes_reset(username=user.username)   # a new password from an admin also lifts the wrong-password lock
            profile, _ = Profile.objects.get_or_create(user=user)
            before = (profile.role, profile.caps)
            profile.role = d["role"]
            profile.phone = d["phone"]
            profile.employee_code = d["employee_code"]
            profile.all_branches = d["all_branches"]
            profile.mcp_access = d["mcp_access"]
            if "country_rule" in d:
                profile.country_rule, profile.countries = d["country_rule"] or "", d.get("countries") or ""
            caps = self.effective_caps()
            # same as the role's defaults -> store nothing, so the user keeps following the role
            profile.caps = None if d["role"] == "admin" or caps == role_caps(d["role"]) else [
                c for c in all_caps() if c in caps]
            profile.home = d.get("home") or ""
            if d["password"] and user != actor:
                profile.must_change_password = True   # temporary password: change it on first login
            if d["password"]:
                profile.awaiting_signup = False       # a password from the admin replaces the invite link
            elif d.get("invite"):
                profile.awaiting_signup = True
            profile.save()
            if self.instance and profile.awaiting_signup and (profile.role, profile.caps) != before:
                start_invite(user)   # a different job: whoever has the old link must not get it
            profile.branches.set(d["branches"] if "view_all" not in caps else [])
        return user


def _initial(user):
    p = getattr(user, "profile", None)
    return {
        "full_name": user.first_name or user.username, "username": user.username,
        "employee_code": p.employee_code if p else "",
        "phone": p.phone if p else "", "role": role_of(user) or "inspector",
        "all_branches": p.all_branches if p else False,
        "branches": list(p.branches.all()) if p else [], "is_active": user.is_active,
        "mcp_access": p.mcp_access if p else False,
        "country_rule": p.country_rule if p else "", "countries": p.countries if p else "",
        "caps": [c for c in all_caps() if c in caps_of(user)],
        "home": p.home if p else "",
    }
