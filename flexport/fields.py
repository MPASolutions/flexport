from django import forms
from django.db import models


class ColorInput(forms.TextInput):
    """
    A colour field: a plain text input plus a swatch that opens the browser picker.

    The input stays a text one on purpose. Grappelli rewrites the type of every
    HTML5 input to "text" on page load (cleanInputTypes, "because of browser
    inconsistencies"), so a native type="color" never survives in a project that
    ships it. The swatch next to the field is built by the script at click time
    and lives outside the form, where nothing rewrites it.

    Excel wants the digits without a leading hash and the input element wants
    one, so the conversion happens here and nowhere else.
    """

    template_name = "flexport/widgets/colour.html"

    class Media:
        css = {"screen": ("flexport/css/flexport_admin.css",)}
        js = ("flexport/js/colour_input.js",)

    def format_value(self, value):
        if not value:
            return "#000000"
        value = str(value).strip()
        return value if value.startswith("#") else "#" + value

    def value_from_datadict(self, data, files, name):
        value = super().value_from_datadict(data, files, name)
        return value.lstrip("#").upper() if value else value

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["swatch"] = self.format_value(value)
        return context


class ColorLiteField(models.CharField):
    """A colour stored as a six digit hexadecimal string, without the leading hash."""

    def __init__(self, *args, **kwargs):
        kwargs["max_length"] = 10
        super().__init__(*args, **kwargs)

    def formfield(self, **kwargs):
        kwargs.setdefault("widget", ColorInput)
        return super().formfield(**kwargs)
