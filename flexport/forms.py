from django import forms
from django.urls import reverse
from django.utils.translation import gettext as _

from flexport.formats import available_choices, is_available
from flexport.models import Export, FieldExport, SheetExport
from flexport.utils import (
    INVALID_SHEET_CHARS,
    MAX_SHEET_NAME_LENGTH,
    count_valid_sheet_forms,
    header_refused_for_every_field,
    is_valid_sheet_name,
    model_change_warning,
    next_field_order,
    resolve_sheet_for_column,
    template_required_for,
)
from flexport.widgets import ModelPickerWidget

# Re-exported: the rules moved to flexport.utils, where the Webix screens can
# reach them too, and the projects that import them from here keep working.
__all__ = [
    "INVALID_SHEET_CHARS",
    "MAX_SHEET_NAME_LENGTH",
    "is_valid_sheet_name",
    "ExportForm",
    "FieldExportForm",
    "SheetExportForm",
    "SheetExportInlineFormset",
    "InvoiceOrderInlineFormset",
]


class ExportForm(forms.ModelForm):
    """The export itself. The application is not asked: it comes with the model."""

    confirm_model_change = forms.BooleanField(
        label=_("Change the model anyway"),
        required=False,
        help_text=_("The columns already configured are kept, and the ones that no longer resolve are reported."),
    )

    class Meta:
        model = Export
        widgets = {"app_label": forms.HiddenInput()}
        fields = [
            "action_name",
            "active",
            "app_label",
            "csv_bom",
            "csv_date_format",
            "csv_datetime_format",
            "csv_decimal_separator",
            "csv_delimiter",
            "depth",
            "description",
            "exclude_models",
            "file_name",
            "file_type",
            "groups",
            "model",
            "permission",
            "style_column",
            "style_field",
            "template",
        ]

    def clean(self):
        cl_data = self.cleaned_data
        template = cl_data.get("template")
        if template_required_for(cl_data.get("file_type")) and template is None:
            raise forms.ValidationError(_("You must set the template when you choose one of HTML or PDF export types"))

        # the application is the one of the model: asking it twice only made room
        # for the two to disagree
        content_type = cl_data.get("model")
        if content_type is not None:
            cl_data["app_label"] = content_type.app_label

        self._check_model_change(cl_data)
        return cl_data

    def _check_model_change(self, cl_data) -> None:
        """Refuse a model change that would leave the configured columns pointing nowhere."""
        warning = model_change_warning(
            self.instance,
            has_changed="model" in self.changed_data,
            confirmed=bool(cl_data.get("confirm_model_change")),
        )
        if warning is not None:
            raise forms.ValidationError({"model": warning})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["app_label"].required = False
        self.fields["model"].widget = ModelPickerWidget(
            search_url=reverse("flexport_js_model_search"),
            saved=self.instance.model_id if self.instance is not None else None,
            choices=self.fields["model"].widget.choices,
        )
        # a format whose library is missing is not offered, and the one already
        # saved stays on the list even when its library is gone
        current = self.instance.file_type if self.instance is not None else None
        field = self.fields["file_type"]
        field.choices = available_choices(list(field.choices), keep=current)
        if current and not is_available(current):
            field.help_text = _("The library this format needs is missing here: the export cannot be produced.")


class FieldExportForm(forms.ModelForm):
    """
    One column of an export.

    The sheet and the order are not asked of anybody: the first is hidden while
    the export has one sheet, the second is hidden by grappelli, which sorts by
    dragging. Refusing a row because one of them is empty puts "this field is
    required" under a field nobody can see, so both are filled in here instead.
    """

    class Meta:
        model = FieldExport
        fields = [
            "sheet",
            "order",
            "model",
            "field",
            "field_header",
            "all_fields_exclude",
            "permission",
            "style_field",
            "style_column",
        ]

    def __init__(self, *args, export=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.export = export
        self.fields["sheet"].required = False
        self.fields["order"].required = False

    def clean(self):
        cl_data = super().clean()
        export = self.export or getattr(self.instance, "export", None)
        refused = header_refused_for_every_field(cl_data.get("field"), cl_data.get("field_header"))
        if refused is not None:
            self.add_error("field_header", refused)
        if cl_data.get("sheet") is None:
            sheet, error = resolve_sheet_for_column(export, None)
            if sheet is not None:
                cl_data["sheet"] = self.instance.sheet = sheet
            elif error is not None:
                self.add_error("sheet", error)
        if cl_data.get("order") is None:
            cl_data["order"] = self.instance.order = next_field_order(export)
        return cl_data


class SheetExportForm(forms.ModelForm):
    class Meta:
        model = SheetExport
        fields = ["export", "order", "sheet_name"]

    def clean_sheet_name(self):
        data = self.cleaned_data["sheet_name"]
        if not is_valid_sheet_name(data):
            raise forms.ValidationError(
                _("Sheet names are at most 31 characters long and cannot contain [ ] : \\ ? / * or quotes.")
            )
        return data


class SheetExportInlineFormset(forms.models.BaseInlineFormSet):
    """An export without a single sheet would produce an empty file."""

    def clean(self):
        if count_valid_sheet_forms(self.forms) < 1:
            raise forms.ValidationError(_("At least one sheet is required."))


# kept for the projects that import the old name
InvoiceOrderInlineFormset = SheetExportInlineFormset
