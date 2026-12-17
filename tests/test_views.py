"""Tests for the JSON helpers, the extraction entry point and the admin wiring."""

import pytest
from django.contrib.auth.models import Group
from django.http import Http404
from django.urls import reverse
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff(django_user_model):
    """Staff who configures exports: the endpoints below serve those screens."""
    from django.contrib.auth.models import Permission

    user = django_user_model.objects.create_user(username="staff", password="x", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="change_export"))
    return user


@pytest.fixture
def staff_without_exports(django_user_model):
    """Staff with no business with exports, who must not read the shape of the database."""
    return django_user_model.objects.create_user(username="altro", password="x", is_staff=True)


@pytest.fixture
def plain(django_user_model):
    return django_user_model.objects.create_user(username="mario", password="x")


@pytest.fixture
def reader(django_user_model):
    """Somebody allowed to read the model an export writes out, and nothing else."""
    from django.contrib.auth.models import Permission

    user = django_user_model.objects.create_user(username="lucia", password="x")
    user.user_permissions.add(Permission.objects.get(codename="view_appezzamento"))
    return user


# ################################## JSON HELPERS ##################################


def test_js_models_lists_the_models_of_an_application(client, staff):
    client.force_login(staff)
    response = client.get(reverse("flexport_js_models"), {"app": "testapp"})
    assert response.status_code == 200
    # ContentType.name is the verbose name of the model, not its lowercase label
    names = {item["model_name"] for item in response.json()["models"]}
    assert "Plot" in names
    assert "fornitore" in names


def test_js_models_without_parameters_is_not_found(client, staff):
    client.force_login(staff)
    assert client.get(reverse("flexport_js_models")).status_code == 404


def test_js_related_models_walks_the_relations(client, staff, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(staff)
    response = client.get(reverse("flexport_js_related_models", kwargs={"id_extract": export.id}))
    values = {item["value"] for item in response.json()["models"]}
    assert "None" in values
    assert "None.fornitore" in values
    assert "None.fornitore.cantina" in values


def test_js_related_models_does_not_repeat_a_path(client, staff, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(staff)
    values = [
        item["value"]
        for item in client.get(reverse("flexport_js_related_models", kwargs={"id_extract": export.id})).json()[
            "models"
        ]
    ]
    assert len(values) == len(set(values))


def test_js_attributes_lists_the_fields_of_the_reached_model(client, staff, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(staff)
    response = client.get(
        reverse("flexport_js_attributes", kwargs={"id_extract": export.id, "follow": "None.fornitore"})
    )
    values = {item["value"] for item in response.json()["fields"]}
    assert "ragione_sociale" in values
    assert "cantina" not in values


def test_js_attributes_on_the_base_model(client, staff, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(staff)
    response = client.get(reverse("flexport_js_attributes", kwargs={"id_extract": export.id, "follow": "None"}))
    values = {item["value"] for item in response.json()["fields"]}
    assert {"codice", "etichetta", "get_tipo_display"} <= values


def test_the_json_helpers_are_closed_to_non_staff_users(client, plain, make_export, appezzamento):
    """They expose the whole schema of the project, so login alone is not enough."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(plain)
    for url in [
        reverse("flexport_js_models"),
        reverse("flexport_js_related_models", kwargs={"id_extract": export.id}),
        reverse("flexport_js_attributes", kwargs={"id_extract": export.id, "follow": "None"}),
    ]:
        response = client.get(url)
        assert response.status_code in (302, 403), url


# #################################### EXTRACTION ####################################


def test_create_extraction_returns_a_downloadable_file(client, reader, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_name="dati")
    client.force_login(reader)
    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id}))
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="dati.xlsx"'
    assert int(response["Content-Length"]) > 0


@pytest.fixture
def table_template():
    from flexport.models import ExportTemplate

    template = ExportTemplate.objects.create(name="table")
    template.template.name = "flexport_test_table.html"
    template.save()
    return template


def test_create_extraction_serves_the_html_page(client, reader, make_export, appezzamento, table_template):
    export = make_export(
        Appezzamento, [("None", "codice", "CODICE")], file_type="html", template=table_template, file_name="dati"
    )
    client.force_login(reader)
    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id}))
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="dati.html"'
    assert appezzamento.codice in response.content.decode("utf-8")


def test_create_extraction_serves_the_pdf_file(client, reader, make_export, appezzamento, table_template):
    pytest.importorskip("weasyprint")
    export = make_export(
        Appezzamento, [("None", "codice", "CODICE")], file_type="pdf", template=table_template, file_name="dati"
    )
    client.force_login(reader)
    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id}))
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="dati.pdf"'
    assert response.content.startswith(b"%PDF")
    assert int(response["Content-Length"]) == len(response.content)


def test_create_extraction_refuses_who_may_not_read_the_model(client, plain, make_export, appezzamento):
    """A url carries no selection, so it asks for the whole table: that has a price."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(plain)
    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id}))
    assert response.status_code == 403


def test_create_extraction_needs_a_login(client, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id}))
    assert response.status_code == 302


def test_create_extraction_refuses_a_disabled_export(client, plain, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")], active=False)
    client.force_login(plain)
    assert client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id})).status_code == 404


def test_create_extraction_refuses_a_group_the_user_is_not_in(client, plain, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.groups.add(Group.objects.create(name="Cantina"))
    client.force_login(plain)
    assert client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.id})).status_code == 404


def test_an_empty_selection_does_not_export_the_whole_table(rf, plain, make_export, appezzamento):
    """
    Regression: `if not qs` treated an empty selection as "no selection" and
    handed over every record of the table.
    """
    from flexport.views import create_extraction

    export = make_export(Appezzamento, [("None", "codice", "C")])
    request = rf.get("/")
    request.user = plain
    with pytest.raises(Http404):
        create_extraction(request, export.id, qs=Appezzamento.objects.none())


def test_an_empty_selection_can_still_opt_into_the_old_behaviour(rf, reader, make_export, appezzamento, settings):
    from flexport.views import create_extraction

    settings.FLEXPORT_EMPTY_QUERYSET_EXPORTS_ALL = True
    export = make_export(Appezzamento, [("None", "codice", "C")])
    request = rf.get("/")
    request.user = reader
    response = create_extraction(request, export.id, qs=Appezzamento.objects.none())
    assert response.status_code == 200


def test_create_extraction_accepts_a_plain_list(rf, plain, make_export, appezzamento):
    from flexport.views import create_extraction

    export = make_export(Appezzamento, [("None", "codice", "C")])
    request = rf.get("/")
    request.user = plain
    response = create_extraction(request, export.id, qs=[appezzamento])
    assert response.status_code == 200


# ################################## ADMIN ACTIONS ##################################


def test_the_export_actions_are_injected_in_the_admin(rf, make_export, appezzamento, django_user_model):
    from flexport.add_export_actions import export_actions_for_model

    export = make_export(Appezzamento, [("None", "codice", "C")], action_name="Scarica tutto")
    request = rf.get("/")
    request.user = django_user_model.objects.create_superuser(username="root", password="x")
    actions = export_actions_for_model(Appezzamento, request)
    assert [action.short_description for action in actions] == ["Scarica tutto"]
    assert actions[0].__name__ == "EXP_action_%s" % export.id


def test_a_disabled_export_gets_no_action(rf, make_export, appezzamento, django_user_model):
    from flexport.add_export_actions import export_actions_for_model

    make_export(Appezzamento, [("None", "codice", "C")], active=False)
    request = rf.get("/")
    request.user = django_user_model.objects.create_superuser(username="root", password="x")
    assert export_actions_for_model(Appezzamento, request) == []


# ################################### FIELD SEARCH ###################################


@pytest.fixture
def export(make_export, appezzamento):
    return make_export(Appezzamento, [("None", "codice", "CODICE")])


def test_field_search_finds_a_nested_field(client, staff, export):
    client.force_login(staff)
    response = client.get(reverse("flexport_js_field_search", kwargs={"id_extract": export.id}), {"q": "nome"})
    assert response.status_code == 200
    pairs = [(item["model"], item["field"]) for item in response.json()["results"]]
    assert ("None.fornitore.cantina", "nome") in pairs


def test_field_search_reports_the_produced_columns(client, staff, export):
    client.force_login(staff)
    data = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}), {"q": "trattamenti"}
    ).json()
    leaf = [item for item in data["results"] if item["field"] == "trattamenti"][0]
    assert leaf["columns"] == 2
    assert leaf["keys"] == ["data", "prodotto"]


def test_field_search_honours_the_limit(client, staff, export):
    client.force_login(staff)
    data = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}), {"q": "", "limit": "3"}
    ).json()
    assert len(data["results"]) == 3
    assert data["truncated"] is True


def test_field_search_cannot_go_deeper_than_the_export(client, staff, export):
    export.depth = 1
    export.save()
    client.force_login(staff)
    data = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}),
        {"q": "nome", "depth": "9", "limit": "100"},
    ).json()
    pairs = [(item["model"], item["field"]) for item in data["results"]]
    assert ("None.fornitore.cantina", "nome") not in pairs


def test_field_search_starts_from_a_given_path(client, staff, export):
    client.force_login(staff)
    data = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}),
        {"path": "None.fornitore", "limit": "100"},
    ).json()
    pairs = [(item["model"], item["field"]) for item in data["results"]]
    assert ("None.fornitore", "ragione_sociale") in pairs
    assert all(item["model"].startswith("None.fornitore") for item in data["results"])


def test_field_search_is_closed_to_non_staff(client, plain, export):
    client.force_login(plain)
    response = client.get(reverse("flexport_js_field_search", kwargs={"id_extract": export.id}))
    assert response.status_code in (302, 403)


def test_the_search_walks_one_level_below_a_path(client, staff, export):
    """Browsing a path with no term is the search itself, at depth one."""
    client.force_login(staff)
    data = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}),
        {"path": "None.fornitore", "q": ""},
    ).json()
    assert data["path_label"].endswith("Supplier")
    fields = {item["field"] for item in data["results"]}
    assert "ragione_sociale" in fields
    assert all(item["model"] == "None.fornitore" for item in data["results"])

    # one step deeper the relations of that path show up, with absolute paths
    deeper = client.get(
        reverse("flexport_js_field_search", kwargs={"id_extract": export.id}),
        {"path": "None.fornitore", "q": "", "depth": 2},
    ).json()
    assert any(item["model"] == "None.fornitore.cantina" for item in deeper["results"])


def test_resolve_paths_describes_every_pair_in_one_call(client, staff, export):
    import json as jsonlib

    client.force_login(staff)
    response = client.post(
        reverse("flexport_js_resolve_paths", kwargs={"id_extract": export.id}),
        data=jsonlib.dumps(
            {
                "pairs": [
                    {"model": "None", "field": "codice"},
                    {"model": "None.fornitore", "field": ""},
                    {"model": "None", "field": "inesistente"},
                ]
            }
        ),
        content_type="application/json",
    )
    results = response.json()["results"]
    assert [item["ok"] for item in results] == [True, True, False]
    assert results[1]["columns"] > 1
    assert "unknown attribute" in results[2]["error"]


def test_resolve_paths_refuses_a_malformed_body(client, staff, export):
    client.force_login(staff)
    response = client.post(
        reverse("flexport_js_resolve_paths", kwargs={"id_extract": export.id}),
        data="non json",
        content_type="application/json",
    )
    assert response.status_code == 400
