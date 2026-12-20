"""Download the country database for «سجل الدخول» now (the app also does it by itself every month).

    manage.py geoip_update
"""
from django.core.management.base import BaseCommand, CommandError

from quality import geo


class Command(BaseCommand):
    help = "Download DB-IP's free country database (quality/geo.py)."

    def handle(self, *args, **options):
        path = geo.db_path()
        if not geo.download(path):
            raise CommandError(f"Couldn't download it (see the log). Put the .mmdb file at {path} by hand.")
        self.stdout.write(self.style.SUCCESS(f"Saved {path}"))
