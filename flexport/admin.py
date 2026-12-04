import json
import traceback
from io import StringIO

from django import forms
from django.apps import apps
from django.contrib import admin, messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import models
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _, ngettext

from flexport.config_io import dump_export, inspect_documents, load_documents, parse_uploaded_document
from flexport.fields import ColorInput, ColorLiteField
from flexport.forms import ExportForm, FieldExportForm, SheetExportForm, SheetExportInlineFormset
from flexport.models import Export, ExportTemplate, FieldExport, SheetExport, StyleExport
from flexport.preview import PREVIEW_MAX_ROWS, PREVIEW_ROWS, _positive_int, explain_empty, preview_sheets
from flexport.utils import (
    configuration_size_error,
    count_broken_columns,
    count_unreachable_columns,
    import_done_message,
    unknown_permissions_message,
)
from flexport.widgets import FieldPathWidget

try:  # grappelli is optional: without it the inlines are plain, with it they are sortable
    from grappelli.forms import GrappelliSortableHiddenMixin
except ImportError:  # pragma: no cover - depends on the host project
    GrappelliSortableHiddenMixin = None

if not admin.site.is_registered(ContentType):
    admin.site.register(ContentType)


def _sortable_inline_base():
    """Return the inline base class, sortable when grappelli is installed."""
    if GrappelliSortableHiddenMixin is not None and apps.is_installed("grappelli"):

        class _Base(GrappelliSortableHiddenMixin, admin.TabularInline):
            sortable_field_name = "order"

        return _Base
    return admin.TabularInline


SortableTabularInline = _sortable_inline_base()


class SheetExportInline(SortableTabularInline):
    form = SheetExportForm
    model = SheetExport
    extra = 1
    formset = SheetExportInlineFormset


class FieldExportInline(SortableTabularInline):
    compact = True
    model = FieldExport
    form = FieldExportForm
    # No spare row: an empty field means every field of the model, so a row
    # offered for free reads as a column that exports everything, and saving the
    # page without noticing creates exactly that.
    extra = 0
    # a TextField renders as a ten row box and drags the whole table down with it
    formfield_overrides = {models.TextField: {"widget": forms.Textarea(attrs={"rows": 2})}}

    class Media:
        css = {"screen": ("flexport/css/flexport_admin.css",)}
        js = ("flexport/js/inline_fields.js",)

    def get_formset(self, request, obj=None, **kwargs):
        # the widget needs the export to build its urls, and formfield_for_dbfield
        # is not given the object: the request is the only per request carrier
        request._flexport_export = obj
        formset = super().get_formset(request, obj=obj, **kwargs)
        # Limit the sheets to the ones of this export, on the queryset and not on
        # the choices, otherwise the value is never validated on save.
        formset.form.base_fields["sheet"].queryset = SheetExport.objects.filter(export=obj).order_by("order")

        # the form fills in the sheet and the order by itself, and needs the
        # export to know what to fill them with
        class _Formset(formset):
            def get_form_kwargs(self, index):
                return {**super().get_form_kwargs(index), "export": obj}

        return _Formset

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        export = getattr(request, "_flexport_export", None)
        if db_field.name == "model" and export is not None:
            kwargs["widget"] = FieldPathWidget(
                search_url=reverse("flexport_js_field_search", kwargs={"id_extract": export.pk}),
                resolve_url=reverse("flexport_js_resolve_paths", kwargs={"id_extract": export.pk}),
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)


@admin.register(ExportTemplate)
class ExportTemplateAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = [
        "name",
    ]


@admin.register(StyleExport)
class StyleExportAdmin(admin.ModelAdmin):
    # the admin swaps the widget of every CharField, so the colour picker has to
    # be reinstated here or it never reaches the page
    formfield_overrides = {ColorLiteField: {"widget": ColorInput}}
    list_display = ("name", "_preview", "num_format", "default_for", "is_builtin")
    list_filter = ["is_builtin", "default_for"]
    search_fields = ["name", "code"]
    readonly_fields = ("_preview_large", "is_builtin")

    class Media:
        css = {"screen": ("flexport/css/flexport_admin.css",)}
        js = ("flexport/js/style_editor.js",)

    @admin.display(description=_("Preview"))
    def _preview(self, obj):
        return format_html('<span class="flexport-swatch" style="{}">Abc 1.234,50</span>', obj.css_preview)

    @admin.display(description=_("Preview"))
    def _preview_large(self, obj):
        return format_html(
            '<table class="flexport-sheet-preview">'
            '<tr><th style="{0}">{1}</th><th style="{0}">{1}</th></tr>'
            "<tr><td>Abc</td><td>1.234,50</td></tr>"
            "<tr><td>Def</td><td>987,00</td></tr>"
            "</table>",
            obj.css_preview,
            obj.name,
        )

    fieldsets = (
        (None, {"fields": (("name", "is_builtin"), ("default_for",), "_preview_large")}),
        (
            _("Font"),
            {"fields": (("font_family", "font_size"), ("colour", "bold"), ("italic", "underline"))},
        ),
        (_("Fill"), {"fields": (("back_colour", "pattern"),)}),
        (
            _("Align"),
            {"fields": (("horizontal", "vertical"), ("wrap", "shrink_to_fit"))},
        ),
        (_("Format"), {"fields": (("num_format", "column_width"),)}),
        (
            _("Borders"),
            {
                "fields": (
                    ("left", "left_colour"),
                    ("right", "right_colour"),
                    ("top", "top_colour"),
                    ("bottom", "bottom_colour"),
                )
            },
        ),
        (
            _("Advanced"),
            {
                "classes": ("collapse", "grp-collapse", "grp-closed"),
                "fields": (
                    ("code",),
                    ("indent", "rotation"),
                    ("direction", "charset"),
                    ("outline", "shadow"),
                    ("fore_colour",),
                    ("diag", "diag_colour"),
                    ("need_diag_1", "need_diag_2"),
                    ("css",),
                ),
            },
        ),
    )

    def get_urls(self):
        own = [
            path(
                "install-defaults/",
                self.admin_site.admin_view(self.install_defaults_view),
                name="flexport_styleexport_install_defaults",
            )
        ]
        return own + super().get_urls()

    def install_defaults_view(self, request):
        """Install the shipped styles without opening a shell."""
        if request.method != "POST" or not self.has_add_permission(request):
            raise PermissionDenied
        output = StringIO()
        call_command("flexport_init_styles", stdout=output)
        messages.success(request, output.getvalue().strip())
        return redirect("admin:flexport_styleexport_changelist")


@admin.register(Export)
class ExportAdmin(admin.ModelAdmin):
    form = ExportForm
    list_display = ("action_name", "file_type", "model", "active", "_preview", "sheets_tot", "fields_tot")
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

    class Media:
        css = {"screen": ("flexport/css/flexport_admin.css",)}
        js = ("flexport/js/advanced_toggle.js",)

    def get_inlines(self, request, obj=None):
        # The fields inline needs an existing export to know its sheets, so it only
        # shows up on change. Never assign self.inlines: the ModelAdmin is shared.
        if obj is None:
            return [SheetExportInline]
        return [SheetExportInline, FieldExportInline]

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
                    ("confirm_model_change"),
                    ("depth"),
                    ("exclude_models"),
                )
            },
        ),
        (
            _("Enabling"),
            {
                "classes": ("flexport-advanced-group",),
                "fields": (
                    ("active"),
                    ("groups"),
                    ("permission"),
                ),
            },
        ),
        (
            _("Styles of this export"),
            {
                "classes": ("flexport-advanced-group",),
                "fields": (
                    ("style_field"),
                    ("style_column"),
                ),
            },
        ),
        (
            _("CSV"),
            {
                # follows the file type and not the switch, like the document template
                "classes": ("flexport-csv-group",),
                "fields": (
                    ("csv_delimiter"),
                    ("csv_decimal_separator"),
                    ("csv_bom"),
                    ("csv_date_format"),
                    ("csv_datetime_format"),
                ),
            },
        ),
    )

    # what the scripts of this screen show. A javascript catalogue would depend
    # on how the host project publishes it, while these are rendered by Django
    # and therefore always translated.
    SCRIPT_LABELS = (
        "search a field",
        "every field",
        "columns",
        "set by the model",
        "Exclusions and styles of this column",
        "Show every setting",
        "search a model",
        "no longer in the code",
        "Preview",
        "Every column of this export is a path that starts from the model: "
        "changing it leaves those columns pointing nowhere.",
    )

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        # the page decides on its own whether to open short or whole
        context["flexport_advanced"] = bool(obj and obj.has_advanced_settings)
        context["flexport_labels"] = {label: _(label) for label in self.SCRIPT_LABELS}
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    def preview_view(self, request, object_id):
        """
        The first rows this export would produce, read back from a real file.

        The export is copied in memory as a spreadsheet and run on a handful of
        records: whatever the configured format, what comes out of here is what
        the extractor writes, and not a second opinion about it.
        """
        export = self.get_object(request, object_id)
        if export is None:
            raise Http404
        if not self.has_view_permission(request, export):
            raise PermissionDenied
        # reading the export says nothing about the right to read what it
        # exports: the page shows records of another model entirely
        model = export.model.model_class()
        if model is not None and not request.user.has_perm(
            "%s.view_%s" % (model._meta.app_label, model._meta.model_name)
        ):
            raise PermissionDenied

        wanted = _positive_int(request.GET.get("rows"), PREVIEW_ROWS, PREVIEW_MAX_ROWS)
        # a bare page, the way the sheet itself looks: no chrome of the admin
        # around a table that is only there to be read
        context = {"export": export, "sheets": []}
        try:
            context["sheets"] = preview_sheets(export, wanted, user=request.user)
        except PermissionDenied:
            # a refusal from the host project has to stay one
            raise
        except Http404:
            # how the extractor says that nothing came out. Letting it reach the
            # browser shows a bare 404, which reads as a broken page: almost
            # always the table is simply empty and the configuration is fine.
            context["failure"] = explain_empty(export)
        except Exception as error:  # a broken configuration is the very case this page is for
            context["failure"] = "%s: %s" % (type(error).__name__, error)
            if request.user.is_superuser:
                context["trace"] = traceback.format_exc()
        return TemplateResponse(request, "admin/flexport/export/preview.html", context)

    def save_related(self, request, form, formsets, change):
        # the columns are saved here, after the export, and they name permissions too
        super().save_related(request, form, formsets, change)
        warning = unknown_permissions_message(form.instance)
        if warning is not None:
            messages.warning(request, warning)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            return
        self._report_broken_columns(request, obj, form)
        self._report_unreachable_columns(request, obj, form)

    def _report_broken_columns(self, request, export, form) -> None:
        """After a change of model, say how many columns no longer resolve."""
        if "model" not in form.changed_data:
            return
        model = export.model.model_class()
        if model is None:
            messages.warning(request, _("The chosen model is not in the code any more."))
            return
        broken = count_broken_columns(export, model)
        if broken:
            messages.warning(
                request,
                ngettext(
                    "%(count)d column no longer resolves on the new model: fix it or remove it.",
                    "%(count)d columns no longer resolve on the new model: fix them or remove them.",
                    broken,
                )
                % {"count": broken},
            )

    def _report_unreachable_columns(self, request, export, form) -> None:
        """
        A shallower search does not break anything: the extractor never looks at
        the depth, it walks the paths it is given. What changes is that those
        columns can no longer be found through the picker.
        """
        if "depth" not in form.changed_data:
            return
        deeper = count_unreachable_columns(export, export.depth, form.initial.get("depth"))
        if deeper:
            messages.warning(
                request,
                ngettext(
                    "%(count)d column sits deeper than the new search depth: it is still exported, "
                    "but the picker will not find it any more.",
                    "%(count)d columns sit deeper than the new search depth: they are still exported, "
                    "but the picker will not find them any more.",
                    deeper,
                )
                % {"count": deeper},
            )

    actions = ["duplicate_exports", "download_configuration"]

    @admin.action(description=_("Duplicate the chosen exports"))
    def duplicate_exports(self, request, queryset):
        copies = [export.duplicate() for export in queryset]
        self.message_user(
            request,
            ngettext("%(count)d export duplicated.", "%(count)d exports duplicated.", len(copies))
            % {"count": len(copies)},
            messages.SUCCESS,
        )

    @admin.action(description=_("Download the configuration"))
    def download_configuration(self, request, queryset):
        documents = [dump_export(export) for export in queryset]
        payload = documents[0] if len(documents) == 1 else documents
        response = HttpResponse(
            json.dumps(payload, indent=1, ensure_ascii=False, default=str),
            content_type="application/json",
        )
        response["Content-Disposition"] = 'attachment; filename="flexport-config.json"'
        return response

    # ############################### EXTRA SCREENS ###############################

    def get_urls(self):
        own = [
            path(
                "import-configuration/",
                self.admin_site.admin_view(self.import_configuration_view),
                name="flexport_export_import_configuration",
            ),
            path(
                "<int:object_id>/preview/",
                self.admin_site.admin_view(self.preview_view),
                name="flexport_export_preview",
            ),
        ]
        return own + super().get_urls()

    def import_configuration_view(self, request):
        """Read a configuration document, after saying what it would change."""
        if not self.has_add_permission(request):
            raise PermissionDenied

        report = None
        if request.method == "POST" and request.FILES.get("document"):
            documents = None
            uploaded = request.FILES["document"]
            size_error = configuration_size_error(getattr(uploaded, "size", None))
            if size_error is not None:
                messages.error(request, size_error)
            else:
                try:
                    documents = parse_uploaded_document(uploaded.read())
                except ValueError as error:
                    # not valid UTF-8, not valid JSON, nested too deep to parse,
                    # or json that is not a configuration: one message either way
                    messages.error(request, str(error))

            if documents is not None:
                if request.POST.get("dry_run"):
                    report = inspect_documents(documents)
                else:
                    try:
                        exports, report = load_documents(documents, replace=bool(request.POST.get("replace")))
                    except ValueError as error:
                        messages.error(request, str(error))
                    else:
                        for warning in report["warnings"]:
                            messages.warning(request, warning)
                        messages.success(request, import_done_message([export.action_name for export in exports]))
                        if len(exports) == 1:
                            return redirect("admin:flexport_export_change", exports[0].pk)
                        return redirect("admin:flexport_export_changelist")

        context = {
            **self.admin_site.each_context(request),
            "title": _("Import a configuration"),
            "opts": self.model._meta,
            "report": report,
        }
        return TemplateResponse(request, "admin/flexport/export/import_configuration.html", context)

    @admin.display(description=_("Preview"))
    def _preview(self, obj):
        """
        From the list you look, you do not download.

        The link used to run the extraction over every record of the model, which
        on a real table is a long wait and a large file asked for by one click.
        """
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">{}</a>',
            reverse("admin:flexport_export_preview", args=[obj.pk]),
            _("Preview"),
        )
