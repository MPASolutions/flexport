"""
The webix configuration screens, exercised where django-webix is installed.

The suite runs without django-webix too, and there this whole module is skipped:
flexport does not depend on it and the venv of a project that has no webix admin
never carries it. What is checked here is what the screens do, not how they are
written: an assertion on the shape of the source says nothing about the page a
browser is served.
"""

import json

import pytest

pytest.importorskip("django_webix", reason="the webix screens need django-webix")

from django.contrib.auth.models import Permission  # noqa: E402
from django.urls import reverse  # noqa: E402
from django_webix.contrib.admin import site  # noqa: E402
from tests.testapp.models import Appezzamento  # noqa: E402

from flexport.dwadmin import ExportAdmin, ExportTemplateAdmin, StyleExportAdmin  # noqa: E402
from flexport.dwadmin_forms import FieldExportWebixForm  # noqa: E402
from flexport.models import Export, ExportTemplate, FieldExport, StyleExport  # noqa: E402
from flexport.utils import PAIR_SEPARATOR  # noqa: E402


def _trova_elemento(blocchi, nome):
    """Cerca un elemento per nome dentro la struttura annidata dei fieldset."""
    if isinstance(blocchi, dict):
        if blocchi.get("name") == nome:
            return blocchi
        for valore in blocchi.values():
            trovato = _trova_elemento(valore, nome)
            if trovato is not None:
                return trovato
        return None
    if isinstance(blocchi, str):
        return None
    try:
        voci = iter(blocchi)
    except TypeError:
        return None
    for voce in voci:
        trovato = _trova_elemento(voce, nome)
        if trovato is not None:
            return trovato
    return None


def _request(user):
    """The only thing the permission methods read off a request is its user."""

    class _R:
        pass

    request = _R()
    request.user = user
    return request


# ################################ WHO IS ALLOWED IN ################################


@pytest.mark.django_db
def test_the_four_permissions_refuse_somebody_who_is_only_logged_in(django_user_model):
    user = django_user_model.objects.create_user(username="anna", password="x")
    admin = ExportAdmin(Export, site)
    request = _request(user)

    assert admin.has_view_permission(None, request) is False
    assert admin.has_add_permission(None, request) is False
    assert admin.has_change_permission(None, request) is False
    assert admin.has_delete_permission(None, request) is False


@pytest.mark.django_db
def test_the_four_permissions_let_a_superuser_through(django_user_model):
    user = django_user_model.objects.create_superuser(username="root", password="x", email="")
    request = _request(user)

    admins = (
        ExportAdmin(Export, site),
        StyleExportAdmin(StyleExport, site),
        ExportTemplateAdmin(ExportTemplate, site),
    )
    for admin in admins:
        assert admin.has_view_permission(None, request) is True
        assert admin.has_add_permission(None, request) is True
        assert admin.has_change_permission(None, request) is True
        assert admin.has_delete_permission(None, request) is True


@pytest.mark.django_db
def test_a_rule_written_by_the_project_is_honoured(django_user_model, monkeypatch):
    """A project hands the screens to somebody else by writing the rule on its user."""
    user = django_user_model.objects.create_user(username="bruno", password="x")
    monkeypatch.setattr(django_user_model, "can_manage_flexport", lambda self: True, raising=False)

    assert ExportAdmin(Export, site).has_change_permission(None, _request(user)) is True


@pytest.mark.django_db
def test_a_rule_written_by_the_project_can_also_refuse_a_superuser(django_user_model, monkeypatch):
    user = django_user_model.objects.create_superuser(username="root2", password="x", email="")
    monkeypatch.setattr(django_user_model, "can_manage_flexport", lambda self: False, raising=False)

    assert ExportAdmin(Export, site).has_view_permission(None, _request(user)) is False


def test_nobody_at_all_is_refused():
    assert ExportAdmin(Export, site).has_view_permission(None, _request(None)) is False


# ############################## A COLUMN IS TWO VALUES ##############################


@pytest.mark.django_db
def test_a_column_picked_from_the_search_is_saved_split_in_two(make_export):
    """
    The picker holds one value and a column is two.

    Saving the joined value in ``model`` would leave ``field`` empty, and an empty
    field means "export every attribute of this model": a broken configuration that
    looks exactly like a deliberate one.
    """
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    joined = "cantina" + PAIR_SEPARATOR + "nome" + PAIR_SEPARATOR + "field"

    form = FieldExportWebixForm(
        data={"model": joined, "field_header": "Cantina", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid(), form.errors
    saved = form.save(commit=False)
    saved.export = export
    saved.save()
    assert saved.model == "cantina"
    assert saved.field == "nome"


@pytest.mark.django_db
def test_a_bare_path_still_means_every_attribute_of_that_model(make_export):
    """
    The old configurations hold a path and no attribute, and keep working.

    No heading either: such a column takes one per attribute of the model, and a
    heading typed here is refused rather than saved and never read.
    """
    export = make_export(Appezzamento, [("", "nome", "Nome")])

    form = FieldExportWebixForm(
        data={"model": "cantina", "field_header": "", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["model"] == "cantina"
    assert not form.cleaned_data.get("field")


@pytest.mark.django_db
def test_the_sheet_is_filled_in_because_nobody_is_asked_for_it(make_export):
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    sheet = export.sheetexport_set.first()

    form = FieldExportWebixForm(
        data={"model": "" + PAIR_SEPARATOR + "nome", "field_header": "Nome", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["sheet"] == sheet


@pytest.mark.django_db
def test_the_order_is_filled_in_and_leaves_room_between_two_columns(make_export):
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    first = export.fieldexport_set.order_by("order").first()

    form = FieldExportWebixForm(
        data={"model": "" + PAIR_SEPARATOR + "superficie", "field_header": "Sup", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["order"] > first.order


@pytest.mark.django_db
def test_the_saved_column_comes_back_with_the_identifier_the_search_would_hand_over(make_export):
    """
    A combo fed from a url shows nothing until somebody searches.

    Without this the column already configured would read as empty on a page that
    has asked nothing yet, and the identifier has to be the very one the search
    returns or the combo lists its own value twice.
    """
    export = make_export(Appezzamento, [("cantina", "nome", "Cantina")])
    column = export.fieldexport_set.order_by("order").first()

    option = FieldExportWebixForm(instance=column, export=export).path_option()

    assert len(option) == 1
    assert option[0]["id"].startswith("cantina" + PAIR_SEPARATOR + "nome")
    assert option[0]["value"]


@pytest.mark.django_db
def test_a_column_that_no_longer_resolves_says_so_instead_of_going_blank(make_export):
    """Blanking it would hide the very thing that has to be fixed."""
    export = make_export(Appezzamento, [("cantina", "nome", "Cantina")])
    column = export.fieldexport_set.order_by("order").first()
    FieldExport.objects.filter(pk=column.pk).update(field="campo_sparito")
    column.refresh_from_db()

    option = FieldExportWebixForm(instance=column, export=export).path_option()

    assert len(option) == 1
    assert "campo_sparito" in option[0]["id"]
    assert option[0]["value"] != "campo_sparito"


# ################################# THE EXTRA SCREENS #################################


@pytest.mark.django_db
def test_the_three_models_are_on_the_site_with_their_own_screens():
    registered = {key[0] for key in site._registry}

    assert {Export, StyleExport, ExportTemplate} <= registered
    assert reverse("%s:flexport.export.list" % site.urls_namespace)
    assert reverse("%s:flexport.export.list.import" % site.urls_namespace)
    assert reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": 1})


@pytest.mark.django_db
def test_the_preview_refuses_somebody_who_cannot_configure(client, django_user_model, make_export):
    """
    A view added with get_urls never passes through the wrapper the site puts
    around its own urls, so without its own check this page hands the contents of
    any table to anybody logged in.
    """
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    # She may read what the export reads: the only thing that can refuse her here
    # is the check on configuring, and taking it away has to turn this test red.
    user = django_user_model.objects.create_user(username="carla", password="x")
    user.user_permissions.add(Permission.objects.get(codename="view_appezzamento"))
    client.login(username="carla", password="x")

    response = client.get(
        reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": export.pk})
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_the_preview_refuses_who_may_configure_but_not_read_the_exported_model(
    client, django_user_model, monkeypatch, make_export
):
    """Reading the configuration of an export says nothing about the right to read
    what it exports: the page shows records of another model entirely."""
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    django_user_model.objects.create_user(username="dario", password="x")
    monkeypatch.setattr(django_user_model, "can_manage_flexport", lambda self: True, raising=False)
    client.login(username="dario", password="x")

    response = client.get(
        reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": export.pk})
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_the_preview_serves_the_first_rows_to_who_may_read_them(client, django_user_model, monkeypatch, make_export):
    export = make_export(Appezzamento, [("", "nome", "Nome")])
    user = django_user_model.objects.create_user(username="elena", password="x")
    user.user_permissions.add(Permission.objects.get(codename="view_appezzamento"))
    monkeypatch.setattr(django_user_model, "can_manage_flexport", lambda self: True, raising=False)
    client.login(username="elena", password="x")

    response = client.get(
        reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": export.pk})
    )

    assert response.status_code == 200


@pytest.mark.django_db
def test_the_preview_answers_404_for_an_export_that_is_not_there(client, django_user_model):
    django_user_model.objects.create_superuser(username="root3", password="x", email="")
    client.login(username="root3", password="x")

    response = client.get(
        reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": 999999})
    )

    assert response.status_code == 404


@pytest.mark.django_db
def test_the_import_screen_refuses_somebody_who_cannot_configure(client, django_user_model):
    django_user_model.objects.create_user(username="fabio", password="x")
    client.login(username="fabio", password="x")

    response = client.get(reverse("%s:flexport.export.list.import" % site.urls_namespace))

    assert response.status_code == 403


@pytest.mark.django_db
def test_the_import_screen_opens_for_a_manager(client, django_user_model):
    django_user_model.objects.create_superuser(username="root4", password="x", email="")
    client.login(username="root4", password="x")

    response = client.get(reverse("%s:flexport.export.list.import" % site.urls_namespace))

    assert response.status_code == 200


@pytest.mark.django_db
def test_the_import_without_a_file_says_which_one_is_missing(client, django_user_model):
    django_user_model.objects.create_superuser(username="root5", password="x", email="")
    client.login(username="root5", password="x")

    response = client.post(reverse("%s:flexport.export.list.import" % site.urls_namespace), {})

    assert response.status_code == 400
    assert json.loads(response.content)["status"] is False


@pytest.mark.django_db
def test_a_file_that_is_not_a_configuration_is_an_answer_and_never_a_crash(client, django_user_model, tmp_path):
    """It was picked in a browser: nothing about it can be trusted."""
    django_user_model.objects.create_superuser(username="root6", password="x", email="")
    client.login(username="root6", password="x")
    document = tmp_path / "non-una-configurazione.json"
    document.write_bytes(b"\x00\x01 not json at all")

    with document.open("rb") as handle:
        response = client.post(reverse("%s:flexport.export.list.import" % site.urls_namespace), {"document": handle})

    assert response.status_code == 400
    payload = json.loads(response.content)
    assert payload["status"] is False
    assert payload["errors"]


@pytest.mark.django_db
def test_a_dry_run_reports_what_would_change_and_writes_nothing(client, django_user_model, tmp_path, make_export):
    from flexport.config_io import dump_export

    export = make_export(Appezzamento, [("", "nome", "Nome")])
    django_user_model.objects.create_superuser(username="root7", password="x", email="")
    client.login(username="root7", password="x")
    document = tmp_path / "configurazione.json"
    document.write_text(json.dumps(dump_export(export), default=str), encoding="utf-8")
    before = Export.objects.count()

    with document.open("rb") as handle:
        response = client.post(
            reverse("%s:flexport.export.list.import" % site.urls_namespace),
            {"document": handle, "dry_run": "1"},
        )

    assert response.status_code == 200
    assert json.loads(response.content)["status"] is True
    assert Export.objects.count() == before


@pytest.mark.django_db
def test_il_foglio_sparisce_dalla_riga_quando_ce_ne_e_uno_solo(make_export):
    """
    Un selettore con una sola voce fa una domanda che ha una risposta sola.

    La schermata Django nasconde quella cella per la stessa ragione. Nascosto non
    e' assente: il valore continua a viaggiare e il clean lo riempie comunque.
    """
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    column = export.fieldexport_set.first()

    form = FieldExportWebixForm(instance=column, export=export)
    # letto dal risultato e non da get_elements, che essendo una proprieta'
    # ricostruisce un dizionario nuovo a ogni lettura e perde le modifiche
    elemento = _trova_elemento(form.get_fieldsets(), form.add_prefix("sheet"))

    assert elemento is not None
    assert elemento.get("hidden") is True


@pytest.mark.django_db
def test_con_due_fogli_il_selettore_resta_in_vista(make_export):
    from flexport.models import SheetExport

    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    SheetExport.objects.create(export=export, order=2, sheet_name="Secondo")
    column = export.fieldexport_set.first()

    form = FieldExportWebixForm(instance=column, export=export)
    elemento = _trova_elemento(form.get_fieldsets(), form.add_prefix("sheet"))

    assert elemento is not None
    assert elemento.get("hidden") is not True
