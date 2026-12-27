"""«الدخول بالبصمة أو الوش»: the devices each person signs in from with a finger or a face (quality/passkeys/)."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class Passkey(models.Model):
    """One device that signs a person in with no password. The device keeps a secret key, which it uses only after it has
    seen the finger or the face; here is the public key that matches it, which can check what the secret one signed and
    nothing else. The finger or the face itself never leaves the device."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="passkeys",
                             verbose_name="صاحب الحساب")
    # both are written as text (base64url), the way the browser gives them
    credential = models.CharField("رقم المفتاح", max_length=1400, unique=True)
    public_key = models.TextField("المفتاح العام")
    # how many times the device says it has signed (0 on phones that don't count): going back means a copied key
    sign_count = models.PositiveBigIntegerField(default=0)
    device = models.CharField("الجهاز", max_length=60)   # «Android · Chrome»
    created_at = models.DateTimeField("اتضاف", default=timezone.now)
    last_used_at = models.DateTimeField("آخر دخول", null=True, blank=True)

    class Meta:
        verbose_name = "جهاز بيدخل بالبصمة"
        verbose_name_plural = "الأجهزة اللي بتدخل بالبصمة"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} · {self.device}"
