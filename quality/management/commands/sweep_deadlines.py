from django.core.management.base import BaseCommand

from quality.workflow import sweep


class Command(BaseCommand):
    help = "Apply passed approval deadlines (automatic approval / acceptance) and send escalations."

    def handle(self, *args, **options):
        self.stdout.write(f"{sweep()} visit(s) updated")
