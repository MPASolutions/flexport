# -*- coding: utf-8 -*-

from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import ugettext_lazy as _


class FlexportConfig(AppConfig):
    name = 'flexport'

    def ready(self):
        # CHECK configurazione settings
        if not hasattr(settings, 'PDF_TEMPLATES_PATH') or not settings.PDF_TEMPLATES_PATH:
            raise Exception(_('PDF_TEMPLATES_PATH is not set in your settings.py'))
        if not hasattr(settings, 'TEMP_PATH') or not settings.TEMP_PATH:
            raise Exception(_(' TEMP_PATH is not set in your settings.py'))
