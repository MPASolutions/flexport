"""
Tests for the pure helpers of ``flexport.utils_extractor``.

They need neither a database nor Django models, so they run first and fail fast
when the flattening logic changes shape.
"""

from decimal import Decimal

import pytest

from flexport.utils_extractor import _deduplicate_headers, adapt_value, add_field, add_right, rgetattr

# ###################################### HEADERS ######################################


def test_deduplicate_headers_leaves_unique_names_untouched():
    assert _deduplicate_headers(["a", "b", "c"]) == ["a", "b", "c"]


def test_deduplicate_headers_suffixes_every_occurrence_of_a_duplicate():
    assert _deduplicate_headers(["a", "a", "b"]) == ["a A", "a B", "b"]


def test_deduplicate_headers_keeps_the_original_order():
    assert _deduplicate_headers(["x", "y", "x", "y", "x"]) == ["x A", "y A", "x B", "y B", "x C"]


def test_deduplicate_headers_rolls_over_after_twenty_six_repetitions():
    out = _deduplicate_headers(["h"] * 28)
    assert out[25] == "h Z"
    assert out[26] == "h AA"
    assert out[27] == "h AB"


def test_deduplicate_headers_accepts_an_empty_list():
    assert _deduplicate_headers([]) == []


# ###################################### VALUES ######################################


def test_adapt_value_turns_decimal_into_float():
    out = adapt_value(Decimal("1.25"))
    assert out == 1.25
    assert isinstance(out, float)


@pytest.mark.parametrize("value", ["testo", 3, None, True])
def test_adapt_value_leaves_everything_else_alone(value):
    assert adapt_value(value) is value


class _Nodo:
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def esplode(self):
        raise RuntimeError("boom")


def test_rgetattr_walks_a_dotted_path():
    tree = _Nodo(a=_Nodo(b=_Nodo(c="foglia")))
    assert rgetattr(tree, "a.b.c") == "foglia"


def test_rgetattr_returns_none_without_an_instance():
    assert rgetattr(None, "a.b") is None


def test_rgetattr_returns_none_on_an_empty_path():
    assert rgetattr(_Nodo(a=1), "") is None


def test_rgetattr_returns_none_on_a_broken_path():
    assert rgetattr(_Nodo(a=1), "a.manca") is None


def test_rgetattr_swallows_an_exploding_property():
    assert rgetattr(_Nodo(), "esplode") is None


# ###################################### FLATTENING ######################################


def _cell(value, header=None, order=10):
    """Build the descriptor shape that add_field expects."""
    return {
        "value": value,
        "order": order,
        "header": header,
        "style_column_id": None,
        "style_field_id": None,
        "style_model_id": None,
    }


def test_add_right_returns_the_new_fields_when_there_is_nothing_yet():
    assert add_right([], [["a"]]) == [["a"]]


def test_add_right_returns_the_current_groups_when_there_is_nothing_to_add():
    assert add_right([["a"]], []) == [["a"]]


def test_add_right_multiplies_the_rows():
    out = add_right([["a"], ["b"]], [["1"], ["2"]])
    assert out == [["a", "1"], ["a", "2"], ["b", "1"], ["b", "2"]]


def test_add_field_appends_a_scalar_as_a_single_column():
    out = add_field([], {"codice": _cell("AP-1", header="Codice")})
    assert len(out) == 1
    assert [cell["value"] for cell in out[0]] == ["AP-1"]


def test_add_field_expands_a_dict_into_one_column_per_key():
    out = add_field([], {"misure": _cell({"alt": 250, "pend": 12})})
    assert len(out) == 1
    assert [cell["header"] for cell in out[0]] == ["Alt", "Pend"]
    assert [cell["value"] for cell in out[0]] == [250, 12]


def test_add_field_uses_the_header_list_to_pick_and_order_the_keys():
    out = add_field([], {"geo_xy": _cell({"x": 11.5, "y": 46.5}, header=["y", "x"])})
    assert [cell["header"] for cell in out[0]] == ["Y", "X"]
    assert [cell["value"] for cell in out[0]] == [46.5, 11.5]


def test_add_field_duplicates_the_rows_on_a_list_of_scalars():
    out = add_field([], {"note": _cell(["prima", "seconda"], header="Nota")})
    assert [row[0]["value"] for row in out] == ["prima", "seconda"]
    assert {row[0]["header"] for row in out} == {"Nota"}


def test_add_field_duplicates_the_rows_and_expands_the_columns_on_a_list_of_dicts():
    value = [
        {"data": "2025-05-12", "prodotto": "Zolfo"},
        {"data": "2025-06-02", "prodotto": "Rame"},
    ]
    out = add_field([], {"trattamenti": _cell(value, header=["data", "prodotto"])})
    assert len(out) == 2
    assert [cell["header"] for cell in out[0]] == ["Data", "Prodotto"]
    assert [cell["value"] for cell in out[0]] == ["2025-05-12", "Zolfo"]
    assert [cell["value"] for cell in out[1]] == ["2025-06-02", "Rame"]


def test_add_field_drops_an_empty_list_instead_of_producing_a_column():
    """An empty list produces no column at all: the row keeps its previous width."""
    out = add_field([["gia_presente"]], {"vuoto": _cell([])})
    assert out == [["gia_presente"]]


def test_add_field_keeps_a_none_value_when_the_header_is_a_list():
    out = add_field([], {"geo_xy": _cell(None, header=["x", "y"])})
    assert [cell["value"] for cell in out[0]] == [None, None]
    assert [cell["header"] for cell in out[0]] == ["X", "Y"]


def test_add_field_only_branches_on_a_partial_and_keeps_the_raw_cell():
    """
    A functools.partial is resolved by get_fields, not here: add_field calls it
    only to pick the branch and emits the descriptor untouched.
    """
    import functools

    partial = functools.partial(lambda: 42)
    out = add_field([], {"virtuale": _cell(partial, header="Virtuale")})
    assert out[0][0]["value"] is partial


def test_add_field_resolves_a_partial_that_returns_a_dict():
    """On the dict branch the resolved value is the one that reaches the cells."""
    import functools

    partial = functools.partial(lambda: {"x": 1, "y": 2})
    out = add_field([], {"geo_xy": _cell(partial, header=["x", "y"])})
    assert [cell["value"] for cell in out[0]] == [1, 2]


# ###################################### COLUMN KIND ######################################


def test_column_kind_of_an_empty_column_is_unknown():
    from flexport.utils_extractor import column_kind

    assert column_kind([]) == ""
    assert column_kind([None, None]) == ""
    assert column_kind(["", None]) == ""


def test_column_kind_skips_the_empty_cells_pandas_leaves_behind():
    import datetime

    from flexport.utils_extractor import column_kind

    assert column_kind([float("nan"), datetime.date(2025, 5, 1)]) == "date"


def test_column_kind_tells_a_boolean_from_a_whole_number():
    from flexport.utils_extractor import column_kind

    assert column_kind([True]) == "boolean"
    assert column_kind([3]) == "integer"


def test_column_kind_tells_a_date_from_a_date_and_time():
    import datetime

    from flexport.utils_extractor import column_kind

    assert column_kind([datetime.date(2025, 5, 1)]) == "date"
    assert column_kind([datetime.datetime(2025, 5, 1, 8, 30)]) == "datetime"
    assert column_kind([datetime.time(8, 30)]) == "time"


def test_column_kind_reads_the_numbers_and_the_text():
    from flexport.utils_extractor import column_kind

    assert column_kind([1.5]) == "decimal"
    assert column_kind([Decimal("1.5")]) == "decimal"
    assert column_kind(["abc"]) == "text"


def test_column_kind_says_nothing_about_a_type_it_does_not_know():
    from flexport.utils_extractor import column_kind

    assert column_kind([object()]) == ""


def test_column_kind_reads_the_first_value_that_says_something():
    from flexport.utils_extractor import column_kind

    assert column_kind([None, "", 7, "later text"]) == "integer"
