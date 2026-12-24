"""`manage.py run_clock`: the service that does the app's timed work every minute (quality/clock.py)."""
import signal
import sys

from django.core.management.base import BaseCommand

from quality import clock


class Command(BaseCommand):
    help = "Deadlines, reminders and timed reports, every minute, until it is stopped."

    def handle(self, *args, **options):
        # as the first process of a container it would ignore «stop» and be killed after 10 seconds
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        self.stdout.write("clock: a round every minute")
        clock.run_forever()
