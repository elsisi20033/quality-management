"""The server's resource samples, the system log and the protection settings (sign-ins, page hits, blocked
addresses)."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone


class ResourceSample(models.Model):
    """One reading of the server's resources, every few minutes (see quality/monitor/). Only a few days are kept."""
    at = models.DateTimeField(db_index=True)
    cpu = models.FloatField(null=True)            # % busy, average since the previous reading
    load1 = models.FloatField(null=True)          # load average over 1 minute
    mem = models.FloatField(null=True)            # % of RAM in use
    swap = models.FloatField(null=True)           # % of swap in use
    disk = models.FloatField(null=True)           # % used, fullest of the disks the app writes to
    temp = models.FloatField(null=True)           # hottest CPU sensor, °C
    db_bytes = models.BigIntegerField(null=True)
    media_bytes = models.BigIntegerField(null=True)
    backups_bytes = models.BigIntegerField(null=True)
    # the backups as this reading saw them (monitor/services.py): for the Claude link, which can't open their folder
    backups = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    cpu_busy = models.BigIntegerField(null=True)  # /proc/stat counters, to work out the next reading's cpu
    cpu_total = models.BigIntegerField(null=True)

    class Meta:
        ordering = ["at"]


class ClockBeat(models.Model):
    """When the service that does the timed work did its last round (quality/clock.py). One row."""
    at = models.DateTimeField()


class AuditEntry(models.Model):
    """«سجل النظام»: one change to the system's setup or people (not inside a report; that's EvaluationChange):
    who added / changed / deleted what, when, and what each field was before and after. Written by quality/audit.py."""

    ACTIONS = [("add", "أضاف"), ("edit", "عدّل"), ("delete", "مسح"), ("restore", "رجّع")]

    at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    user_label = models.CharField(max_length=150, blank=True)   # kept if the user is deleted; blank = from the server
    action = models.CharField(max_length=10, choices=ACTIONS)
    area = models.CharField(max_length=30, db_index=True)        # permissions.AREAS code (users, jobs, items ...)
    model = models.CharField(max_length=40)                      # e.g. «مستخدم», «بند»
    object_id = models.CharField(max_length=40, blank=True)
    object_label = models.CharField(max_length=300, blank=True)
    # [{"field", "old", "new"}] or, for permission lists, [{"field", "added": [...], "removed": [...]}]
    changes = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "حركة في سجل النظام"
        verbose_name_plural = "سجل النظام"
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["area", "-at"])]

    def __str__(self):
        return f"{self.user_label} {self.get_action_display()} {self.model} «{self.object_label}»"


def _num(label, default, low, high):
    return models.PositiveIntegerField(label, default=default,
                                       validators=[MinValueValidator(low), MaxValueValidator(high)])


class SecuritySettings(models.Model):
    """«الحماية من البرامج الآلية» (one row): see quality/security.py."""

    blocked_networks = models.TextField(
        "شبكات ممنوعة", blank=True,
        help_text="عنوان أو شبكة في كل سطر، زي 9.233.0.0/16. أي طلب منها بيترفض قبل صفحة الدخول.")
    forgiving_login = models.BooleanField(
        "اسم الدخول يقبل الحروف الكبيرة والمسافات", default=True,
        help_text="«Ahmed.Khaled» أو «ahmed. khaled» أو «Ahmed Khaled» تدخل على ahmed.khaled. كلمة السر لازم تبقى مظبوطة.")
    single_session = models.BooleanField(
        "جهاز واحد لكل حساب", default=True,
        help_text="لما حد يدخل من جهاز جديد، الجهاز القديم بيخرج. (مدير النظام مستثنى)")
    full_failed_name = models.BooleanField(
        "اسم الدخول الغلط يظهر كامل في السجل", default=True,
        help_text="لما حد يكتب اسم مش موجود، السجل بيحفظه زي ما اتكتب. لو اتقفل بيتحفظ أول حرفين وعدد الحروف بس، "
                  "لأن ساعات حد بيكتب الباسورد في خانة الاسم بالغلط.")
    alert_new_device = models.BooleanField(
        "تنبيه لما حساب يدخل من جهاز أو شبكة جديدة", default=True)
    # signing in with a finger or a face (quality/passkeys/)
    passkeys = models.BooleanField(
        "الدخول بالبصمة أو الوش", default=True,
        help_text="زرار في صفحة الدخول بيدخل ببصمة الموبايل أو وش صاحبه بدل كلمة السر. كل واحد بيضيف جهازه من «حسابي». "
                  "لو اتقفل، الكل يدخل بكلمة السر، والأجهزة المتضافة بترجع تشتغل لما يتفتح.")
    passkeys_max = _num("الدخول بالبصمة: أقصى عدد أجهزة للحساب الواحد", 5, 1, 20)
    passkey_fresh_min = _num("إضافة بصمة من غير كلمة السر تاني لحد (دقيقة) بعد الدخول، و0 = يكتبها كل مرة", 15, 0, 720)
    bot_guard = models.BooleanField(
        "الحماية من الفتح الآلي", default=True,
        help_text="فتح صفحات كتير في ثواني: صاحب الحساب بيستنى شوية ويكمّل لوحده. "
                  "الدخول كل فترة ثابتة بالظبط لساعات: الحساب بيتوقف. مدير النظام بيوصله تنبيه في الحالتين.")
    allowed_countries = models.CharField(
        "الدول المسموح الدخول منها", max_length=200, blank=True,
        help_text="كود الدولة بالإنجليزي، وبينهم فاصلة: EG = مصر، SA = السعودية، AE = الإمارات. فاضية = من أي دولة. "
                  "المستخدم اللي ليه استثناء في صفحته بيمشي على استثناؤه، ومدير النظام مستثنى دايماً.")
    # the limits of the checks above (auto_use.py, security.py)
    slow_wait_seconds = _num("فتح بسرعة: يستنى كام ثانية", 30, 5, 3600)
    burst_pages = _num("فتح بسرعة: عدد صفحات", 10, 2, 100)
    burst_seconds = _num("في عدد ثواني", 5, 1, 600)
    burst2_pages = _num("أو عدد صفحات", 30, 2, 200)
    burst2_seconds = _num("في عدد ثواني", 30, 1, 3600)
    same_page_count = _num("نفس الصفحة: عدد مرات", 15, 2, 100)
    same_page_seconds = _num("في عدد ثواني", 60, 1, 3600)
    idle_gap = _num("ثواني من غير صفحات تقفل «الزيارة»", 180, 30, 3600)
    periodic_visits = _num("زيارات ورا بعض بنفس الفترة بالظبط", 6, 3, 50)
    periodic_min = _num("الفترة بين الزيارات من (دقيقة)", 4, 1, 600)
    periodic_max = _num("لحد (دقيقة)", 130, 1, 1440)
    periodic_slack = _num("فرق مسموح بين الفترات (ثانية)", 90, 0, 3600)
    periodic_slack_pct = _num("أو (% من الفترة)", 10, 0, 100)
    scan_404_count = _num("سكانر: صفحات مش موجودة", 20, 3, 1000)
    scan_404_seconds = _num("في عدد ثواني", 60, 5, 3600)
    scan_block_hours = _num("يتمنع العنوان لمدة (ساعة)", 24, 1, 720)
    hidden_pages_min = _num("صفحات في الدقيقة يفتحها المتصفح من نفسه", 120, 30, 5000)
    # guessing passwords (login_limit.py)
    login_window_min = _num("باسورد غلط: بنعدّ المحاولات في آخر (دقيقة)", 15, 5, 1440)
    login_user_limit = _num("أقصى محاولات غلط على الحساب من شبكات مدخلش منها قبل كده", 30, 5, 1000)
    login_ip_limit = _num("أقصى محاولات غلط من نفس العنوان", 100, 10, 10000)
    keep_logins_days = _num("سجل الدخول يتشال بعد (يوم)", 365, 30, 3650)
    mcp_per_minute = _num("طلبات Claude لكل ربط في الدقيقة", 120, 10, 5000)
    api_per_minute = _num("طلبات كل مفتاح API في الدقيقة", 120, 10, 5000)
    push_devices = _num("أقصى عدد موبايلات عليها إشعارات للحساب الواحد", 10, 1, 50)
    keep_hits_days = _num("سجل الصفحات يتشال بعد (يوم)", 14, 1, 365)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "إعدادات الحماية"
        verbose_name_plural = "إعدادات الحماية"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class LoginEvent(models.Model):
    """A login (or a failed try, a block, an automatic stop) with where it came from."""

    KINDS = [("ok", "دخول"), ("failed", "باسورد غلط"), ("kicked", "خرج: دخل من جهاز تاني"),
             ("blocked", "اترفض: شبكة ممنوعة"), ("bot", "اتوقف: فتح آلي"),
             ("wait", "استنى: فتح بسرعة"), ("passkey", "بصمة اترفضت"),
             ("country", "اترفض: من بره الدول المسموحة")]

    at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="login_events")
    username = models.CharField(max_length=150, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="ok")
    ip = models.CharField(max_length=64, blank=True)
    agent = models.CharField(max_length=300, blank=True)
    new_device = models.BooleanField(default=False)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "دخول"
        verbose_name_plural = "سجل الدخول"
        ordering = ["-at", "-id"]


class PageHit(models.Model):
    """One page opened by a signed-in user (kept 14 days): what the automatic-use check looks at."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    at = models.DateTimeField(default=timezone.now)
    path = models.CharField(max_length=300)
    ip = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "-at"])]


class BlockedIP(models.Model):
    """An address blocked by itself for a while: it asked for many pages that don't exist (a scanner)."""

    ip = models.CharField(max_length=64, unique=True)
    until = models.DateTimeField(db_index=True)
    reason = models.CharField(max_length=200, blank=True)
    times = models.PositiveIntegerField(default=1)       # how many times it was blocked
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عنوان ممنوع تلقائي"
        verbose_name_plural = "عناوين ممنوعة تلقائي"
        ordering = ["-until"]
