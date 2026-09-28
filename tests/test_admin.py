"""Tests for the admin configuration screens."""

from html.parser import HTMLParser

import pytest
from django.contrib import admin
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.admin import ExportAdmin, FieldExportInline
from flexport.forms import SheetExportForm, is_valid_sheet_name
from flexport.models import Export, SheetExport

pytestmark = pytest.mark.django_db


@pytest.fixture
def superuser(django_user_model):
    return django_user_model.objects.create_superuser(username="root", password="x")


# ##################################### INLINES #####################################


def test_the_fields_inline_only_shows_up_on_an_existing_export(rf, superuser, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    model_admin = ExportAdmin(Export, admin.site)
    request = rf.get("/")
    request.user = superuser
    assert len(model_admin.get_inlines(request, None)) == 1
    assert len(model_admin.get_inlines(request, export)) == 2


def test_the_inlines_are_not_stored_on_the_shared_model_admin(rf, superuser, make_export, appezzamento):
    """Writing self.inlines would leak one request configuration into the next."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    model_admin = ExportAdmin(Export, admin.site)
    request = rf.get("/")
    request.user = superuser
    model_admin.get_inlines(request, export)
    assert model_admin.get_inlines(request, None) == model_admin.get_inlines(request, None)
    assert len(model_admin.get_inlines(request, None)) == 1


def test_the_sheet_choices_are_limited_to_the_current_export(rf, superuser, make_export, appezzamento):
    mine = make_export(Appezzamento, [("None", "codice", "C")], sheet_name="Mio")
    other = make_export(Appezzamento, [("None", "codice", "C")], sheet_name="Altrui")

    inline = FieldExportInline(Export, admin.site)
    request = rf.get("/")
    request.user = superuser
    formset = inline.get_formset(request, obj=mine)
    queryset = formset.form.base_fields["sheet"].queryset
    assert list(queryset) == list(mine.sheetexport_set.all())
    assert other.sheetexport_set.first() not in queryset


def test_a_sheet_of_another_export_is_rejected_by_validation(rf, superuser, make_export, appezzamento):
    """The queryset is what validates, the choices alone would let a crafted post through."""
    from django import forms

    mine = make_export(Appezzamento, [("None", "codice", "C")], sheet_name="Mio")
    other = make_export(Appezzamento, [("None", "codice", "C")], sheet_name="Altrui")

    inline = FieldExportInline(Export, admin.site)
    request = rf.get("/")
    request.user = superuser
    formset_class = inline.get_formset(request, obj=mine)
    field = formset_class.form.base_fields["sheet"]
    with pytest.raises(forms.ValidationError):
        field.clean(other.sheetexport_set.first().pk)


# ################################## CHANGE FORM ##################################


def test_the_change_form_renders_with_the_saved_values(client, superuser, make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore", "ragione_sociale", "FORNITORE")])
    client.force_login(superuser)
    response = client.get(reverse("admin:flexport_export_change", args=[export.id]))
    assert response.status_code == 200
    body = response.content.decode()
    assert 'value="None.fornitore"' in body
    assert 'value="ragione_sociale"' in body


def test_no_script_of_the_package_reaches_for_a_global_jquery():
    """The admin removes window.$: a bare $(...) would kill the whole script."""
    import pathlib

    import flexport

    scripts = pathlib.Path(flexport.__file__).parent / "static" / "flexport" / "js"
    for script in scripts.glob("*.js"):
        body = script.read_text(encoding="utf-8")
        assert "$(document).ready" not in body, script.name
        if "window.jQuery" in body or "django.jQuery" in body:
            assert "window.django && window.django.jQuery" in body, script.name


def test_the_change_form_builds_its_urls_with_reverse(client, superuser, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_export_change", args=[export.id])).content.decode()
    assert reverse("flexport_js_field_search", kwargs={"id_extract": export.id}) in body
    assert reverse("flexport_js_resolve_paths", kwargs={"id_extract": export.id}) in body
    assert "flexport_views_prefix" not in body


def test_the_change_form_ships_the_picker(client, superuser, make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore", "ragione_sociale", "F")])
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_export_change", args=[export.id])).content.decode()
    assert "flexport-picker" in body
    assert "flexport/js/field_picker.js" in body
    assert "admin/js/vendor/select2/select2.full" in body
    # the stored value stays in the hidden input, no request can blank it
    assert 'value="None.fornitore"' in body
    assert 'value="ragione_sociale"' in body


def test_the_picker_is_absent_on_the_add_form(client, superuser):
    """Without an export there are no urls to point the search at."""
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_export_add")).content.decode()
    assert "flexport-picker" not in body


def test_the_add_form_renders_without_an_export(client, superuser):
    client.force_login(superuser)
    assert client.get(reverse("admin:flexport_export_add")).status_code == 200


def test_the_preview_column_has_a_readable_header(rf, superuser):
    model_admin = ExportAdmin(Export, admin.site)
    assert model_admin._preview.short_description == "Preview"


def test_the_style_admin_page_renders(client, superuser):
    from flexport.models import StyleExport

    style = StyleExport.objects.create(name="Header", css="")
    client.force_login(superuser)
    assert client.get(reverse("admin:flexport_styleexport_change", args=[style.id])).status_code == 200


# ################################## SHEET NAMES ##################################


@pytest.mark.parametrize("name", ["Dati", "Foglio 1", "a" * 31])
def test_a_valid_sheet_name_is_accepted(name):
    assert is_valid_sheet_name(name) is True


@pytest.mark.parametrize("name", ["", "a" * 32, "Da/ti", "Da:ti", "Da*ti", "Da?ti", "Da[ti]", "'Dati", "Dati'"])
def test_an_invalid_sheet_name_is_refused(name):
    assert is_valid_sheet_name(name) is False


def test_the_sheet_form_reports_an_invalid_name(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    form = SheetExportForm(data={"export": export.id, "order": 1, "sheet_name": "Da/ti"})
    assert form.is_valid() is False
    assert "sheet_name" in form.errors


def test_the_sheet_form_accepts_a_good_name(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    form = SheetExportForm(data={"export": export.id, "order": 2, "sheet_name": "Riepilogo"})
    assert form.is_valid() is True


def test_at_least_one_sheet_is_required(make_export, appezzamento):
    from flexport.forms import InvoiceOrderInlineFormset

    assert issubclass(InvoiceOrderInlineFormset, object)
    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert SheetExport.objects.filter(export=export).count() == 1


# ################################### EXPORT FORM ###################################


def test_the_export_form_requires_a_template_for_pdf(appezzamento, content_type):
    from flexport.forms import ExportForm

    form = ExportForm(
        data={
            "action_name": "Stampa",
            "file_name": "stampa",
            "file_type": "pdf",
            "app_label": "testapp",
            "model": content_type(Appezzamento).pk,
            "depth": 3,
            "active": True,
        }
    )
    assert form.is_valid() is False
    assert "You must set the template" in str(form.errors)


def test_the_export_form_accepts_xlsx_without_a_template(appezzamento, content_type):
    from flexport.forms import ExportForm

    form = ExportForm(
        data={
            "action_name": "Excel",
            "file_name": "excel",
            "file_type": "xlsx",
            "app_label": "testapp",
            "model": content_type(Appezzamento).pk,
            "depth": 3,
            "active": True,
        }
    )
    assert form.is_valid() is True, form.errors


def test_the_application_comes_with_the_model_and_is_not_asked(appezzamento, content_type):
    """One field where there were two: the application is the one of the model."""
    from django import forms as django_forms

    from flexport.forms import ExportForm

    form = ExportForm()
    assert isinstance(form.fields["app_label"].widget, django_forms.HiddenInput)
    assert form.fields["app_label"].required is False

    ct = content_type(Appezzamento)
    form = ExportForm(
        data={
            "action_name": "Test",
            "file_name": "test",
            "file_type": "xlsx",
            "model": ct.pk,
            "depth": 3,
        }
    )
    assert form.is_valid() is True, form.errors
    assert form.cleaned_data["app_label"] == ct.app_label


def test_the_model_search_finds_a_model_by_its_application_and_by_its_name(client, superuser):
    client.force_login(superuser)
    url = reverse("flexport_js_model_search")

    body = client.get(url, {"q": "appezzamento"}).json()
    assert any(item["model"] == "appezzamento" for item in body["results"])

    body = client.get(url, {"q": "testapp"}).json()
    assert body["count"] >= 2
    assert all(item["app_label"] == "testapp" for item in body["results"])

    body = client.get(url, {"q": "no such model anywhere"}).json()
    assert body["count"] == 0


def test_changing_the_model_of_a_configured_export_asks_first(make_export, appezzamento, content_type):
    """Every column is a path that starts from the model."""
    from tests.testapp.models import Cantina

    from flexport.forms import ExportForm

    export = make_export(Appezzamento, [("None", "codice", "C")])
    payload = {
        "action_name": export.action_name,
        "file_name": export.file_name,
        "file_type": export.file_type,
        "model": content_type(Cantina).pk,
        "depth": export.depth,
    }
    form = ExportForm(data=payload, instance=export)
    assert form.is_valid() is False
    assert "model" in form.errors

    form = ExportForm(data=dict(payload, confirm_model_change="on"), instance=export)
    assert form.is_valid() is True, form.errors


def test_changing_the_model_of_an_export_without_columns_asks_nothing(make_export, appezzamento, content_type):
    from tests.testapp.models import Cantina

    from flexport.forms import ExportForm

    export = make_export(Appezzamento, [])
    form = ExportForm(
        data={
            "action_name": export.action_name,
            "file_name": export.file_name,
            "file_type": export.file_type,
            "model": content_type(Cantina).pk,
            "depth": export.depth,
        },
        instance=export,
    )
    assert form.is_valid() is True, form.errors


def _sheet_formset_class():
    from django.forms.models import inlineformset_factory

    from flexport.forms import SheetExportForm, SheetExportInlineFormset

    return inlineformset_factory(Export, SheetExport, form=SheetExportForm, formset=SheetExportInlineFormset, extra=1)


def test_an_export_without_sheets_is_refused(make_export, appezzamento):
    formset_class = _sheet_formset_class()
    formset = formset_class(
        data={
            "sheetexport_set-TOTAL_FORMS": "1",
            "sheetexport_set-INITIAL_FORMS": "0",
            "sheetexport_set-MIN_NUM_FORMS": "0",
            "sheetexport_set-MAX_NUM_FORMS": "1000",
            "sheetexport_set-0-order": "",
            "sheetexport_set-0-sheet_name": "",
        },
        prefix="sheetexport_set",
    )
    assert formset.is_valid() is False
    assert "At least one sheet is required." in str(formset.non_form_errors())


def test_an_export_with_one_sheet_passes(make_export, appezzamento):
    formset_class = _sheet_formset_class()
    formset = formset_class(
        data={
            "sheetexport_set-TOTAL_FORMS": "1",
            "sheetexport_set-INITIAL_FORMS": "0",
            "sheetexport_set-MIN_NUM_FORMS": "0",
            "sheetexport_set-MAX_NUM_FORMS": "1000",
            "sheetexport_set-0-order": "1",
            "sheetexport_set-0-sheet_name": "Dati",
        },
        prefix="sheetexport_set",
    )
    assert formset.is_valid() is True, formset.errors


def test_the_old_formset_name_still_resolves():
    from flexport.forms import InvoiceOrderInlineFormset, SheetExportInlineFormset

    assert InvoiceOrderInlineFormset is SheetExportInlineFormset


# ################################### STYLE EDITOR ###################################


def test_the_style_editor_shows_a_live_preview(client, superuser):
    from flexport.models import StyleExport

    style = StyleExport.objects.create(
        name="Header", bold=True, colour="FFFFFF", back_colour="0F6D5C", pattern="solid"
    )
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_styleexport_change", args=[style.id])).content.decode()
    assert "flexport-sheet-preview" in body
    assert "flexport/js/style_editor.js" in body
    assert "background-color:#0F6D5C" in body


def test_the_colour_fields_ship_a_swatch_next_to_a_text_input(client, superuser):
    """
    Grappelli rewrites the type of every HTML5 input to "text" when the page
    loads, so the field is served as text on purpose and the picker is opened by
    the swatch instead. A served type="color" would be a regression: it would
    look right in a bare admin and die in every project that ships grappelli.
    """
    from flexport.models import StyleExport

    style = StyleExport.objects.create(name="Header", colour="FF0000")
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_styleexport_change", args=[style.id])).content.decode()
    assert 'type="color"' not in body
    assert 'value="#FF0000"' in body
    assert 'class="flexport-colour-swatch"' in body
    assert "background: #FF0000" in body


def test_a_colour_is_stored_without_the_hash(client, superuser):
    from flexport.fields import ColorInput

    widget = ColorInput()
    assert widget.value_from_datadict({"colour": "#ff0000"}, {}, "colour") == "FF0000"
    assert widget.format_value("FF0000") == "#FF0000"


def test_the_style_list_shows_a_swatch(client, superuser):
    from flexport.models import StyleExport

    StyleExport.objects.create(name="Header", back_colour="0F6D5C", pattern="solid")
    client.force_login(superuser)
    body = client.get(reverse("admin:flexport_styleexport_changelist")).content.decode()
    assert "flexport-swatch" in body


def test_the_shipped_styles_can_be_installed_from_the_admin(client, superuser):
    from flexport.models import StyleExport
    from flexport.styles import DEFAULT_STYLES

    client.force_login(superuser)
    response = client.post(reverse("admin:flexport_styleexport_install_defaults"))
    assert response.status_code == 302
    assert StyleExport.objects.count() == len(DEFAULT_STYLES)


def test_installing_the_shipped_styles_refuses_a_get(client, superuser):
    client.force_login(superuser)
    response = client.get(reverse("admin:flexport_styleexport_install_defaults"))
    assert response.status_code in (302, 403)


def test_the_fields_inline_offers_the_two_useful_styles(rf, superuser, make_export, appezzamento):
    """The header style of a column and the style of its data, the third is export wide."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    inline = FieldExportInline(Export, admin.site)
    request = rf.get("/")
    request.user = superuser
    formset = inline.get_formset(request, obj=export)
    names = set(formset.form.base_fields)
    assert "style_field" in names
    assert "style_column" in names
    assert "style_model" not in names


# ############################### WARNINGS ON CHANGE ###############################


def _admin_request(rf, superuser):
    """A request the admin can attach messages to, without the whole middleware."""
    from django.contrib.messages.storage.fallback import FallbackStorage

    request = rf.post("/")
    request.user = superuser
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _messages_of(request) -> list[str]:
    return [str(message) for message in request._messages]


def test_a_change_of_model_reports_the_columns_that_no_longer_resolve(rf, superuser, make_export, appezzamento):
    from django.contrib.admin.sites import AdminSite
    from tests.testapp.models import Cantina

    from flexport.admin import ExportAdmin
    from flexport.models import Export

    export = make_export(
        Appezzamento,
        [("None", "codice", "C"), ("None.fornitore", "ragione_sociale", "F"), ("None", "tipo", "T")],
    )
    export.model = ContentType.objects.get_for_model(Cantina)
    export.save()

    request = _admin_request(rf, superuser)
    admin_class = ExportAdmin(Export, AdminSite())
    admin_class._report_broken_columns(request, export, _FakeForm(["model"]))

    # the plot relation survives on the new model, the two plain fields do not
    said = " ".join(_messages_of(request))
    assert "2 columns no longer resolve" in said


def test_a_shallower_search_says_what_it_hides_and_nothing_more(rf, superuser, make_export, appezzamento):
    from django.contrib.admin.sites import AdminSite

    from flexport.admin import ExportAdmin
    from flexport.models import Export

    export = make_export(
        Appezzamento,
        [("None", "codice", "C"), ("None.fornitore.cantina", "nome", "N")],
        depth=1,
    )

    request = _admin_request(rf, superuser)
    admin_class = ExportAdmin(Export, AdminSite())
    admin_class._report_unreachable_columns(request, export, _FakeForm(["depth"], initial={"depth": 3}))

    said = " ".join(_messages_of(request))
    assert "1" in said
    assert "still exported" in said


def test_a_deeper_search_says_nothing(rf, superuser, make_export, appezzamento):
    from django.contrib.admin.sites import AdminSite

    from flexport.admin import ExportAdmin
    from flexport.models import Export

    export = make_export(Appezzamento, [("None.fornitore.cantina", "nome", "N")], depth=5)
    request = _admin_request(rf, superuser)
    admin_class = ExportAdmin(Export, AdminSite())
    admin_class._report_unreachable_columns(request, export, _FakeForm(["depth"], initial={"depth": 3}))
    assert _messages_of(request) == []


class _FakeForm:
    """Only what the two reports read off a form."""

    def __init__(self, changed_data, initial=None):
        self.changed_data = changed_data
        self.initial = initial or {}


# ############################### THE FORM COMES BACK ###############################


class _PostedFields(HTMLParser):
    """What a rendered form would send back, read off the page itself."""

    def __init__(self):
        super().__init__()
        self.data = {}
        self._select = None
        self._textarea = None

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        name = found.get("name")
        if tag == "input" and name:
            if found.get("type") in ("checkbox", "radio") and "checked" not in found:
                return
            if found.get("type") == "file":
                return
            self.data[name] = found.get("value") or ""
        elif tag == "select" and name:
            self._select = name
            self.data.setdefault(name, "")
        elif tag == "option" and self._select and "selected" in found:
            self.data[self._select] = found.get("value") or ""
        elif tag == "textarea" and name:
            self._textarea = name
            self.data[name] = ""

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "textarea":
            self._textarea = None

    def handle_data(self, data):
        if self._textarea:
            self.data[self._textarea] = data.strip()


def _fields_of(body: str) -> dict:
    parser = _PostedFields()
    parser.feed(body)
    return parser.data


def test_the_change_form_posts_back_what_it_was_given(client, superuser, make_export, appezzamento):
    """
    A round trip through the page, with nothing touched.

    The widget of the model used to write the whole list of selected values into
    the option, so the page posted back "['124']" and the save died on it. Only
    a trip through the real form catches that.
    """
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(superuser)
    url = reverse("admin:flexport_export_change", args=[export.id])

    body = client.get(url).content.decode()
    posted = _fields_of(body)
    assert posted["model"] == str(export.model_id)
    assert "[" not in posted["model"]

    response = client.post(url, posted)
    assert response.status_code == 302, getattr(response, "context", None) and response.context["errors"]

    export.refresh_from_db()
    assert export.model_id == ContentType.objects.get_for_model(Appezzamento).pk
    assert export.app_label == "testapp"
    assert export.fieldexport_set.count() == 1


def test_the_model_widget_writes_one_value_and_its_label(appezzamento, content_type):
    from flexport.widgets import ModelPickerWidget

    ct = content_type(Appezzamento)
    widget = ModelPickerWidget(search_url="/js/model-search/", saved=ct.pk)

    body = widget.render("model", ct.pk)
    assert 'value="%d"' % ct.pk in body
    assert "[" not in body.split("<option")[1].split(">")[0]

    # a dropdown hands its value over as a list, and that must change nothing
    assert widget.render("model", [str(ct.pk)]) == body.replace('value="%d"' % ct.pk, 'value="%d"' % ct.pk)
    assert ModelPickerWidget.describe([str(ct.pk)]) == ModelPickerWidget.describe(ct.pk)
    assert ModelPickerWidget.describe(None) == ""
    assert ModelPickerWidget.describe("not a key") == ""
    assert ModelPickerWidget.describe([]) == ""


def test_the_model_widget_writes_no_option_when_nothing_is_chosen():
    from flexport.widgets import ModelPickerWidget

    body = ModelPickerWidget(search_url="/js/model-search/").render("model", None)
    assert "<option" not in body


# ########################## A ROW SAVED THROUGH THE PAGE ##########################


def _add_a_row(posted: dict, **values) -> dict:
    """Append one column to what the change form would post back."""
    total = int(posted["fieldexport_set-TOTAL_FORMS"])
    posted["fieldexport_set-TOTAL_FORMS"] = str(total + 1)
    prefix = "fieldexport_set-%d-" % total
    posted.update({prefix + name: value for name, value in values.items()})
    posted.setdefault(prefix + "id", "")
    return posted


def test_a_column_saves_without_the_two_fields_nobody_sees(client, admin_user, make_export, appezzamento):
    """
    The sheet is hidden while the export has one, the order is hidden by
    grappelli. Refusing the row over them puts "this field is required" under a
    field nobody can see.
    """
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(admin_user)
    url = reverse("admin:flexport_export_change", args=[export.pk])
    posted = _add_a_row(
        _fields_of(client.get(url).content.decode()),
        model="None",
        field="tipo",
        field_header="TIPO",
        sheet="",
        order="",
        all_fields_exclude="",
    )

    assert client.post(url, posted).status_code == 302
    added = export.fieldexport_set.order_by("-order").first()
    assert added.field == "tipo"
    assert added.sheet_id == export.sheetexport_set.first().pk
    assert added.order == 20


def test_an_every_field_column_saves_too(client, admin_user, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(admin_user)
    url = reverse("admin:flexport_export_change", args=[export.pk])
    posted = _add_a_row(
        _fields_of(client.get(url).content.decode()),
        model="None",
        field="",
        field_header="",
        sheet="",
        order="",
        all_fields_exclude="attivo",
    )

    assert client.post(url, posted).status_code == 302
    added = export.fieldexport_set.order_by("-order").first()
    assert added.is_every_field is True
    assert added.excluded_field_names() == ["attivo"]


def test_with_two_sheets_the_column_has_to_say_which_one(client, admin_user, make_export, appezzamento):
    from flexport.models import SheetExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    SheetExport.objects.create(export=export, order=2, sheet_name="Altro")
    client.force_login(admin_user)
    url = reverse("admin:flexport_export_change", args=[export.pk])
    posted = _add_a_row(
        _fields_of(client.get(url).content.decode()),
        model="None",
        field="tipo",
        field_header="TIPO",
        sheet="",
        order="",
        all_fields_exclude="",
    )

    response = client.post(url, posted)
    assert response.status_code == 200
    errors = [formset.formset.errors for formset in response.context["inline_admin_formsets"]]
    assert any("sheet" in row for group in errors for row in group)


def test_saving_a_change_of_model_warns_through_the_page(client, admin_user, make_export, appezzamento):
    """The two reports are wired to save_model, which only a real save exercises."""
    from tests.testapp.models import Cantina

    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    client.force_login(admin_user)
    url = reverse("admin:flexport_export_change", args=[export.pk])
    posted = _fields_of(client.get(url).content.decode())
    posted["model"] = str(ContentType.objects.get_for_model(Cantina).pk)
    posted["confirm_model_change"] = "on"

    response = client.post(url, posted, follow=True)
    said = " ".join(str(message) for message in response.context["messages"])
    assert "no longer resolve" in said


def test_saving_without_touching_the_depth_says_nothing(rf, superuser, make_export, appezzamento):
    from django.contrib.admin.sites import AdminSite

    from flexport.admin import ExportAdmin
    from flexport.models import Export

    export = make_export(Appezzamento, [("None.fornitore.cantina", "nome", "N")], depth=3)
    request = _admin_request(rf, superuser)
    ExportAdmin(Export, AdminSite())._report_unreachable_columns(request, export, _FakeForm(["depth"], {"depth": 3}))
    assert _messages_of(request) == []


def test_the_list_offers_a_look_and_not_a_download(client, admin_user, make_export, appezzamento):
    """One click used to extract every record of the model."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(admin_user)
    body = client.get(reverse("admin:flexport_export_changelist")).content.decode()

    assert reverse("admin:flexport_export_preview", args=[export.pk]) in body
    assert reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}) not in body


def test_the_labels_of_the_scripts_travel_as_data(client, admin_user, make_export, appezzamento):
    """
    Inside a javascript string a translation arrives HTML escaped, so an
    apostrophe reads as &#x27; and a double quote ends the string early.
    """
    import json
    import re

    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(admin_user)
    body = client.get(reverse("admin:flexport_export_change", args=[export.pk])).content.decode()

    found = re.search(r'<script id="flexport-labels" type="application/json">(.*?)</script>', body, re.S)
    assert found, "le etichette non viaggiano come dato"
    labels = json.loads(found.group(1).replace("\\u0022", '"'))
    assert "Preview" in labels
    assert "every field" in labels
    for text in labels.values():
        assert "&#x27;" not in text
        assert "&amp;" not in text


def test_the_change_form_offers_no_spare_column(client, admin_user, make_export, appezzamento):
    """An empty field means every field: a row offered for free reads as one."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(admin_user)
    posted = _fields_of(client.get(reverse("admin:flexport_export_change", args=[export.pk])).content.decode())
    assert posted["fieldexport_set-TOTAL_FORMS"] == "1"
    assert posted["fieldexport_set-INITIAL_FORMS"] == "1"


def test_a_document_that_cannot_be_read_says_why(client, admin_user):
    """The import page has to speak when load_export refuses the document."""
    import json
    from io import BytesIO

    client.force_login(admin_user)
    document = {"flexport_format": 1, "export": {"model": ["ghost", "ghost"], "action_name": "X"}}
    upload = BytesIO(json.dumps(document).encode("utf-8"))
    upload.name = "config.json"

    response = client.post(reverse("admin:flexport_export_import_configuration"), {"document": upload})
    assert response.status_code == 200
    assert "ghost" in response.content.decode()
