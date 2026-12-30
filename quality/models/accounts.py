"""Jobs (roles), people's profiles, API keys and the Claude (OAuth) connection."""
from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .branches import Branch
from .departments import Department


class ApiToken(models.Model):
    """Read-only API key. Like a Claude (MCP) connection, it belongs to a user and sees only what that user sees
    in the app; it works while that user is active and may connect Claude. Only a SHA-256 hash of the key is
    stored."""

    name = models.CharField("الاسم", max_length=80)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="api_tokens", verbose_name="بيشوف بصلاحيات")
    prefix = models.CharField(max_length=12, editable=False)  # first chars, to recognise a key in the list
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    uses = models.PositiveIntegerField(default=0)
    # its requests in the current minute (api/limit.py)
    minute = models.DateTimeField(null=True, blank=True, editable=False)
    minute_uses = models.PositiveIntegerField(default=0, editable=False)
    active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "مفتاح API"
        verbose_name_plural = "مفاتيح API"
        ordering = ["-created_at"]

    @staticmethod
    def hash(key):
        import hashlib
        return hashlib.sha256(key.encode()).hexdigest()

    @classmethod
    def issue(cls, name, user, owner=None):
        """Create a token for `owner` (default: whoever makes it); returns (token, plain key). The plain key is
        never stored."""
        import secrets
        key = "qa_" + secrets.token_urlsafe(32)
        return cls.objects.create(name=name, prefix=key[:10], key_hash=cls.hash(key), created_by=user,
                                  user=owner or user), key


class Role(models.Model):
    """A job: its default permissions and its place in the organisation chart.
    The five built-in jobs can be renamed and moved but not deleted; «admin» always has every permission."""

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField("اسم الوظيفة", max_length=80, unique=True)
    help = models.CharField("وصف", max_length=200, blank=True)
    caps = models.JSONField("الصلاحيات", default=list)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children",
                               verbose_name="تتبع")
    order = models.PositiveIntegerField(default=0)
    builtin = models.BooleanField(default=False, editable=False)
    home = models.CharField("الصفحة الأساسية", max_length=20, blank=True)   # permissions.LANDINGS; blank = default
    # the department this job is in (الجودة، التشغيل...); empty = above the departments (مدير النظام)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="jobs", verbose_name="الإدارة")
    # the ids of other departments whose items («بنود الإدارات») this job answers too, in its people's own branches:
    # the head chef is in التشغيل and answers الإنتاج as well (causes/inbox_page.py, causes/reach.py)
    also_answers = models.JSONField("بيرد كمان على بنود", default=list, blank=True)

    class Meta:
        verbose_name = "وظيفة"
        verbose_name_plural = "الوظائف"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


@receiver(post_save, sender=Role)
@receiver(post_delete, sender=Role)
def _roles_changed(sender, **kwargs):
    from ..permissions import forget_roles
    forget_roles()


class Profile(models.Model):
    """Role + branch scope for a login."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField("الوظيفة", max_length=30, default="inspector")   # Role.code
    all_branches = models.BooleanField("كل الفروع", default=False)
    branches = models.ManyToManyField(Branch, blank=True, verbose_name="الفروع", related_name="profiles")
    phone = models.CharField("الموبايل", max_length=30, blank=True)
    # the person's number at the company; blank = has none. No two people share one (see Meta)
    employee_code = models.CharField("كود الموظف", max_length=30, blank=True)
    must_change_password = models.BooleanField("لازم يغيّر كلمة السر", default=False)
    # made without a password: waits for the person to open the invite link and pick one (accounts/invite.py)
    awaiting_signup = models.BooleanField("مستني يسجّل من لينك الدعوة", default=False)
    # None = the role's default capabilities; a list = capabilities ticked one by one for this user
    caps = models.JSONField("صلاحيات مخصصة", null=True, blank=True, default=None)
    home = models.CharField("الصفحة الأساسية", max_length=20, blank=True)   # blank = the job's
    # the kinds of notification this person turned off on the phone (push_kinds.KINDS); empty = all on
    push_off = models.JSONField("إشعارات مقفولة على الموبايل", default=list, blank=True)
    # this person's own order of the main menu (main_menu.py); empty = the company's order
    menu_order = models.JSONField("ترتيب القايمة بتاعته", default=list, blank=True)
    mcp_access = models.BooleanField(
        "يقدر يربط Claude (MCP)", default=False,
        help_text="يقدر يضيف لينك الـMCP في Claude ويدخل بحسابه؛ بيشوف نفس الفروع المسموحة له، وللقراية بس.")

    # presence: last request (or heartbeat from an open page) and what the user was doing
    last_seen = models.DateTimeField(null=True, blank=True)
    activity = models.CharField(max_length=150, blank=True)
    # the last time they opened any page; signing out doesn't clear it (`last_seen` is cleared): quality/absent/
    last_opened = models.DateTimeField(null=True, blank=True)
    # the one session allowed when «جهاز واحد لكل حساب» is on (quality/security.py)
    session_key = models.CharField(max_length=40, blank=True)
    # where this account may sign in from (quality/security.py): blank = the system's rule
    COUNTRY_RULES = [("", "زي إعدادات النظام"), ("any", "من أي دولة"), ("list", "دول محددة")]
    country_rule = models.CharField("الدخول من", max_length=10, blank=True, choices=COUNTRY_RULES)
    countries = models.CharField("الدول المسموحة له", max_length=200, blank=True)

    class Meta:
        verbose_name = "صلاحية مستخدم"
        verbose_name_plural = "صلاحيات المستخدمين"
        constraints = [
            # «a12» and «A12» are the same code; any number of people may have no code
            models.UniqueConstraint(Lower("employee_code"), condition=~models.Q(employee_code=""),
                                    name="employee_code_once"),
        ]

    def __str__(self):
        from ..permissions import role_name
        return f"{self.user} — {role_name(self.role)}"


class OAuthClient(models.Model):
    """An app that registered itself to connect over remote MCP (e.g. Claude), via OAuth dynamic registration."""

    client_id = models.CharField(max_length=500, unique=True)  # registered id, or a Claude metadata URL
    name = models.CharField(max_length=200, blank=True)
    redirect_uris = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name or self.client_id


class OAuthCode(models.Model):
    """One-time authorization code (10 minutes), bound to client, redirect URI and PKCE challenge."""

    code_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    redirect_uri = models.TextField()
    code_challenge = models.CharField(max_length=128)
    scope = models.CharField(max_length=200, blank=True)
    resource = models.TextField(blank=True)
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)


class OAuthToken(models.Model):
    """A Claude connection for one user: hashed access token (short) + refresh token (long, rotated)."""

    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="tokens")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mcp_tokens")
    access_hash = models.CharField(max_length=64, unique=True)
    refresh_hash = models.CharField(max_length=64, unique=True)
    scope = models.CharField(max_length=200, blank=True)
    resource = models.TextField(blank=True)
    access_expires_at = models.DateTimeField()
    refresh_expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
