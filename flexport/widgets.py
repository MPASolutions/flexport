"""Form widgets for the export configuration screens."""

from django import forms
from django.conf import settings
from django.utils.translation import get_language

SELECT2_LANGUAGES = {
    "ca",
    "de",
    "el",
    "en",
    "es",
    "fr",
    "it",
    "pt",
}


def select2_language() -> str:
    """The select2 translation to load, falling back to English."""
    language = (get_language() or settings.LANGUAGE_CODE or "en").split("-")[0]
    return language if language in SELECT2_LANGUAGES else "en"


class ModelPickerWidget(forms.Select):
    """
    The model an export starts from, application included, in one search box.

    The application used to be a dropdown of its own, and the model a second one
    filled by an ajax call that depended on it. They always said the same thing:
    on the whole corpus not one export had an application that differed from the
    one of its model. So there is one field now, and the application it names is
    written on the export by the form.
    """

    template_name = "flexport/widgets/model_picker.html"

    @property
    def media(self):
        extra = "" if settings.DEBUG else ".min"
        return forms.Media(
            js=(
                "admin/js/vendor/jquery/jquery%s.js" % extra,
                "admin/js/vendor/select2/select2.full%s.js" % extra,
                "admin/js/vendor/select2/i18n/%s.js" % select2_language(),
                "admin/js/jquery.init.js",
                "flexport/js/model_picker.js",
            ),
            css={
                "screen": (
                    "admin/css/vendor/select2/select2%s.css" % extra,
                    "flexport/css/flexport_admin.css",
                )
            },
        )

    def __init__(self, search_url: str = "", saved=None, attrs=None, choices=()):
        self.search_url = search_url
        # what the export was saved with, which is not what the page carries when
        # the form comes back with an error on the very field that changed
        self.saved = saved
        super().__init__(attrs=attrs, choices=choices)

    def get_context(self, name, value, attrs):
        value = self.single(value)
        context = super().get_context(name, value, attrs)
        context["widget"]["search_url"] = self.search_url
        context["widget"]["saved"] = self.saved or ""
        # a dropdown reports its value as a list of the selected ones, and the
        # template writes one option: printing the list put "['124']" in the
        # markup, and the form posted that string back
        context["widget"]["selected"] = "" if value in (None, "") else str(value)
        context["widget"]["current"] = self.describe(value)
        return context

    @staticmethod
    def single(value):
        """One value out of what a dropdown may hand over as a list."""
        if isinstance(value, (list, tuple)):
            return value[0] if value else None
        return value

    @classmethod
    def describe(cls, value) -> str:
        """The label of the value already saved, written before any request goes out."""
        value = cls.single(value)
        if not value:
            return ""
        from django.contrib.contenttypes.models import ContentType

        try:
            content_type = ContentType.objects.filter(pk=value).first()
        except (TypeError, ValueError):  # anything that is not a key describes nothing
            return ""
        if content_type is None:
            return ""
        model = content_type.model_class()
        label = str(model._meta.verbose_name) if model is not None else content_type.model
        return "%s / %s" % (content_type.app_label, label)


class FieldPathWidget(forms.TextInput):
    """
    The dotted path of a field, chosen through a searchable dropdown.

    The stored value lives in a hidden input that the script never replaces, so a
    slow or failing search cannot blank the column when the form is saved. The
    dropdown next to it is not part of the form: it carries no name and is only
    the way to pick a new value.

    The assets are the ones django.contrib.admin already ships, in the order the
    admin itself uses: select2 has to attach to the global jQuery before
    jquery.init.js moves it into django.jQuery.
    """

    template_name = "flexport/widgets/field_path.html"

    @property
    def media(self):
        extra = "" if settings.DEBUG else ".min"
        return forms.Media(
            js=(
                "admin/js/vendor/jquery/jquery%s.js" % extra,
                "admin/js/vendor/select2/select2.full%s.js" % extra,
                "admin/js/vendor/select2/i18n/%s.js" % select2_language(),
                "admin/js/jquery.init.js",
                "flexport/js/field_picker.js",
            ),
            css={
                "screen": (
                    "admin/css/vendor/select2/select2%s.css" % extra,
                    "flexport/css/flexport_admin.css",
                )
            },
        )

    def __init__(self, search_url: str = "", resolve_url: str = "", attrs=None):
        self.search_url = search_url
        self.resolve_url = resolve_url
        super().__init__(attrs=attrs)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["type"] = "hidden"
        context["widget"]["search_url"] = self.search_url
        context["widget"]["resolve_url"] = self.resolve_url
        return context
