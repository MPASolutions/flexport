from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy as _


class FlexportConfig(AppConfig):
    name = "flexport"
    # the key the migrations were written with: a project with another DEFAULT_AUTO_FIELD
    # would otherwise be asked for a migration of this package
    default_auto_field = "django.db.models.AutoField"

    def ready(self):
        if not hasattr(settings, "FLEXPORT_PDF_TEMPLATES_PATH") or not settings.FLEXPORT_PDF_TEMPLATES_PATH:
            raise Exception(_("FLEXPORT_PDF_TEMPLATES_PATH is not set in your settings.py"))
