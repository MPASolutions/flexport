import re

from django.conf import settings
from django.contrib import admin
from django.contrib.admin import TabularInline as SortableTabularInline
from django.contrib.contenttypes.models import ContentType
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from flexport.forms import ExportForm, InvoiceOrderInlineFormset, SheetExportForm
from flexport.models import Export, ExportTemplate, FieldExport, SheetExport, StyleExport

admin.site.register(ContentType)


class SheetExportInline(SortableTabularInline):
    form = SheetExportForm
    model = SheetExport
    extra = 1
    formset = InvoiceOrderInlineFormset


class FieldExportInline(admin.TabularInline):
    compact = True
    model = FieldExport
    extra = 1
    exclude = ["style_field"]

    def get_formset(self, request, obj=None, **kwargs):
        formset = admin.TabularInline.get_formset(self, request, obj=None, **kwargs)
        # context = RequestContext(request)
        obj_id = int(re.sub(r"\D", "", request.META["PATH_INFO"]) or 0)
        choices = [("", "---------")]
        for sheet in SheetExport.objects.filter(export=obj_id).order_by("order"):
            choices.append((sheet.id, "%s. %s" % (sheet.order, sheet)))
        formset.form.base_fields["sheet"].choices = choices
        return formset


@admin.register(ExportTemplate)
class ExportTemplateAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = [
        "name",
    ]


@admin.register(StyleExport)
class StyleExportAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = [
        "name",
    ]
    fieldsets = (
        (_("Details"), {"fields": (("name"),)}),
        (
            _("Font"),
            {
                "fields": (
                    ("font_family"),
                    ("colour"),
                    # ('height'),
                    ("italic"),
                    ("bold"),
                    ("shadow"),
                    ("outline"),
                    # ('struck_out'),
                    ("underline"),
                    ("charset"),
                )
            },
        ),
        (
            _("Align"),
            {
                "fields": (
                    ("horizontal"),
                    ("vertical"),
                    ("direction"),
                    ("rotation"),
                    ("indent"),
                    ("shrink_to_fit"),
                    ("wrap"),
                )
            },
        ),
        (
            _("Borders"),
            {
                "fields": (
                    ("left", "left_colour"),
                    ("right", "right_colour"),
                    ("top", "top_colour"),
                    ("bottom", "bottom_colour"),
                    ("diag", "diag_colour"),
                    ("need_diag_1", "need_diag_2"),
                )
            },
        ),
        (
            _("Pattern"),
            {
                "fields": (
                    ("back_colour"),
                    ("fore_colour"),
                    ("pattern"),
                )
            },
        ),
    )


@admin.register(Export)
class ExportAdmin(admin.ModelAdmin):
    form = ExportForm
    list_display = ("action_name", "file_type", "model", "active", "_export_all", "sheets_tot", "fields_tot")
    list_filter = ["file_type", "model", "active"]
    search_fields = ["description", "action_name"]
    # filter_horizontal = ('groups','exclude_models')
    raw_id_fields = (
        "groups",
        "exclude_models",
    )
    autocomplete_lookup_fields = {
        # 'fk': ['related_fk'],
        "m2m": ["groups", "exclude_models"],
    }

    def change_view(self, request, object_id, form_url="", extra_context=None):
        self.inlines = [SheetExportInline, FieldExportInline]
        return super().change_view(request, object_id, form_url, extra_context)

    def add_view(self, request, form_url="", extra_context=None):
        self.inlines = [SheetExportInline]
        return super().add_view(request, form_url, extra_context)

    fieldsets = (
        (
            _("Details"),
            {
                "fields": (
                    ("file_type"),
                    ("template"),
                    ("action_name"),
                    ("file_name"),
                    ("description"),
                )
            },
        ),
        (
            _("Related tables"),
            {
                "fields": (
                    ("app_label"),
                    ("model"),
                    ("depth"),
                    ("exclude_models"),
                )
            },
        ),
        (
            _("Enabling"),
            {
                "fields": (
                    ("active"),
                    ("groups"),
                )
            },
        ),
        (
            _("Default styles"),
            {
                "fields": (
                    ("style_model"),
                    #  ('style_field'),
                    ("style_column"),
                )
            },
        ),
    )

    # link nella change_list per testare l'export di tutti i dati del modello impostato
    def _export_all(self, obj):
        return mark_safe(
            ('<a href="%s/extract/%d/">' + _("Export") + "</a>")
            % (settings.FORCE_SCRIPT_NAME_URL if settings.FORCE_SCRIPT_NAME_URL else "", obj.id)
        )

    _export_all.verbose_name = _("Export")
