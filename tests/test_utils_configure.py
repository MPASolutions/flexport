"""Tests for the model introspection helpers used by the configuration screens."""

import pytest
from tests.testapp.models import Appezzamento, Cantina, Fornitore, Zona

from flexport.utils_configure import (
    get_all_available_elements,
    get_model_elements,
    get_model_elements_values,
    get_related_models,
    get_related_models_recursive,
)

# ################################## MODEL ELEMENTS ##################################


def test_get_model_elements_lists_concrete_fields():
    elements = get_model_elements(Appezzamento)
    for name in ["codice", "tipo", "superficie", "data_impianto", "attivo"]:
        assert name in elements


def test_get_model_elements_lists_properties():
    elements = get_model_elements(Appezzamento)
    for name in ["etichetta", "geo_xy", "misure", "trattamenti", "note_multiple", "vuoto"]:
        assert name in elements


def test_get_model_elements_lists_the_choice_display_helper():
    assert "get_tipo_display" in get_model_elements(Appezzamento)


def test_get_model_elements_skips_plain_methods():
    """Only properties and get_FOO_display are offered, never a bare method."""
    assert "metodo_semplice" not in get_model_elements(Appezzamento)


def test_get_model_elements_skips_relations():
    elements = get_model_elements(Appezzamento)
    for name in ["fornitore", "prev_year", "scheda", "trattamenti_rel", "next_years"]:
        assert name not in elements


def test_get_model_elements_skips_file_fields():
    assert "allegato" not in get_model_elements(Appezzamento)


def test_get_model_elements_returns_an_empty_list_without_a_model():
    assert get_model_elements(None) == []


def test_get_model_elements_sorts_fields_and_properties_in_two_blocks():
    """Concrete fields come first sorted, then the properties sorted: not one single sort."""
    elements = get_model_elements(Fornitore)
    assert elements == ["id", "ragione_sociale", "pk"]


def test_get_model_elements_skips_many_to_many():
    assert "varieta" not in get_model_elements(Appezzamento)


def test_get_model_elements_skips_file_fields_in_verbose_mode():
    assert "Attachment" not in [str(item) for item in get_model_elements(Appezzamento, verbose=True)]


@pytest.mark.django_db
def test_get_model_elements_values_reads_every_element(appezzamento):
    values = get_model_elements_values(Appezzamento, appezzamento)
    assert len(values) == len(get_model_elements(Appezzamento))
    assert "AP-2025" in values


@pytest.mark.django_db
def test_get_model_elements_values_returns_blanks_without_an_instance():
    values = get_model_elements_values(Appezzamento, None)
    assert set(values) == {""}


# #################################### RELATIONS ####################################


@pytest.mark.django_db
def test_get_related_models_finds_forward_relations():
    names = {name for _model, name in get_related_models(Appezzamento, [])}
    assert {"fornitore", "prev_year", "varieta", "scheda"} <= names


@pytest.mark.django_db
def test_get_related_models_finds_reverse_relations():
    names = {name for _model, name in get_related_models(Appezzamento, [])}
    assert "trattamenti_rel" in names
    assert "next_years" in names


@pytest.mark.django_db
def test_get_related_models_honours_the_exclusion_list():
    from django.contrib.contenttypes.models import ContentType

    excluded = [ContentType.objects.get_for_model(Fornitore)]
    names = {name for _model, name in get_related_models(Appezzamento, excluded)}
    assert "fornitore" not in names
    assert "varieta" in names


@pytest.mark.django_db
def test_get_related_models_recursive_reaches_the_second_level():
    paths = get_related_models_recursive(Cantina, 3, [])
    rendered = {".".join(str(name) for _model, name in path) for path in paths}
    assert "None.zona" in rendered


def _rendered(paths):
    return [".".join(str(name) for _model, name in path) for path in paths]


@pytest.mark.django_db
def test_get_related_models_recursive_seeds_one_hop_whatever_the_depth():
    """
    depth counts the nodes of a path, and the seed always carries the direct
    relations: with depth 1 you still get every one hop path.
    """
    shallow = _rendered(get_related_models_recursive(Appezzamento, 1, []))
    assert "None" in shallow
    assert "None.fornitore" in shallow
    assert all(path.count(".") <= 1 for path in shallow)


@pytest.mark.django_db
def test_get_related_models_recursive_grows_one_hop_per_depth_step():
    deep = _rendered(get_related_models_recursive(Appezzamento, 3, []))
    assert "None.fornitore.cantina" in deep
    assert all(path.count(".") <= 2 for path in deep)


@pytest.mark.django_db
def test_get_related_models_recursive_returns_duplicate_paths():
    """The same path is emitted more than once: the JSON view has to dedupe it."""
    deep = _rendered(get_related_models_recursive(Appezzamento, 3, []))
    assert deep.count("None.fornitore") > 1


@pytest.mark.django_db
def test_get_related_models_recursive_offers_a_self_relation_only_once():
    """
    A model is never repeated while walking, so the self referencing chain
    prev_year.prev_year cannot be proposed even though the data uses it.
    """
    paths = _rendered(get_related_models_recursive(Appezzamento, 5, []))
    assert "None.prev_year" in paths
    assert "None.prev_year.prev_year" not in paths


@pytest.mark.django_db
def test_get_related_models_recursive_walks_reverse_relations():
    paths = _rendered(get_related_models_recursive(Appezzamento, 3, []))
    assert "None.trattamenti_rel" in paths
    assert "None.prev_year.trattamenti_rel" in paths


@pytest.mark.django_db
def test_get_all_available_elements_mixes_direct_fields_and_relations():
    elements = get_all_available_elements(Zona, 2, [])
    direct = [item for item in elements if len(item) == 1 and item[0][0] is Zona]
    assert any(name == "descrizione" for _model, name in [item[0] for item in direct])
