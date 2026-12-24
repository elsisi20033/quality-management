"""Turning a page into a PDF (WeasyPrint), for every report of the app. The PDF may only read the app's own pictures
(the logo and the small copies of the photos): text typed by people can't make the server open another file or
address."""
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from django.conf import settings


def allowed(url):
    """May a PDF read this address? Pictures written inside the page, and the app's own made copies only."""
    if url.startswith("data:"):
        return True
    parts = urlparse(url)
    if parts.scheme != "file" or parts.netloc:
        return False
    path = Path(url2pathname(unquote(parts.path) if "%" in parts.path else parts.path)).resolve()
    media = Path(settings.MEDIA_ROOT).resolve()
    return any(path.is_relative_to(media / folder) for folder in ("brand", "thumbs"))


def make(html, base_url):
    """The PDF's bytes."""
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    class OwnFiles(URLFetcher):
        def fetch(self, url, headers=None):
            if not allowed(url):
                raise ValueError(f"not allowed in a PDF: {url[:100]}")
            return super().fetch(url, headers)

    return HTML(string=html, base_url=base_url, url_fetcher=OwnFiles()).write_pdf()
