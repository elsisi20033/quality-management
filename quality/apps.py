from django.apps import AppConfig


class QualityConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'quality'

    def ready(self):
        # report types are read once per request (another process may have added one)
        from django.core.signals import request_started

        from .models import forget_report_types
        request_started.connect(forget_report_types, dispatch_uid="quality_forget_report_types")
        from . import push  # noqa: F401  (logout forgets this phone's notifications)

        from . import audit
        audit.connect()

        from . import deleted
        deleted.connect()   # a copy of what is deleted goes to «المحذوفات»
