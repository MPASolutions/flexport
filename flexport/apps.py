

from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy as _


class FlexportConfig(AppConfig):
    name = 'flexport'

    def ready(self):
        # CHECK configurazione settings
        if not hasattr(settings, 'FLEXPORT_PDF_TEMPLATES_PATH') or not settings.FLEXPORT_PDF_TEMPLATES_PATH:
            raise Exception(_('FLEXPORT_PDF_TEMPLATES_PATH is not set in your settings.py'))
        if not hasattr(settings, 'FLEXPORT_TEMP_PATH') or not settings.FLEXPORT_TEMP_PATH:
            raise Exception(_(' FLEXPORT_TEMP_PATH is not set in your settings.py'))
