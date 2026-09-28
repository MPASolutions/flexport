"""
The registration a host project writes, here so the suite exercises the real road.

``django_webix.contrib.admin`` imports this module through ``autodiscover_modules``
on every installed app, and it does so only when that contrib is installed: the
suite without django-webix never reaches this file and needs no guard for it.
"""

from django_webix.contrib.admin import site

from flexport.dwadmin import ExportAdmin, ExportTemplateAdmin, StyleExportAdmin
from flexport.models import Export, ExportTemplate, StyleExport

for _model, _admin_class in (
    (Export, ExportAdmin),
    (StyleExport, StyleExportAdmin),
    (ExportTemplate, ExportTemplateAdmin),
):
    if not site.is_registered(_model):
        site.register(_model, admin_class=_admin_class)
