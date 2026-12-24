"""The logging handler that gives each fault to «الأخطاء» (quality/errors/recorder.py). It is here, and not in the app,
because Django sets the logging up before the app's data can be used: the recorder is imported at the first fault.

Nothing here may break the page that is already failing: whatever goes wrong is only printed."""
import logging
import threading

_busy = threading.local()   # keeping a fault that itself fails must not start over


class KeepErrors(logging.Handler):
    """Passes each error on, to be written in the database."""

    def emit(self, record):
        if getattr(_busy, "on", False):
            return
        _busy.on = True
        try:
            from quality.errors.recorder import keep
            keep(record)
        except Exception:   # e.g. the database is down: the console still has the fault itself
            self.handleError(record)
        finally:
            _busy.on = False
