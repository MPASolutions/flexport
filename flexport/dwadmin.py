"""
The configuration screens, as django-webix renders them.

These classes are declared and not registered, the way the contrib packages of
django-webix declare theirs: a project mounts them on its own admin site, because
the site belongs to the project and this package cannot know which one it is.

    from flexport.dwadmin import ExportAdmin, ExportTemplateAdmin, StyleExportAdmin

    site.register(Export, admin_class=ExportAdmin)
    site.register(StyleExport, admin_class=StyleExportAdmin)
    site.register(ExportTemplate, admin_class=ExportTemplateAdmin)

Registering a model does not put it on the menu: the entries are rows of
WebixAdminMenu, written by the project through its own ``custom_dwadmin_menu``.

Importing this module needs django-webix, and nothing imports it on its own.
"""

import json
from io import StringIO

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import escapejs
from django.utils.text import format_lazy
from django.utils.translation import gettext as _, ngettext
from django_webix.contrib import admin
from django_webix.forms import WebixTabularInlineFormSet
from django_webix.views.generic.decorators import action_config

from flexport.config_io import dump_export, inspect_documents, load_documents, parse_uploaded_document
from flexport.dwadmin_forms import (
    COLUMN_NOTE_ALARM,
    COLUMN_NOTE_COLOUR,
    COLUMN_NOTE_ICON_ALARM,
    COLUMN_NOTE_ICON_KIND,
    COLUMN_NOTE_ICON_MULTI,
    ExportWebixForm,
    FieldExportWebixForm,
    SheetExportWebixForm,
    SheetExportWebixFormSet,
    StyleExportWebixForm,
)
from flexport.models import Export, FieldExport, SheetExport, StyleExport
from flexport.preview import PREVIEW_MAX_ROWS, PREVIEW_ROWS, _positive_int, explain_empty, preview_sheets
from flexport.utils import (
    CSV_FIELDS,
    CSV_FORMATS,
    PAIR_SEPARATOR,
    TEMPLATE_FORMATS,
    can_manage_flexport,
    configuration_size_error,
    count_broken_columns,
    count_unreachable_columns,
    import_done_message,
    unknown_permissions_message,
)
from flexport.utils_search import KIND_CONCRETE

# ###################################### INLINES ######################################


class SheetExportInline(WebixTabularInlineFormSet):
    model = SheetExport
    form_class = SheetExportWebixForm
    custom_formset_class = SheetExportWebixFormSet
    sortable_field = "order"
    # What the rows can do is asked for at the end of the page and not here: see
    # the template itself for why the order matters.
    template_name = "flexport/dwadmin/include/tabular_deferred.js"
    # extra_views reads this from factory_kwargs and never from an attribute of
    # its own: an "extra" written up here is accepted in silence and ignored.
    factory_kwargs = {"extra": 1}


class FieldExportInline(WebixTabularInlineFormSet):
    """
    The columns of the export, one row each.

    No spare row: an empty column means every field of the model, so a row offered
    for free reads as a column that exports everything, and saving the page without
    noticing creates exactly that.
    """

    model = FieldExport
    form_class = FieldExportWebixForm
    sortable_field = "order"
    panel_fields = ["all_fields_exclude", "permission", "style_field", "style_column"]
    # No spare row, and this is the only place extra_views reads it from.
    factory_kwargs = {"extra": 0}
    template_name = "flexport/dwadmin/include/tabular_deferred.js"

    def get_form_kwargs(self) -> dict:
        # Each column is a path that starts from the model of the export, so the
        # row cannot describe itself without knowing which export it belongs to.
        kwargs = super().get_form_kwargs()
        kwargs["export"] = self.object
        kwargs["shared_choices"] = self.shared_choices()
        return kwargs

    def shared_choices(self) -> dict:
        """
        The options of the three relation fields, read once for the whole page.

        Sheets and styles are the same on every row, and a form left to itself
        reads them again for each one. Handing over the lists already built is the
        difference between a page of twenty queries per column and a page that
        costs the same whether it holds one column or ninety.

        Kept on the view and not on the inline, because get_form_kwargs is called
        once per row and the inline is rebuilt every time: on the inline the lists
        would be read again for each row, which is the very cost this avoids. The
        view lives exactly as long as the request, which is how long they are good for.
        """
        holder = self.view if self.view is not None else self
        cached = getattr(holder, "_flexport_shared_choices", None)
        if cached is not None:
            return cached
        export = self.object
        sheets = (
            list(SheetExport.objects.filter(export=export).order_by("order"))
            if export is not None and export.pk is not None
            else []
        )
        styles = list(StyleExport.objects.all())
        empty = [("", "---------")]
        sheet_choices = empty + [(sheet.pk, str(sheet)) for sheet in sheets]
        style_choices = empty + [(style.pk, str(style)) for style in styles]
        choices = {
            "sheet": sheet_choices,
            "style_field": style_choices,
            "style_column": style_choices,
        }
        holder._flexport_shared_choices = choices
        return choices

    def get_queryset(self):
        """
        The rows of the page, with what every row shows already on board.

        ``self.model`` is the model of the parent here, because InlineFormSetFactory
        rebinds it in its __init__ and moves the model of the inline to
        ``inline_model``: reading the wrong one builds a queryset of exports, which
        the formset then filters by a field exports do not have.

        The formset still filters these by the export they belong to.
        """
        return self.inline_model._default_manager.select_related("sheet", "style_field", "style_column")


# ###################################### ACTIONS ######################################


@action_config(
    action_key="flexport_duplicate",
    response_type="json",
    # it writes new exports, so it is the permission to add and not the one to edit:
    # today the mixin answers the same to all four, a project overriding one would not
    allowed_permissions=["add"],
    short_description=_("Duplicate the chosen exports"),
    icon="fa-copy",
)
def duplicate_exports_action(self, request: HttpRequest, qs) -> JsonResponse:
    copies = [export.duplicate() for export in qs]
    return JsonResponse(
        {
            "status": True,
            "message": ngettext("%(count)d export duplicated.", "%(count)d exports duplicated.", len(copies))
            % {"count": len(copies)},
        }
    )


@action_config(
    action_key="flexport_download_configuration",
    response_type="blank",
    allowed_permissions=["view"],
    short_description=_("Download the configuration"),
    icon="fa-download",
)
def download_configuration_action(self, request: HttpRequest, qs) -> HttpResponse:
    documents = [dump_export(export) for export in qs]
    payload = documents[0] if len(documents) == 1 else documents
    response = HttpResponse(
        json.dumps(payload, indent=1, ensure_ascii=False, default=str),
        content_type="application/json",
    )
    response["Content-Disposition"] = 'attachment; filename="flexport-config.json"'
    return response


@action_config(
    action_key="flexport_install_default_styles",
    response_type="json",
    allowed_permissions=["add"],
    short_description=_("Install the styles that ship with flexport"),
    icon="fa-palette",
)
def install_default_styles_action(self, request: HttpRequest, qs) -> JsonResponse:
    """The shipped styles, without opening a shell. The command reports what it did."""
    output = StringIO()
    call_command("flexport_init_styles", stdout=output)
    return JsonResponse({"status": True, "message": output.getvalue().strip(), "message_on_popup": True})


# ####################################### ADMINS ######################################


class FlexportManagerMixin:
    """
    Configuring an export means choosing any model of the project and reading it,
    so all four permissions answer the same question.

    The project decides what that question is, by writing can_manage_flexport on
    its own user model. Left alone, only a superuser gets through.
    """

    def has_view_permission(self, view, request: HttpRequest, obj=None) -> bool:
        return can_manage_flexport(getattr(request, "user", None))

    def has_add_permission(self, view, request: HttpRequest) -> bool:
        return can_manage_flexport(getattr(request, "user", None))

    def has_change_permission(self, view, request: HttpRequest, obj=None) -> bool:
        return can_manage_flexport(getattr(request, "user", None))

    def has_delete_permission(self, view, request: HttpRequest, obj=None) -> bool:
        return can_manage_flexport(getattr(request, "user", None))


class ExportTemplateAdmin(FlexportManagerMixin, admin.ModelWebixAdmin):
    list_display = ["name"]
    enable_json_loading = True


class StyleExportAdmin(FlexportManagerMixin, admin.ModelWebixAdmin):
    form = StyleExportWebixForm
    enable_json_loading = True
    list_display = [
        {
            "field_name": "name",
            "datalist_column": format_lazy(
                """{{
                id: "name",
                serverFilterType: "icontains",
                header: ["{}", {{content: "serverFilter"}}],
                fillspace: true,
                sort: "server"
                }}""",
                escapejs(_("Name")),
            ),
        },
        {
            "field_name": "colour",
            "datalist_column": format_lazy(
                """{{
                id: "colour",
                header: ["{}"],
                adjust: "all",
                template: template_colour_rgb
                }}""",
                escapejs(_("Colour")),
            ),
        },
        {
            "field_name": "num_format",
            "datalist_column": format_lazy(
                """{{
                id: "num_format",
                serverFilterType: "icontains",
                header: ["{}", {{content: "serverFilter"}}],
                adjust: "all",
                sort: "server"
                }}""",
                escapejs(_("Number format")),
            ),
        },
    ]
    actions = [install_default_styles_action]


class ExportAdmin(FlexportManagerMixin, admin.ModelWebixAdmin):
    form = ExportWebixForm
    inlines = [SheetExportInline, FieldExportInline]
    enable_json_loading = True
    actions = [duplicate_exports_action, download_configuration_action]
    # Only on change: the preview needs an export that exists, and the box that
    # confirms a model change needs a saved model to differ from.
    change_form_template = "flexport/dwadmin/export_update.js"
    # The sheets and the columns are two lists of their own: keeping them beside the
    # settings of the export, rather than below them, is what a tab is for.
    template_form_style = "tabs"
    # Only there to ask for the row behaviour the inlines no longer ask for themselves.
    add_form_template = "flexport/dwadmin/export_create.js"

    def post_forms_valid(self, view, form=None, inlines=None, **kwargs):
        """
        After a change of model or of depth, say what it did to the columns.

        The counts live in utils and the Django screens have always shown them: a
        column is a path that starts from the model, so changing the model can leave
        some of them pointing nowhere, and lowering the depth hides others from the
        picker while the extractor keeps writing them. Saving and being told nothing
        is how a broken export looks exactly like a working one.
        """
        result = super(view.__class__, view).post_forms_valid(form, inlines, **kwargs)
        export = view.object
        warning = unknown_permissions_message(export)
        if warning is not None:
            messages.warning(view.request, warning)
        if form is not None and "model" in getattr(form, "changed_data", []):
            model = export.model.model_class()
            if model is None:
                messages.warning(view.request, _("The model this export reads is not in the code any more."))
            else:
                broken = count_broken_columns(export, model)
                if broken:
                    messages.warning(
                        view.request,
                        ngettext(
                            "%(count)d column no longer resolves on the new model: fix it or remove it.",
                            "%(count)d columns no longer resolve on the new model: fix them or remove them.",
                            broken,
                        )
                        % {"count": broken},
                    )
        if form is not None and "depth" in getattr(form, "changed_data", []):
            deeper = count_unreachable_columns(export, export.depth, form.initial.get("depth"))
            if deeper:
                messages.warning(
                    view.request,
                    ngettext(
                        "%(count)d column sits deeper than the new search depth: it is still exported, "
                        "but the picker will not find it any more.",
                        "%(count)d columns sit deeper than the new search depth: they are still exported, "
                        "but the picker will not find them any more.",
                        deeper,
                    )
                    % {"count": deeper},
                )
        return result

    def get_extra_context(self, view=None, request: HttpRequest = None) -> dict:
        context = super().get_extra_context(view, request)
        # The script that follows the file type needs the same list the extractor
        # reads the template for, and reading it from here is what keeps the two
        # from drifting apart.
        context["flexport_template_formats"] = list(TEMPLATE_FORMATS)
        # and the same for the settings only a csv reads
        context["flexport_csv_formats"] = list(CSV_FORMATS)
        context["flexport_csv_fields"] = ["id_%s" % name for name in CSV_FIELDS]
        # The two halves of a column travel joined, and the script that reads the
        # chosen path back apart has no business knowing how they were joined.
        context["flexport_pair_separator"] = PAIR_SEPARATOR
        # What the row says about its own choice, kept in step with the server: the
        # wording and the two colours are decided once, here, and the script only
        # fills in the number when somebody picks something else.
        context["flexport_column_note"] = json.dumps(
            {
                "columns": ngettext("%(count)d column", "%(count)d columns", 2),
                "colour": COLUMN_NOTE_COLOUR,
                "alarm": COLUMN_NOTE_ALARM,
                "concrete": KIND_CONCRETE,
                "icon_alarm": COLUMN_NOTE_ICON_ALARM,
                "icon_multi": COLUMN_NOTE_ICON_MULTI,
                "icon_kind": COLUMN_NOTE_ICON_KIND,
            }
        )
        export = getattr(view, "object", None)
        if export is not None and export.pk is not None:
            context["flexport_url_preview"] = reverse(
                "%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_list() + ".preview"),
                kwargs={"object_id": export.pk},
            )
            context["flexport_saved_model"] = "%s" % (export.model_id or "")
        return context

    def get_inlines(self, view, object, request: HttpRequest) -> list:
        # The columns inline needs an export that exists, to know its sheets and to
        # search the fields of its model, so it only shows up on change.
        if object is None or object.pk is None:
            return [SheetExportInline]
        return [SheetExportInline, FieldExportInline]

    @property
    def list_display(self) -> list:
        # A property so the headings are translated in the language of the request:
        # they are built into a javascript string, which format_lazy cannot delay.
        return [
            {
                "field_name": "action_name",
                "datalist_column": format_lazy(
                    """{{
                    id: "action_name",
                    serverFilterType: "icontains",
                    header: ["{}", {{content: "serverFilter"}}],
                    fillspace: true,
                    sort: "server"
                    }}""",
                    escapejs(_("Action name")),
                ),
            },
            {
                "field_name": "file_type",
                "datalist_column": format_lazy(
                    """{{
                    id: "file_type",
                    serverFilterType: "icontains",
                    header: ["{}", {{content: "serverFilter"}}],
                    adjust: "all",
                    sort: "server"
                    }}""",
                    escapejs(_("File type")),
                ),
            },
            {
                "field_name": "active",
                "datalist_column": format_lazy(
                    """{{
                    id: "active",
                    header: ["{}"],
                    adjust: "all",
                    template: custom_checkbox_yesno
                    }}""",
                    escapejs(_("Active")),
                ),
            },
            {
                "field_name": "id",
                "datalist_column": format_lazy(
                    """{{
                    id: "id",
                    header: ["{}"],
                    adjust: "all",
                    template: function (obj) {{
                        return "<a href='{}" + obj.id + "/preview/' target='_blank' rel='noopener'>{}</a>";
                    }}
                    }}""",
                    escapejs(_("Preview")),
                    escapejs(self.preview_base_url()),
                    escapejs(_("Preview")),
                ),
            },
        ]

    def preview_base_url(self) -> str:
        """Where the preview of an export lives, without the export itself."""
        return reverse("%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_list())).rstrip("/") + "/"

    # ################################# EXTRA SCREENS #################################

    def get_urls(self) -> list:
        own = [
            path("<int:object_id>/preview/", self.preview_view, name=self.get_url_pattern_list() + ".preview"),
            path(
                "import-configuration/",
                self.import_configuration_view().as_view(),
                name=self.get_url_pattern_list() + ".import",
            ),
        ]
        return own + super().get_urls()

    def import_configuration_view(self) -> type:
        """
        The screen that reads a configuration document.

        Not an action: actions post their parameters as one json string, so a file
        picked in the browser would never reach the server through that road.
        """
        _admin = self

        from django_webix.views import WebixTemplateView

        class WebixAdminImportView(WebixTemplateView):
            template_name = "flexport/dwadmin/import_configuration.js"

            def dispatch(self, request, *args, **kwargs):
                # A view added by a ModelWebixAdmin never passes through the wrapper
                # the admin site puts around its own urls, so this is the only check.
                if not can_manage_flexport(getattr(request, "user", None)):
                    raise PermissionDenied
                return super().dispatch(request, *args, **kwargs)

            def get_context_data(self, **context):
                context = super().get_context_data(**context)
                context.update(_admin.import_context())
                return context

            def post(self, request, *args, **kwargs):
                return _admin.read_configuration(request)

        return WebixAdminImportView

    def preview_view(self, request: HttpRequest, object_id: int) -> HttpResponse:
        """
        The first rows this export would produce, read back from a real file.

        A view added here never passes through the wrapper the admin site puts
        around its own urls, so both checks below are the only ones there are.
        Without them this page hands the contents of any table to anybody logged in.
        """
        if not can_manage_flexport(getattr(request, "user", None)):
            raise PermissionDenied
        try:
            export = Export.objects.get(pk=object_id)
        except Export.DoesNotExist:
            raise Http404
        # Reading the configuration of an export says nothing about the right to
        # read what it exports: this page shows records of another model entirely.
        model = export.model.model_class()
        if model is not None and not request.user.has_perm(
            "%s.view_%s" % (model._meta.app_label, model._meta.model_name)
        ):
            raise PermissionDenied

        wanted = _positive_int(request.GET.get("rows"), PREVIEW_ROWS, PREVIEW_MAX_ROWS)
        context = {"export": export, "sheets": []}
        try:
            context["sheets"] = preview_sheets(export, wanted, user=request.user)
        except PermissionDenied:
            # a refusal from the host project has to stay one
            raise
        except Http404:
            # How the extractor says that nothing came out. Letting it reach the
            # browser shows a bare 404, which reads as a broken page: almost always
            # the table is simply empty and the configuration is fine.
            context["failure"] = explain_empty(export)
        except Exception as error:  # a broken configuration is the very case this page is for
            context["failure"] = "%s: %s" % (type(error).__name__, error)
        return TemplateResponse(request, "admin/flexport/export/preview.html", context)

    def read_configuration(self, request: HttpRequest) -> JsonResponse:
        """
        Read a configuration document, after saying what it would change.

        Nothing below trusts the file: it was picked in a browser, so a json that
        is not a configuration is an answer to give and never an exception to let
        out. Downloading two or more exports writes a list, which makes that shape
        the one this package produces itself.
        """
        uploaded = request.FILES.get("document")
        if uploaded is None:
            return JsonResponse({"status": False, "errors": [_("Choose a file first.")]}, status=400)
        size_error = configuration_size_error(getattr(uploaded, "size", None))
        if size_error is not None:
            return JsonResponse({"status": False, "errors": [size_error]}, status=400)
        # Every shape a file picked in a browser can have comes back as a refusal
        # here, and never as an exception on its way out: the reading and the
        # checking live together in config_io, so both screens ask the same thing.
        try:
            documents = parse_uploaded_document(uploaded.read())
        except ValueError as error:
            return JsonResponse({"status": False, "errors": [str(error)]}, status=400)

        if request.POST.get("dry_run"):
            return JsonResponse({"status": True, "report": inspect_documents(documents)})

        try:
            exports, report = load_documents(documents, replace=bool(request.POST.get("replace")))
        except ValueError as error:
            return JsonResponse({"status": False, "errors": [str(error)]}, status=400)
        if len(exports) == 1:
            redirect_url = reverse(
                "%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_update()),
                kwargs={"pk": exports[0].pk},
            )
        else:
            redirect_url = reverse("%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_list()))
        return JsonResponse(
            {
                "status": True,
                "warnings": report["warnings"],
                "message": import_done_message([export.action_name for export in exports]),
                "redirect_url": redirect_url,
            }
        )

    def import_context(self) -> dict:
        return {
            "url_import": reverse("%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_list() + ".import")),
            "url_list": reverse("%s:%s" % (self.admin_site.urls_namespace, self.get_url_pattern_list())),
        }
