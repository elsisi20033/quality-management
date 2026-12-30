"""«تصحيح الكتابة»: the settings of the AI spelling correction (quality/spelling/ does the work)."""
from django.db import models

from .general import _num


def _first_places():
    return ["quality_notes"]


class SpellingSettings(models.Model):
    """Which services correct what people type, where, and how long to wait for them (one row). With no key saved,
    nothing is corrected and the pages look as before."""

    GEMINI, GROQ = "gemini", "groq"
    SERVICES = [(GEMINI, "Gemini"), (GROQ, "Groq")]

    enabled = models.BooleanField("تصحيح الكتابة شغال", default=True)
    first = models.CharField("الخدمة اللي تشتغل الأول", max_length=10, choices=SERVICES, default=GEMINI,
                             help_text="لو اتأخرت أو حدها خلص، التانية بتكمل لوحدها.")
    places = models.JSONField("يشتغل فين", default=_first_places, blank=True)
    minor = models.BooleanField("صلّح الهمزات والتاء المربوطة كمان", default=True,
                                help_text="زي «افاد» و«العميله». لو مقفول، بيصلّح الحروف الناقصة والغلط بس.")
    keep_words = models.TextField("كلمات ما تتغيرش", blank=True,
                                  help_text="كل كلمة في سطر. أسماء الفروع ومنتجات المنيو محفوظة لوحدها.")
    # the keys are kept encrypted (spelling/secret.py) and never shown again
    gemini_key = models.TextField("مفتاح Gemini", blank=True)
    groq_key = models.TextField("مفتاح Groq", blank=True)
    gemini_model = models.CharField("موديل Gemini", max_length=80, default="gemini-3.8-flash")
    groq_model = models.CharField("موديل Groq", max_length=80, default="openai/gpt-oss-120b")
    wait_seconds = _num("نستنى رد كل خدمة كام ثانية", 12, 3, 30)
    save_wait = _num("بعد «حفظ» نستنى التصحيح كام ثانية", 8, 0, 60,
                     "لو ماوصلش، الكلام يتحفظ زي ما هو. 0 = الحفظ ما يستناش.")
    rest_minutes = _num("الخدمة اللي حدها خلص نسيبها كام دقيقة", 10, 1, 1440)

    class Meta:
        verbose_name = "إعدادات تصحيح الكتابة"
        verbose_name_plural = "إعدادات تصحيح الكتابة"

    def __str__(self):
        return "تصحيح الكتابة"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()
