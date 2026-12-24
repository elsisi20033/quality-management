"""Bringing a deleted thing back from «المحذوفات», or deleting it for good."""
import json
import logging

from django.core import serializers
from django.core.files.storage import default_storage
from django.core.serializers.base import DeserializationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q

from .. import audit
from ..permissions import allowed_branches, can, role_of

log = logging.getLogger(__name__)

# what decides who may do what: only a system admin brings it back (its own page checks who may give what)
ADMIN_ONLY = {"auth.user", "quality.role", "quality.delegation", "quality.apitoken"}
NOT_YOURS = "ده بيرجّع صلاحيات أو حساب، فمدير النظام بس اللي يقدر يرجّعه."

CLASH = ("مينفعش يرجع: فيه حاجة اتغيرت من ساعة ما اتمسح. ممكن يكون فيه حاجة جديدة بنفس الاسم أو الكود، "
         "أو حاجة كان مربوط بيها اتمسحت هي كمان (رجّعها الأول).")


def visible(user):
    """The records this user may see: all of them for whoever sees every branch; otherwise those of their
    branches and those that belong to no branch (a user, a supplier, a setting …)."""
    from ..models import DeletedRecord
    rows = DeletedRecord.objects.all()
    if can(user, "view_all"):
        return rows
    return rows.filter(Q(branch_id__isnull=True) | Q(branch_id__in=allowed_branches(user).values("pk")))


def _save_rows(data):
    """Save the rows back with their old ids; a row whose id is taken meanwhile stops the restore."""
    links = []
    for obj in serializers.deserialize("json", json.dumps(data)):
        o = obj.object
        model = type(o)
        if model._meta.auto_created:   # a many-to-many link: saved last, unless it is already there
            links.append(o)
            continue
        if model._base_manager.filter(pk=o.pk).exists():
            raise IntegrityError(f"{model._meta.label} #{o.pk} exists")
        obj.save()
    for o in links:
        fields = {f.attname: getattr(o, f.attname) for f in o._meta.concrete_fields if f.is_relation}
        if not type(o)._base_manager.filter(**fields).exists():
            o.pk = None
            o.save()


def _relink(relinks):
    """Put back the links to it that the delete emptied (only where nobody changed them since)."""
    from django.apps import apps
    for r in relinks:
        model = apps.get_model(r["model"])
        for pk, old in r["rows"]:
            model._base_manager.filter(pk=pk, **{r["field"]: r["set_to"]}).update(**{r["field"]: old})


def _log(record, user, action, text):
    from ..models import AuditEntry
    AuditEntry.objects.create(user=user, user_label=audit.current_user()[1], action=action, area="trash",
                              model=record.model, object_label=record.object_label[:300],
                              changes=[{"field": "", "old": "", "new": text}])


def _drop_kept_files(record):
    for f in record.files:
        default_storage.delete(f["kept"])


def restore(record, user):
    """Save it back as it was. Returns "" when it came back, or why it couldn't."""
    from django.apps import apps
    if role_of(user) != "admin" and ADMIN_ONLY & {row["model"].lower() for row in record.objects_data}:
        return NOT_YOURS
    tables = sorted({apps.get_model(row["model"])._meta.db_table for row in record.objects_data})
    try:
        with transaction.atomic():
            _save_rows(record.objects_data)
            _relink(record.relinks)
            # links to rows that are gone are checked now, not when the request's transaction ends
            connection.check_constraints(table_names=tables)
            _log(record, user, "restore", "اترجّع من المحذوفات")
    except (IntegrityError, DeserializationError) as e:
        log.warning("restore of deleted record %s failed: %s", record.pk, e)
        return CLASH
    for f in record.files:   # the files go back where they were
        if not default_storage.exists(f["name"]) and default_storage.exists(f["kept"]):
            with default_storage.open(f["kept"]) as fh:
                default_storage.save(f["name"], fh)
    _drop_kept_files(record)
    from ..models import forget_report_types
    forget_report_types()   # a report type may be back
    record.delete()
    return ""


def purge(record, user):
    """Delete it for good: the copy and its files."""
    _log(record, user, "delete", "اتمسح نهائي من المحذوفات")
    _drop_kept_files(record)
    record.delete()
