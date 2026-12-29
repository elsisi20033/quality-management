"""Put a folder of explainer videos in «فيديوهات الشرح» at once, instead of uploading them one by one.

    python manage.py load_guides /path/to/folder

The folder holds the MP4 files and `guides.json`, a list with one entry per video:

    {"file": "1.mp4", "title": "عمل يومي الفروع", "for_job": false, "jobs": ["مدير فرع"], "places": ["entry"]}

Jobs are written by their name in the app; a name it doesn't have is printed and left out. A video whose title is already
there is skipped, so the command can be run again. Everything can be changed later from «الإعدادات › فيديوهات الشرح»."""
import json
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Max

from quality.guides.common import job_choices
from quality.guides.files import InvalidGuide, put_file
from quality.guides.places import PLACES
from quality.models import GuideVideo


class Command(BaseCommand):
    help = "يحمّل فولدر فيديوهات الشرح (guides.json + ملفات MP4)"

    def add_arguments(self, parser):
        parser.add_argument("folder")

    def handle(self, folder, **options):
        folder = Path(folder)
        try:
            entries = json.loads((folder / "guides.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise CommandError(f"guides.json: {e}") from e
        order = GuideVideo.objects.aggregate(last=Max("order"))["last"] or 0
        for entry in entries:
            if GuideVideo.objects.filter(title=entry["title"]).exists():
                self.stdout.write(f"موجود قبل كده: {entry['title']}")
                continue
            order += 1
            self.load(folder, entry, order)

    def load(self, folder, entry, order):
        codes = {name: code for code, name in job_choices()}
        unknown = [name for name in entry["jobs"] if name not in codes]
        if unknown:
            self.stdout.write(f"{entry['title']}: وظايف مش موجودة: {'، '.join(unknown)}")
        video = GuideVideo(title=entry["title"], for_job=entry.get("for_job", False), order=order,
                           jobs=[codes[name] for name in entry["jobs"] if name in codes],
                           places=[place for place in entry.get("places", []) if place in dict(PLACES)])
        try:
            with open(folder / entry["file"], "rb") as f:
                put_file(video, File(f, name=entry["file"]))
        except (OSError, InvalidGuide) as e:
            self.stdout.write(f"{entry['title']}: متحملش: {e}")
            return
        self.stdout.write(f"اتحمّل: {entry['title']}")
