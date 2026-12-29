"""«فيديوهات الشرح»: the explainer videos, how far each person got in each one, and their settings (quality/guides/)."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .evaluations import erase_file
from .general import _num


class GuideSettings(models.Model):
    """Where the videos are shown, when one counts as watched, and the reminder (one row)."""

    home_card = models.BooleanField("كارت في أول صفحة بتفتح للموظف", default=True,
                                    help_text="يفكّره يتفرج على فيديو وظيفته، ويختفي لما يتفرج أو يقفله.")
    page_button = models.BooleanField("زرار «شرح الصفحة دي»", default=True,
                                      help_text="بيظهر في الصفحات اللي ليها فيديو.")
    done_percent = _num("يتحسب «اتفرج» بعد (%)", 90, 10, 100, "من طول الفيديو.")
    card_title = models.CharField("عنوان الكارت", max_length=60, default="اتفرج على شرح شغلك")
    remind_days = _num("التذكير ميتكررش لنفس الشخص قبل (يوم)", 1, 0, 60, "0 = مع كل دوسة على «ابعت تذكير».")
    max_mb = _num("أكبر حجم للفيديو (ميجا)", 60, 5, 250, "كل ما الفيديو يصغر يفتح أسرع ويوفر في باقة الموظف.")

    class Meta:
        verbose_name = "إعدادات فيديوهات الشرح"
        verbose_name_plural = "إعدادات فيديوهات الشرح"

    def __str__(self):
        return "فيديوهات الشرح"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


def guide_path(instance, filename):
    # our own name, never the uploaded one: a replaced video gets a new address, so no phone keeps showing the old one
    return f"guides/{uuid.uuid4().hex}.mp4"


class GuideVideo(models.Model):
    """One video and who it is for."""

    title = models.CharField("اسم الفيديو", max_length=100)
    for_job = models.BooleanField("فيديو وظيفة", default=False,
                                  help_text="بيشرح شغل الوظيفة كله: بيظهر في الكارت، وفوق في صفحة الفيديوهات.")
    file = models.FileField("ملف الفيديو", upload_to=guide_path)
    size_bytes = models.PositiveBigIntegerField(default=0, editable=False)
    seconds = models.PositiveIntegerField("الطول (ثانية)", default=0, editable=False)
    uploaded_at = models.DateTimeField("اترفع", default=timezone.now, editable=False)
    jobs = models.JSONField("الوظايف اللي تشوفه", default=list)          # job codes
    places = models.JSONField("زرار «شرح الصفحة دي» يظهر في", default=list, blank=True)   # keys of guides/places.py
    order = models.PositiveIntegerField("الترتيب", default=0)
    active = models.BooleanField("الفيديو شغال", default=True,
                                 help_text="لو وقفته يختفي من عند الناس، ويفضل محفوظ عندك.")

    class Meta:
        verbose_name = "فيديو شرح"
        verbose_name_plural = "فيديوهات الشرح"
        ordering = ["order", "id"]

    def __str__(self):
        return self.title

    @property
    def size_mb(self):
        return max(round(self.size_bytes / 1024 / 1024), 1)


@receiver(post_delete, sender=GuideVideo)
def _delete_guide_file(sender, instance, **kwargs):
    if instance.file:
        erase_file(instance.file)


class GuideView(models.Model):
    """One person and one video: where they stopped, when they finished it, and when they closed its card."""

    video = models.ForeignKey(GuideVideo, on_delete=models.CASCADE, related_name="views")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="guide_views")
    at = models.PositiveIntegerField("وقف عند (ثانية)", default=0)
    done_at = models.DateTimeField("اتفرج", null=True, blank=True)
    hidden_at = models.DateTimeField("قفل الكارت", null=True, blank=True)
    reminded_at = models.DateTimeField("آخر تذكير", null=True, blank=True)

    class Meta:
        verbose_name = "مشاهدة فيديو شرح"
        verbose_name_plural = "مشاهدات فيديوهات الشرح"
        constraints = [models.UniqueConstraint(fields=["video", "user"], name="one_guide_view_each")]

    def __str__(self):
        return f"{self.user}: {self.video}"
