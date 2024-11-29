import xlwt
from django import forms
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _

from flexport.models import Export, SheetExport


class ExportForm(forms.ModelForm):
    class Meta:
        model = Export
        # fields = '__all__'
        widgets = {"app_label": forms.Select()}
        fields = [
            "action_name",
            "active",
            "app_label",
            "depth",
            "description",
            "exclude_models",
            "file_name",
            "file_type",
            "groups",
            "model",
            "style_column",
            "style_field",
            "style_model",
            "template",
        ]

    def clean(self):
        cl_data = self.cleaned_data
        file_type = cl_data.get("file_type")
        template = cl_data.get("template")
        if file_type in ["pdf", "html"] and template is None:
            raise forms.ValidationError(_("You must set the template when you choose one of HTML or PDF export types"))
        return cl_data

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["app_label"].widget.choices = [
            (i, i) for i in ContentType.objects.all().values_list("app_label", flat=True).order_by().distinct()
        ]


class SheetExportForm(forms.ModelForm):
    class Meta:
        model = SheetExport
        fields = ["export", "order", "sheet_name"]

    def clean_sheet_name(self):
        data = self.cleaned_data["sheet_name"]
        if not xlwt.Utils.valid_sheet_name(data):
            raise forms.ValidationError(_("Some characters are invalids. Ex.[]:\\?/*\x00 "))
        return data


class InvoiceOrderInlineFormset(forms.models.BaseInlineFormSet):
    def clean(self):
        # get forms that actually have valid data
        count = 0
        for form in self.forms:
            try:
                if form.cleaned_data:
                    count += 1
            except AttributeError:
                # annoyingly, if a subform is invalid Django explicity raises
                # an AttributeError for cleaned_data
                pass
        if count < 1:
            raise forms.ValidationError("You must have at least one order")
