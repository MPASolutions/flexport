"""
Tests for the configuration to structure to rows pipeline.

These lock down the shape of what the extractor produces: which columns exist,
in which order, and how many rows a single record turns into.
"""

import pytest
from tests.testapp.models import Appezzamento, Fornitore

from flexport.utils_extractor import (
    build_django_paths_models,
    build_nested_data,
    build_nested_structure,
    get_flat_fields,
)


def _paths(rows):
    """Turn (model, field, header) tuples into the dict shape the builders expect."""
    return [
        {
            "model": model,
            "field": field,
            "order": (index + 1) * 10,
            "field_header": header,
            "style_column_id": None,
            "style_field_id": None,
            "style_model_id": None,
        }
        for index, (model, field, header) in enumerate(rows)
    ]


# ################################### STRUCTURE ###################################


def test_build_nested_structure_puts_base_fields_under_the_none_key():
    structure = build_nested_structure(Appezzamento, _paths([("None", "codice", "Codice")]))
    root = structure["children"]["None"]
    assert [field["name"] for field in root["fields"]] == ["codice"]
    assert root["model"] is Appezzamento


def test_build_nested_structure_nests_a_relation_path():
    structure = build_nested_structure(Appezzamento, _paths([("None.fornitore.cantina", "nome", "")]))
    cantina = structure["children"]["None"]["children"]["fornitore"]["children"]["cantina"]
    assert [field["name"] for field in cantina["fields"]] == ["nome"]


def test_build_nested_structure_expands_an_empty_field_into_every_concrete_field():
    structure = build_nested_structure(Appezzamento, _paths([("None.fornitore", "", "")]))
    fornitore = structure["children"]["None"]["children"]["fornitore"]
    names = [field["name"] for field in fornitore["fields"]]
    assert names == [field.attname for field in Fornitore._meta.fields]
    assert "cantina_id" in names


def test_build_nested_structure_lets_every_expanded_field_name_itself():
    """
    A configured header is ignored in the every field mode: repeating it would
    produce HEADER A, HEADER B and so on, which names nothing.
    """
    structure = build_nested_structure(Appezzamento, _paths([("None.fornitore", "", "ANAGRAFICA")]))
    fornitore = structure["children"]["None"]["children"]["fornitore"]
    assert {field["header"] for field in fornitore["fields"]} == {None}


def test_build_nested_structure_honours_the_exclusion_list():
    rows = _paths([("None.fornitore", "", "")])
    rows[0]["all_fields_exclude"] = "id"
    structure = build_nested_structure(Appezzamento, rows)
    fornitore = structure["children"]["None"]["children"]["fornitore"]
    assert "id" not in [field["name"] for field in fornitore["fields"]]


def test_build_nested_structure_replaces_the_header_with_the_keys_attribute():
    structure = build_nested_structure(Appezzamento, _paths([("None", "geo_xy", "IGNORATA")]))
    field = structure["children"]["None"]["fields"][0]
    assert field["header"] == ["x", "y"]


def test_build_nested_structure_keeps_the_configured_order():
    structure = build_nested_structure(Appezzamento, _paths([("None", "codice", "A"), ("None", "tipo", "B")]))
    fields = structure["children"]["None"]["fields"]
    assert [field["order"] for field in fields] == [10, 20]


# ################################# DJANGO PATHS #################################


def test_build_django_paths_models_translates_the_dotted_path():
    assert build_django_paths_models(Appezzamento, _paths([("None.fornitore.cantina", "nome", "")])) == [
        "fornitore__cantina"
    ]


def test_build_django_paths_models_ignores_the_base_model():
    assert build_django_paths_models(Appezzamento, _paths([("None", "codice", "")])) == []


def test_build_django_paths_models_deduplicates():
    rows = _paths([("None.fornitore", "ragione_sociale", ""), ("None.fornitore", "id", "")])
    assert build_django_paths_models(Appezzamento, rows) == ["fornitore"]


def test_build_django_paths_models_uses_the_accessor_of_a_reverse_relation():
    assert build_django_paths_models(Appezzamento, _paths([("None.trattamenti_rel", "prodotto", "")])) == [
        "trattamenti_rel"
    ]


# ################################## FLAT ROWS ##################################


@pytest.mark.django_db
def test_one_record_with_scalar_fields_makes_one_row(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "codice", "Codice"), ("None", "tipo", "Tipo")]))[
        "children"
    ]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows) == 1
    assert [cell["value"] for cell in rows[0]] == ["AP-2025", "A"]


@pytest.mark.django_db
def test_a_dict_property_with_keys_becomes_two_columns(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "geo_xy", "")]))["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows) == 1
    assert [cell["header"] for cell in rows[0]] == ["X", "Y"]
    assert [cell["value"] for cell in rows[0]] == [11.5, 46.5]


@pytest.mark.django_db
def test_a_dict_property_without_keys_uses_its_own_keys(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "misure", "")]))["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert [cell["header"] for cell in rows[0]] == ["Alt", "Pend"]


@pytest.mark.django_db
def test_a_list_of_dicts_multiplies_the_rows(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "trattamenti", "")]))["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows) == 2
    assert [cell["header"] for cell in rows[0]] == ["Data", "Prodotto"]
    assert [cell["value"] for cell in rows[0]] == ["2025-05-12", "Zolfo"]


@pytest.mark.django_db
def test_two_multi_valued_fields_multiply_each_other(appezzamento):
    """Two treatments and two notes produce the four combinations, not two rows."""
    structure = build_nested_structure(
        Appezzamento, _paths([("None", "trattamenti", ""), ("None", "note_multiple", "Nota")])
    )["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows) == 4


@pytest.mark.django_db
def test_a_reverse_relation_produces_one_row_per_related_record(appezzamento):
    structure = build_nested_structure(
        Appezzamento, _paths([("None", "codice", "Codice"), ("None.trattamenti_rel", "prodotto", "Prodotto")])
    )["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows) == 2
    assert sorted(row[1]["value"] for row in rows) == ["Rame", "Zolfo"]


@pytest.mark.django_db
def test_a_missing_relation_keeps_the_row_with_empty_cells(appezzamento):
    orphan = Appezzamento.objects.create(codice="AP-ORFANO")
    structure = build_nested_structure(
        Appezzamento, _paths([("None", "codice", "Codice"), ("None.fornitore", "ragione_sociale", "Fornitore")])
    )["children"]["None"]
    rows = get_flat_fields(build_nested_data(orphan, structure))
    assert len(rows) == 1
    assert rows[0][1]["value"] is None


@pytest.mark.django_db
def test_an_empty_list_property_produces_no_column_at_all(appezzamento):
    structure = build_nested_structure(
        Appezzamento, _paths([("None", "codice", "Codice"), ("None", "vuoto", "Vuoto")])
    )["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert len(rows[0]) == 1


@pytest.mark.django_db
def test_a_header_falls_back_to_the_field_verbose_name(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "superficie", "")]))["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert rows[0][0]["header"] == "Surface"


@pytest.mark.django_db
def test_a_property_without_verbose_name_falls_back_to_its_own_name(appezzamento):
    structure = build_nested_structure(Appezzamento, _paths([("None", "etichetta", "")]))["children"]["None"]
    rows = get_flat_fields(build_nested_data(appezzamento, structure))
    assert rows[0][0]["header"] == "etichetta"
