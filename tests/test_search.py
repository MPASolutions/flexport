"""Tests for the lazy field search that replaces the full path enumeration."""

import pytest
from tests.testapp.models import Appezzamento, Fornitore, Zona

from flexport.utils_search import (
    KIND_CONCRETE,
    KIND_DISPLAY,
    KIND_PROPERTY,
    count_concrete_fields,
    get_model_leaves,
    get_model_relations,
    normalize,
    resolve_path,
    search_fields,
)


def _names(items):
    return {item["name"] for item in items}


def _paths(response):
    return [(result["model"], result["field"]) for result in response["results"]]


# ##################################### NORMALISE #####################################


@pytest.mark.parametrize(
    "text,expected",
    [("Varietà", "varieta"), ("PERÒ", "pero"), ("Città", "citta"), (None, ""), ("Plain", "plain")],
)
def test_normalize_strips_case_and_accents(text, expected):
    assert normalize(text) == expected


# ####################################### LEAVES #######################################


def test_leaves_include_concrete_fields():
    leaves = get_model_leaves(Appezzamento)
    assert {"codice", "tipo", "superficie", "data_impianto", "attivo"} <= _names(leaves)


def test_leaves_include_properties_and_display_helpers():
    leaves = get_model_leaves(Appezzamento)
    assert {"etichetta", "geo_xy", "trattamenti", "get_tipo_display"} <= _names(leaves)


def test_leaves_exclude_relations_and_files():
    leaves = _names(get_model_leaves(Appezzamento))
    for name in ["fornitore", "prev_year", "scheda", "varieta", "trattamenti_rel", "allegato"]:
        assert name not in leaves


def test_leaves_exclude_plain_methods():
    assert "metodo_semplice" not in _names(get_model_leaves(Appezzamento))


def test_a_leaf_carries_its_kind():
    kinds = {leaf["name"]: leaf["kind"] for leaf in get_model_leaves(Appezzamento)}
    assert kinds["codice"] == KIND_CONCRETE
    assert kinds["etichetta"] == KIND_PROPERTY
    assert kinds["get_tipo_display"] == KIND_DISPLAY


def test_a_leaf_declares_how_many_columns_it_produces():
    columns = {leaf["name"]: leaf["columns"] for leaf in get_model_leaves(Appezzamento)}
    assert columns["codice"] == 1
    assert columns["geo_xy"] == 2
    assert columns["trattamenti"] == 2


def test_the_keys_convention_is_reported():
    leaves = {leaf["name"]: leaf for leaf in get_model_leaves(Appezzamento)}
    assert leaves["geo_xy"]["keys"] == ["x", "y"]
    assert leaves["geo_xy"]["multi_column"] if "multi_column" in leaves["geo_xy"] else True
    assert leaves["codice"]["keys"] is None


def test_a_leaf_uses_the_verbose_name_as_label():
    labels = {leaf["name"]: leaf["label"] for leaf in get_model_leaves(Appezzamento)}
    assert labels["superficie"] == "Surface"
    assert labels["data_impianto"] == "Planting date"


def test_concrete_fields_are_counted_for_the_every_field_mode():
    assert count_concrete_fields(Fornitore) == len(Fornitore._meta.fields)
    assert count_concrete_fields(None) == 0


def test_leaves_of_no_model_is_empty():
    assert get_model_leaves(None) == ()


# ###################################### RELATIONS ######################################


def test_relations_include_forward_and_reverse():
    names = _names(get_model_relations(Appezzamento))
    assert {"fornitore", "prev_year", "varieta", "scheda"} <= names
    assert "trattamenti_rel" in names


def test_a_relation_name_is_accepted_by_get_field():
    """The extractor calls _meta.get_field on every segment, so this must hold."""
    for relation in get_model_relations(Appezzamento):
        assert Appezzamento._meta.get_field(relation["name"]) is not None


def test_a_relation_knows_its_target_model():
    relations = {relation["name"]: relation for relation in get_model_relations(Appezzamento)}
    assert relations["fornitore"]["model"] is Fornitore
    assert relations["prev_year"]["model"] is Appezzamento
    assert relations["trattamenti_rel"]["reverse"] is True
    assert relations["fornitore"]["reverse"] is False


# ####################################### SEARCH #######################################


def test_an_empty_term_returns_the_nearby_fields():
    response = search_fields(Appezzamento, "", depth=2)
    assert response["count"] > 0
    assert ("None", "codice") in _paths(response)


def test_a_term_finds_a_field_on_the_base_model():
    response = search_fields(Appezzamento, "superficie", depth=3)
    assert ("None", "superficie") in _paths(response)


def test_a_term_reaches_a_field_two_relations_away():
    response = search_fields(Appezzamento, "nome", depth=3)
    assert ("None.fornitore.cantina", "nome") in _paths(response)


def test_the_search_is_accent_insensitive():
    from tests.testapp.models import Varieta

    response = search_fields(Varieta, "VARIETA", depth=1)
    assert any(result["field"] == "descrizione" for result in response["results"])


def test_a_term_matching_the_path_lists_the_fields_underneath():
    response = search_fields(Appezzamento, "supplier", depth=2, limit=100)
    paths = _paths(response)
    assert ("None.fornitore", "ragione_sociale") in paths


def test_shallow_matches_come_first():
    response = search_fields(Appezzamento, "descrizione", depth=3, limit=50)
    depths = [result["depth"] for result in response["results"]]
    assert depths == sorted(depths)


def test_the_result_limit_is_honoured():
    response = search_fields(Appezzamento, "", depth=3, limit=5)
    assert len(response["results"]) == 5
    assert response["truncated"] is True


def test_the_node_budget_is_honoured_and_declared():
    response = search_fields(Appezzamento, "introvabile", depth=5, node_budget=3)
    assert response["budget_exhausted"] is True
    assert response["results"] == []


def test_the_depth_bounds_the_walk():
    response = search_fields(Appezzamento, "nome", depth=1, limit=100)
    assert ("None.fornitore.cantina", "nome") not in _paths(response)


def test_a_self_relation_can_be_walked_twice():
    """The old enumeration refused to repeat a model, so prev_year.prev_year was lost."""
    response = search_fields(Appezzamento, "codice", depth=4, limit=200)
    assert ("None.prev_year.prev_year", "codice") in _paths(response)


def test_a_relation_is_offered_as_an_every_field_row():
    response = search_fields(Appezzamento, "supplier", depth=2, limit=100)
    relations = [result for result in response["results"] if result["type"] == "relation"]
    assert any(result["model"] == "None.fornitore" for result in relations)
    assert all(result["field"] == "" for result in relations)


def test_an_excluded_model_is_not_walked():
    response = search_fields(
        Appezzamento, "ragione", depth=3, exclude_labels=frozenset({"testapp.fornitore"}), limit=100
    )
    assert _paths(response) == []


def test_a_multi_column_leaf_suggests_no_header():
    response = search_fields(Appezzamento, "trattamenti", depth=1, limit=50)
    leaf = [result for result in response["results"] if result["field"] == "trattamenti"][0]
    assert leaf["multi_column"] is True
    assert leaf["keys"] == ["data", "prodotto"]
    assert leaf["suggested_header"] == ""


def test_a_plain_leaf_suggests_its_label_as_header():
    response = search_fields(Appezzamento, "superficie", depth=1)
    leaf = [result for result in response["results"] if result["field"] == "superficie"][0]
    assert leaf["suggested_header"] == "Surface"


def test_searching_without_a_model_is_harmless():
    assert search_fields(None, "x")["results"] == []


def test_relations_can_be_left_out():
    response = search_fields(Appezzamento, "", depth=2, include_relations=False, limit=200)
    assert all(result["type"] == "leaf" for result in response["results"])


def test_leaves_can_be_left_out():
    response = search_fields(Appezzamento, "", depth=2, include_leaves=False, limit=200)
    assert all(result["type"] == "relation" for result in response["results"])


# ####################################### RESOLVE #######################################


def test_resolve_describes_a_simple_field():
    described = resolve_path(Appezzamento, "None", "codice")
    assert described["ok"] is True
    assert described["label"] == "Plot / Code"
    assert described["columns"] == 1


def test_resolve_describes_a_nested_field():
    described = resolve_path(Appezzamento, "None.fornitore.cantina", "nome")
    assert described["ok"] is True
    assert described["label"].endswith("Name")


def test_resolve_reports_an_unknown_relation():
    described = resolve_path(Appezzamento, "None.inesistente", "codice")
    assert described["ok"] is False
    assert "unknown relation" in described["error"]


def test_resolve_reports_an_unknown_attribute():
    described = resolve_path(Appezzamento, "None", "inesistente")
    assert described["ok"] is False
    assert "unknown attribute" in described["error"]


def test_resolve_counts_the_columns_of_the_every_field_mode():
    described = resolve_path(Appezzamento, "None.fornitore", "")
    assert described["ok"] is True
    assert described["columns"] == count_concrete_fields(Fornitore)
    assert described["multi_column"] is True


def test_resolve_counts_the_columns_of_a_multi_column_property():
    described = resolve_path(Appezzamento, "None", "trattamenti")
    assert described["columns"] == 2
    assert described["keys"] == ["data", "prodotto"]


def test_resolve_walks_a_reverse_relation():
    described = resolve_path(Appezzamento, "None.trattamenti_rel", "prodotto")
    assert described["ok"] is True


def test_resolve_of_the_root_is_the_base_model():
    described = resolve_path(Zona, "None", "descrizione")
    assert described["ok"] is True
    assert described["label"] == "Zona / Description"
