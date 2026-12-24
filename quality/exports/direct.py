"""A PDF / Excel made while the person waits (when «في الخلفية» is off, or the page's script didn't run). One at a time
in each server process, so a few big reports can't take every worker of the app."""
import threading

from django.contrib import messages
from django.shortcuts import redirect

from .runner import Refused

_one = threading.BoundedSemaphore(1)


def made_now(request, make):
    """The answer of `make()` (which makes the file), or back to «تقاريري» with the reason it wasn't made."""
    if not _one.acquire(blocking=False):
        messages.info(request, "فيه تقرير تاني بيتجهز دلوقتي. استنى شوية وجرّب تاني.")
        return redirect("exports")
    try:
        return make()
    except Refused as e:
        messages.error(request, str(e))
        return redirect("exports")
    finally:
        _one.release()
