"""Keeping a copy of what is deleted, just before it goes (a `pre_delete` signal on every model in KEPT).

The copy holds the thing and everything Django deletes with it (a complaint's photos and history, a user's profile
and shifts …), the links to it that Django empties (SET_NULL), and a copy of its files (the rows' own delete
removes the originals). Everything deleted in one request becomes one record («a complaint and its photos»),
named after the last thing deleted, which is the main one (Django deletes the parts first). Outside a request
(a script on the server) each delete() call is its own record.

Deleting for good (a report from the trash, a record from «المحذوفات») runs inside `for_good()`: nothing is kept."""
import contextlib
import contextvars
import json
import threading
import uuid
from collections import Counter

from django.apps import apps
from django.core import serializers
from django.core.files.storage import default_storage
from django.db import connections, models
from django.db.models.deletion import Collector
from django.db.models.signals import pre_delete

from .. import audit
from .registry import KEPT, label_of

_off = contextvars.ContextVar("deleted_for_good", default=False)
_loose = threading.local()   # outside a request: the record of the current delete() call


@contextlib.contextmanager
def for_good():
    """Delete without keeping a copy (the thing is being deleted from the trash itself)."""
    token = _off.set(True)
    try:
        yield
    finally:
        _off.reset(token)


# ── what the record holds ──────────────────────────────────────────────────────────────────────────────────────

def _key(row):
    return f"{row['model']}:{row['pk']}"


def describe(instance):
    """The name shown on the trash page: the thing's own name, or (a photo, a corrective action) its parent's."""
    if instance._meta.label == "auth.User":
        return instance.get_full_name() or instance.username
    text = str(instance)
    if " object (" not in text:
        return text[:300]
    for f in instance._meta.concrete_fields:
        if f.many_to_one and getattr(instance, f.attname, None):
            try:
                return str(getattr(instance, f.name))[:300]
            except models.ObjectDoesNotExist:
                continue
    return f"#{instance.pk}"


PARENTS = ("evaluation", "line", "action", "complaint", "claim")   # the links from a part to what it's part of


def _branch_of(instance):
    """The branch the thing belongs to, to show the record only to whoever may see that branch."""
    if instance._meta.label == "quality.Branch":
        return instance.pk
    if hasattr(instance, "branch_id"):
        return instance.branch_id
    for name in PARENTS:   # a photo, a corrective action …: the branch of the thing it is in
        if getattr(instance, f"{name}_id", None):
            try:
                return _branch_of(getattr(instance, name))
            except models.ObjectDoesNotExist:
                return None
    return None


def _keep_file(field_file):
    """Copy a file aside (its row's delete removes the original); returns the copy's name, or "" if it's missing."""
    try:
        with default_storage.open(field_file.name) as fh:
            return default_storage.save(f"deleted/{uuid.uuid4().hex}/{field_file.name.rsplit('/', 1)[-1]}", fh)
    except (OSError, ValueError):
        return ""


def _snapshot(instance, using):
    """Everything deleting `instance` takes with it: rows (parents first), emptied links and files."""
    collector = Collector(using=using)
    collector.collect([instance])
    collector.sort()   # children first, as Django deletes them …
    rows = [obj for objs in reversed(list(collector.data.values())) for obj in objs]   # … so parents first here
    for qs in collector.fast_deletes:   # rows Django deletes in one query (no signals): logs, m2m links …
        rows += list(qs)
    relinks = []
    for (field, value), groups in collector.field_updates.items():
        changed = [[obj.pk, getattr(obj, field.attname)] for objs in groups for obj in objs]
        if changed:
            relinks.append({"model": field.model._meta.label, "field": field.attname, "set_to": value,
                            "rows": changed})
    files = []
    for obj in rows:
        for f in obj._meta.concrete_fields:
            value = getattr(obj, f.attname) if isinstance(f, models.FileField) else None
            if value and getattr(value, "name", ""):
                kept = _keep_file(value)
                if kept:
                    files.append({"name": value.name, "kept": kept})
    data = json.loads(serializers.serialize("json", rows))
    return data, relinks, files


def _parts(data, main_key):
    """How many of each kept thing went with the main one, e.g. {"صورة شكوى": 3}."""
    counts = Counter()
    for row in data:
        if _key(row) != main_key and row["model"] in {k.lower() for k in KEPT}:
            label = next(v for k, v in KEPT.items() if k.lower() == row["model"])
            counts[label] += 1
    return dict(counts)


# ── one record per request (or per delete() call) ──────────────────────────────────────────────────────────────

def _holder(using):
    """Where this deletion's record is noted: the request's notes, or the current delete() call's."""
    state = audit.request_state()
    if state is not None:
        return state.setdefault("deleted", {})
    block = connections[using].atomic_blocks[-1] if connections[using].atomic_blocks else None
    if getattr(_loose, "block", None) is not block or block is None:
        _loose.block, _loose.notes = block, {}
    return _loose.notes


def _pre_delete(sender, instance, using="default", **kwargs):
    from ..models import DeletedRecord

    name = label_of(sender)
    if name is None or _off.get():
        return
    notes = _holder(using)
    main_key = f"{sender._meta.label.lower()}:{instance.pk}"
    if main_key in notes.setdefault("seen", set()):
        return   # already in the record, with the thing it goes with
    data, relinks, files = _snapshot(instance, using)
    record = notes.get("record")
    if record is not None and DeletedRecord.objects.filter(pk=record.pk).exists():
        # the thing a part already kept goes with: its rows go first (parents first), the parts' rows stay
        new = [row for row in data if _key(row) not in notes["seen"]]
        record.objects_data = new + record.objects_data
        record.relinks += relinks
        record.files += files
    else:
        user, who = audit.current_user()
        record = DeletedRecord(user=user, user_label=who, objects_data=data, relinks=relinks, files=files)
    notes["seen"].update(_key(row) for row in data)
    record.model, record.object_label, record.branch_id = name, describe(instance), _branch_of(instance)
    record.parts = _parts(record.objects_data, main_key)
    record.save()
    notes["record"] = record


def connect():
    for label in KEPT:
        model = apps.get_model(label)
        pre_delete.connect(_pre_delete, sender=model, dispatch_uid=f"deleted_keep_{label}")
