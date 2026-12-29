"""`manage.py write_updating_page`: writes the page nginx shows while the app is being updated (quality/updating.py)."""
from django.core.management.base import BaseCommand

from quality import updating


class Command(BaseCommand):
    help = "Writes the «updating» page that nginx sends while the app is stopped."

    def handle(self, *args, **options):
        self.stdout.write("updating page: written" if updating.write() else "updating page: not written")
