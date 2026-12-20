"""«المحذوفات» for everything that isn't a report: one row per deletion, with a copy of what was deleted (and of
what went with it), so a system admin can see it and bring it back. Reports have their own trash
(Evaluation.deleted_at). Written by quality/deleted/."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class DeletedRecord(models.Model):
    """Something deleted from the app (a complaint, a user, a branch, a supplier …) and everything that went with
    it, kept until it is restored or deleted for good from «المحذوفات»."""

    at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    user_label = models.CharField(max_length=150, blank=True)   # kept if the user is deleted; blank = the server
    model = models.CharField(max_length=60)                      # what it was, e.g. «شكوى عميل»
    object_label = models.CharField(max_length=300, blank=True)
    # the branch it belongs to (not a link: the branch may be the thing deleted), to show it only to whoever sees it
    branch_id = models.BigIntegerField(null=True, blank=True)
    # the rows, as Django's serializer writes them (parents first), to save back on restore
    objects_data = models.JSONField(default=list)
    # links to it that were emptied (on_delete=SET_NULL): [{"model", "field", "rows": [[pk, old value], …]}]
    relinks = models.JSONField(default=list)
    # files kept aside before the rows' own delete removed them: [{"name": original, "kept": copy}]
    files = models.JSONField(default=list)
    # what went with it, to show: {"صورة": 3, …}
    parts = models.JSONField(default=dict)

    class Meta:
        verbose_name = "حاجة ممسوحة"
        verbose_name_plural = "المحذوفات (غير التقارير)"
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.model} «{self.object_label}»"
