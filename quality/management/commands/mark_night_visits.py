"""Mark quality visits as night visits, e.g. the visits of one day that were made at night before the box existed.

    manage.py mark_night_visits --date 2026-12-04 --dry-run     # list what would change
    manage.py mark_night_visits --date 2026-12-04               # mark them (logged in each visit's history)
    manage.py mark_night_visits --by-time --from 2026-11-01     # mark those saved from 8 PM to 3 AM
"""
import datetime

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from quality.models import Evaluation, EvaluationChange, is_night_time


def _date(value):
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise CommandError(f"تاريخ مش صحيح: {value} (المفروض YYYY-MM-DD)")


class Command(BaseCommand):
    help = "Mark quality visits as night visits (by visit date, or by the time they were saved)."

    def add_arguments(self, parser):
        parser.add_argument("--date", action="append", default=[], help="visit date YYYY-MM-DD (repeatable)")
        parser.add_argument("--by-time", action="store_true",
                            help="mark visits first saved from 8 PM to 3 AM (with --from / --to)")
        parser.add_argument("--from", dest="date_from")
        parser.add_argument("--to", dest="date_to")
        parser.add_argument("--user", help="username written in the visits' history (default: the first superuser)")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **opts):
        dates = [_date(d) for d in opts["date"]]
        if not dates and not opts["by_time"]:
            raise CommandError("حدد --date أو --by-time")
        qs = Evaluation.objects.filter(kind="quality", night=False).select_related("branch").order_by("date", "pk")
        if dates:
            qs = qs.filter(date__in=dates)
        if opts["date_from"]:
            qs = qs.filter(date__gte=_date(opts["date_from"]))
        if opts["date_to"]:
            qs = qs.filter(date__lte=_date(opts["date_to"]))
        visits = [e for e in qs if not opts["by_time"] or is_night_time(e.created_at)]
        # a branch has one night visit a day: one already there (or marked first here) keeps the other by day
        taken, clash = set(Evaluation.objects.filter(kind="quality", night=True).values_list("branch_id", "date")), []
        for e in list(visits):
            if (e.branch_id, e.date) in taken:
                visits.remove(e)
                clash.append(e)
            else:
                taken.add((e.branch_id, e.date))
        for e in clash:
            self.stdout.write(self.style.WARNING(f"skipped {e.pk}\t{e.date}\t{e.branch.name}: "
                                                 f"the branch already has a night visit that day"))

        User = get_user_model()
        user = (User.objects.filter(username=opts["user"]).first() if opts["user"]
                else User.objects.filter(is_superuser=True).order_by("pk").first())
        if opts["user"] and not user:
            raise CommandError(f"مفيش مستخدم اسمه {opts['user']}")

        for e in visits:
            self.stdout.write(f"{e.pk}\t{e.date}\t{e.branch.name}\t{e.created_at:%Y-%m-%d %H:%M}")
        if opts["dry_run"]:
            self.stdout.write(self.style.WARNING(f"{len(visits)} visit(s) would be marked (dry run)"))
            return
        with transaction.atomic():
            for e in visits:
                e.night = True
                e.save(update_fields=["night"])
                pct = e.totals()[2]
                EvaluationChange.objects.create(
                    evaluation=e, user=user, created=False, old_percent=pct, new_percent=pct,
                    user_label=(user.get_full_name() or user.username) if user else "النظام",
                    details=[{"kind": "night", "section": "", "item": "", "old": False, "new": True}])
        self.stdout.write(self.style.SUCCESS(f"{len(visits)} visit(s) marked as night visits"))
