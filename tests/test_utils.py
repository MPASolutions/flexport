"""
Tests for the rules both configuration screens share.

These live in ``flexport.utils`` precisely so that the Django admin and the Webix
one cannot drift apart. A rule that stops being enforced here stops being
enforced on two screens at once, so each one is pinned down on its own.
"""

import pytest
from tests.testapp.models import Appezzamento, Varieta

from flexport.models import SheetExport
from flexport.utils import (
    ORDER_STEP,
    ROOT_PATH,
    as_webix_options,
    can_manage_flexport,
    count_broken_columns,
    count_unreachable_columns,
    count_valid_sheet_forms,
    is_valid_sheet_name,
    join_column_pair,
    model_change_warning,
    next_field_order,
    resolve_sheet_for_column,
    search_content_types,
    split_column_pair,
    template_required_for,
)

# ################################### SHEET NAMES ###################################


@pytest.mark.parametrize("name", ["Dati", "a" * 31, "quello, con la virgola", "2026"])
def test_a_sheet_name_within_the_rules_is_accepted(name):
    assert is_valid_sheet_name(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "",
        "a" * 32,
        "'quotato'",
        "apre'",
        "'chiude",
        "con[parentesi]",
        "con:duepunti",
        "con/barra",
        "con\\barra",
        "con?domanda",
        "con*stella",
        "con\x00nullo",
    ],
)
def test_a_sheet_name_outside_the_rules_is_refused(name):
    assert is_valid_sheet_name(name) is False


def test_the_length_limit_falls_between_thirtyone_and_thirtytwo():
    """The boundary itself, because off by one here writes a file nobody can open."""
    assert is_valid_sheet_name("a" * 31) is True
    assert is_valid_sheet_name("a" * 32) is False


# ##################################### FORMATS #####################################


@pytest.mark.parametrize("file_type", ["pdf", "html"])
def test_the_formats_that_render_a_document_need_a_template(file_type):
    assert template_required_for(file_type) is True


@pytest.mark.parametrize("file_type", ["xlsx", "xls", "zip", "geojson", "", None])
def test_every_other_format_does_not_need_one(file_type):
    assert template_required_for(file_type) is False


# ###################################### ORDER ######################################


def test_an_export_that_does_not_exist_yet_starts_at_the_first_step():
    assert next_field_order(None) == ORDER_STEP


@pytest.mark.django_db
def test_an_export_without_columns_starts_at_the_first_step(make_export, appezzamento):
    export = make_export(Appezzamento, [])
    assert next_field_order(export) == ORDER_STEP


@pytest.mark.django_db
def test_the_next_column_comes_one_step_after_the_last(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    assert export.fieldexport_set.order_by("-order").first().order == 20
    assert next_field_order(export) == 30


@pytest.mark.django_db
def test_the_gap_leaves_room_to_slip_a_column_in_between(make_export, appezzamento):
    """The whole point of the step: a column has to fit between two consecutive ones."""
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    orders = sorted(export.fieldexport_set.values_list("order", flat=True))
    between = [b - a for a, b in zip(orders, orders[1:])]
    assert between and min(between) > 1


@pytest.mark.django_db
def test_a_column_removed_from_the_middle_does_not_pull_the_next_order_back(make_export, appezzamento):
    """The next order follows the highest, not the count: reusing an order would collide."""
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T"), ("None", "attivo", "A")])
    export.fieldexport_set.filter(order=20).delete()
    assert next_field_order(export) == 40


# ###################################### SHEETS #####################################


@pytest.mark.django_db
def test_a_sheet_chosen_explicitly_is_kept(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    chosen = export.sheetexport_set.first()
    assert resolve_sheet_for_column(export, chosen) == (chosen, None)


@pytest.mark.django_db
def test_with_one_sheet_nobody_is_asked(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    sheet, error = resolve_sheet_for_column(export, None)
    assert sheet == export.sheetexport_set.first()
    assert error is None


@pytest.mark.django_db
def test_with_more_than_one_sheet_somebody_has_to_choose(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    SheetExport.objects.create(export=export, order=2, sheet_name="Secondo")
    sheet, error = resolve_sheet_for_column(export, None)
    assert sheet is None
    assert error is not None


@pytest.mark.django_db
def test_without_any_sheet_there_is_nothing_to_choose_and_nothing_to_report(make_export, appezzamento):
    """No sheet at all is a different failure, and count_valid_sheet_forms reports it."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.sheetexport_set.all().delete()
    assert resolve_sheet_for_column(export, None) == (None, None)


def test_an_export_that_does_not_exist_yet_decides_nothing():
    assert resolve_sheet_for_column(None, None) == (None, None)


class _FormWithData:
    def __init__(self, data):
        self.cleaned_data = data


class _InvalidForm:
    """Django raises AttributeError instead of exposing cleaned_data on an invalid form."""

    @property
    def cleaned_data(self):
        raise AttributeError("cleaned_data")


def test_only_the_sheets_that_carry_data_are_counted():
    forms = [_FormWithData({"sheet_name": "Dati"}), _FormWithData({}), _InvalidForm()]
    assert count_valid_sheet_forms(forms) == 1


def test_an_invalid_sheet_counts_as_no_sheet():
    assert count_valid_sheet_forms([_InvalidForm(), _InvalidForm()]) == 0


# ################################## MODEL CHANGE ###################################


def test_an_export_that_does_not_exist_yet_has_nothing_to_lose():
    assert model_change_warning(None, has_changed=True, confirmed=False) is None


@pytest.mark.django_db
def test_a_model_left_alone_raises_no_warning(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert model_change_warning(export, has_changed=False, confirmed=False) is None


@pytest.mark.django_db
def test_an_export_without_columns_can_change_model_freely(make_export, appezzamento):
    """There is no configuration to lose, so there is nothing to say out loud."""
    export = make_export(Appezzamento, [])
    assert model_change_warning(export, has_changed=True, confirmed=False) is None


@pytest.mark.django_db
def test_changing_the_model_of_a_configured_export_says_how_much_is_at_stake(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    warning = model_change_warning(export, has_changed=True, confirmed=False)
    assert warning is not None
    assert "2" in warning


@pytest.mark.django_db
def test_once_it_is_confirmed_the_change_goes_through(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert model_change_warning(export, has_changed=True, confirmed=True) is None


# ################################## BROKEN COLUMNS #################################


@pytest.mark.django_db
def test_a_model_that_left_the_code_breaks_nothing_countable(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert count_broken_columns(export, None) == 0


@pytest.mark.django_db
def test_columns_that_still_resolve_are_not_counted(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    assert count_broken_columns(export, Appezzamento) == 0


@pytest.mark.django_db
def test_a_column_pointing_at_another_model_is_counted(make_export, appezzamento):
    """Every path starts from the model, so another model leaves them pointing nowhere."""
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "superficie", "S")])
    assert count_broken_columns(export, Varieta) == 2


@pytest.mark.django_db
def test_a_column_with_an_unknown_attribute_is_counted(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "non_esiste", "X")])
    assert count_broken_columns(export, Appezzamento) == 1


# ############################### UNREACHABLE COLUMNS ###############################


@pytest.mark.django_db
def test_without_a_previous_depth_nothing_is_reported(make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore.cantina", "nome", "N")])
    assert count_unreachable_columns(export, 1, None) == 0


@pytest.mark.django_db
def test_a_deeper_search_reaches_everything_it_reached_before(make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore.cantina", "nome", "N")])
    assert count_unreachable_columns(export, 5, 3) == 0


@pytest.mark.django_db
def test_a_shallower_search_leaves_the_deep_columns_out_of_the_picker(make_export, appezzamento):
    """They keep being exported: the extractor walks the paths, it never reads the depth."""
    export = make_export(
        Appezzamento,
        [("None", "codice", "C"), ("None.fornitore", "ragione_sociale", "R"), ("None.fornitore.cantina", "nome", "N")],
    )
    assert count_unreachable_columns(export, 1, 3) == 1
    assert count_unreachable_columns(export, 0, 3) == 2


# ################################## CONTENT TYPES ##################################


@pytest.mark.django_db
def test_an_empty_term_returns_every_model():
    from django.contrib.contenttypes.models import ContentType

    assert len(search_content_types("")) == ContentType.objects.count()


@pytest.mark.django_db
def test_the_search_reads_the_application_the_table_and_the_readable_name():
    assert any(row["model"] == "appezzamento" for row in search_content_types("appezzamento"))
    assert any(row["app_label"] == "testapp" for row in search_content_types("testapp"))


@pytest.mark.django_db
def test_a_term_that_matches_nothing_returns_nothing():
    assert search_content_types("questo-non-esiste-da-nessuna-parte") == []


@pytest.mark.django_db
def test_a_model_gone_from_the_code_is_reported_and_not_hidden():
    """A content type whose table left the code still has to be visible, marked for what it is."""
    from django.contrib.contenttypes.models import ContentType

    ContentType.objects.create(app_label="scomparso", model="tabellafantasma")
    rows = [row for row in search_content_types("tabellafantasma")]
    assert len(rows) == 1
    assert rows[0]["missing"] is True
    assert rows[0]["label"] == "tabellafantasma"


# #################################### PERMISSION ###################################


class _Anonymous:
    is_authenticated = False
    is_superuser = False


class _PlainUser:
    is_authenticated = True
    is_superuser = False


class _Superuser:
    is_authenticated = True
    is_superuser = True


class _UserWithOwnRule:
    is_authenticated = True
    is_superuser = False

    def __init__(self, allowed):
        self._allowed = allowed

    def can_manage_flexport(self):
        return self._allowed


def test_nobody_is_nobody():
    assert can_manage_flexport(None) is False


def test_an_anonymous_visitor_cannot_configure_an_export():
    assert can_manage_flexport(_Anonymous()) is False


def test_the_default_is_the_narrow_one():
    """Configuring an export means reading any model of the project."""
    assert can_manage_flexport(_PlainUser()) is False
    assert can_manage_flexport(_Superuser()) is True


def test_a_project_that_states_its_own_rule_is_obeyed():
    assert can_manage_flexport(_UserWithOwnRule(allowed=True)) is True


def test_the_project_rule_can_also_refuse_a_user_the_default_would_accept():
    class _RefusedSuperuser(_UserWithOwnRule):
        is_superuser = True

    assert can_manage_flexport(_RefusedSuperuser(allowed=False)) is False


# ################################## WEBIX OPTIONS ##################################


def test_the_results_become_a_bare_list_of_id_and_value():
    results = [
        {"model": "None.fornitore", "field": "nome", "label": "Supplier"},
        {"model": "None", "field": "", "label": "Plot"},
    ]
    assert as_webix_options(results) == [
        {"id": "None.fornitore::nome", "value": "Supplier", "columns": 1, "kind": ""},
        {"id": "None::", "value": "Plot", "columns": 1, "kind": ""},
    ]


def test_a_result_without_an_identifier_is_left_out():
    results = [{"label": "orphan"}, {"model": "None", "field": "codice", "label": "Plot"}]
    assert as_webix_options(results, id_key="id") == []
    assert as_webix_options([{"id": 7, "label": "Plot"}, {"label": "orphan"}], id_key="id") == [
        {"id": "7", "value": "Plot", "columns": 1, "kind": ""}
    ]


def test_a_result_without_a_label_falls_back_on_its_identifier():
    assert as_webix_options([{"model": "None.fornitore", "field": "nome"}]) == [
        {"id": "None.fornitore::nome", "value": "None.fornitore::nome", "columns": 1, "kind": ""}
    ]


def test_the_key_that_carries_the_identifier_can_be_another_one():
    """Content types answer with a numeric id, paths answer with the path itself."""
    results = [{"id": 7, "label": "testapp / plot"}]
    assert as_webix_options(results, id_key="id") == [{"id": "7", "value": "testapp / plot", "columns": 1, "kind": ""}]


# ################################### COLUMN PAIRS ##################################


def test_a_column_travels_as_one_value_and_comes_back_as_two():
    assert split_column_pair(join_column_pair("None.fornitore", "nome")) == ("None.fornitore", "nome")


def test_a_column_with_no_attribute_keeps_its_meaning():
    """No attribute is a real choice: it means every field of that model."""
    assert split_column_pair(join_column_pair("None.fornitore", "")) == ("None.fornitore", "")
    assert split_column_pair(join_column_pair("None.fornitore", None)) == ("None.fornitore", "")


def test_a_bare_path_is_read_as_a_path():
    """Configurations written before the picker joined the halves still arrive."""
    assert split_column_pair("None.fornitore") == ("None.fornitore", "")


def test_nothing_at_all_lands_on_the_root():
    assert split_column_pair("") == (ROOT_PATH, "")
    assert split_column_pair(None) == (ROOT_PATH, "")


def test_the_options_of_a_field_search_are_told_apart():
    """
    Every attribute of one model shares its path, so keying on the path alone hands
    back the same id for all of them. The row would then be saved with no attribute,
    which exports every field: a wrong column that looks like a deliberate one.
    """
    results = [
        {"model": "None", "field": "codice", "label": "Plot / Code"},
        {"model": "None", "field": "tipo", "label": "Plot / Kind"},
        {"model": "None", "field": "", "label": "Plot / every field"},
    ]
    options = as_webix_options(results)
    assert len({option["id"] for option in options}) == 3


def test_an_option_carries_both_halves_back():
    option = as_webix_options([{"model": "None.fornitore", "field": "nome", "label": "x"}])[0]
    assert split_column_pair(option["id"]) == ("None.fornitore", "nome")


def test_two_leaves_that_only_differ_in_kind_are_told_apart():
    """
    A real field and a virtual one can carry the very same name, and then the path
    and the attribute are the same on both. Measured on a live project: six exports
    out of eleven had two options sharing one identifier, so choosing either of them
    in the combo could save the other.
    """
    results = [
        {"model": "None", "field": "sesto_impianto", "field_kind": "concrete", "label": "Sesto di impianto"},
        {"model": "None", "field": "sesto_impianto", "field_kind": "virtual", "label": "Sesto impianto"},
    ]
    options = as_webix_options(results)
    assert len({option["id"] for option in options}) == 2


def test_the_kind_only_tells_the_choices_apart_and_is_not_part_of_the_column():
    """FieldExport holds a path and an attribute: the kind has nowhere to be saved."""
    option = as_webix_options([{"model": "None.fornitore", "field": "nome", "field_kind": "property", "label": "x"}])[
        0
    ]
    assert split_column_pair(option["id"]) == ("None.fornitore", "nome")
    assert split_column_pair(join_column_pair("None", "codice", "concrete")) == ("None", "codice")


def test_a_column_without_a_kind_keeps_the_identifier_it_had():
    """Values saved before the kind was added still arrive, and still split in two."""
    assert join_column_pair("None.fornitore", "nome") == "None.fornitore::nome"
    assert split_column_pair("None.fornitore::nome") == ("None.fornitore", "nome")


# ############################### AUTOCOMPLETE FIELDS ###############################
#
# The Webix forms cannot be imported here: this test environment has no
# django-webix, on purpose, because flexport has to keep working without it. What
# these read is the source, plus the model metadata, which is enough to pin down
# the one rule that matters.


def _declared_autocomplete_fields() -> dict[str, list[str]]:
    """Every ``self.autocomplete_fields = [...]`` of the Webix forms, by class."""
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parent.parent / "flexport" / "dwadmin_forms.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    declared = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for statement in ast.walk(node):
            if not isinstance(statement, ast.Assign) or not isinstance(statement.value, ast.List):
                continue
            for target in statement.targets:
                if isinstance(target, ast.Attribute) and target.attr == "autocomplete_fields":
                    declared[node.name] = [
                        element.value for element in statement.value.elts if isinstance(element, ast.Constant)
                    ]
    return declared


def test_an_autocompleted_field_points_at_a_model_that_can_be_searched():
    """
    django-webix searches an autocompleted model through ``autocomplete_search_fields``
    and, when the model does not declare it, answers ``objects.none()``. A field
    listed here whose model stays silent is therefore a dropdown that never has
    anything in it, and the value it holds cannot be chosen at all.
    """
    from flexport.models import Export, FieldExport, StyleExport

    owners = {"ExportWebixForm": Export, "FieldExportWebixForm": FieldExport, "StyleExportWebixForm": StyleExport}
    silent = []
    for form_name, names in _declared_autocomplete_fields().items():
        model = owners[form_name]
        for name in names:
            related = model._meta.get_field(name).related_model
            if not hasattr(related, "autocomplete_search_fields"):
                silent.append("%s.%s -> %s" % (form_name, name, related.__name__))
    assert silent == []


# ################################# THE IMPORT SCREEN #################################


def _import_script() -> str:
    from pathlib import Path

    source = Path(__file__).resolve().parent.parent / "flexport" / "templates" / "flexport" / "dwadmin"
    return (source / "import_configuration.js").read_text(encoding="utf-8")


def test_every_message_built_from_the_document_is_escaped():
    """
    The names of styles, groups and exports in those messages come out of the file
    somebody uploaded, and webix.message writes its text as html. Unescaped, a
    document carrying <img src=x onerror=...> runs in the browser of whoever imports it.
    """
    import re

    unescaped = [
        line.strip()
        for line in _import_script().splitlines()
        # "escape" catches both webix.template.escape and the helper that applies it
        if re.search(r"text:\s*[^\"']*\b(data|report)\.", line) and "escape" not in line
    ]
    assert unescaped == []


def test_the_import_script_carries_no_template_literal():
    """The host framework minifies this response, and jsmin truncates on a backtick."""
    assert "`" not in _import_script()


# ################################ THE SIZE OF A FILE ################################


def test_a_configuration_file_within_the_limit_is_accepted():
    from flexport.utils import MAX_CONFIGURATION_BYTES, configuration_size_error

    assert configuration_size_error(None) is None
    assert configuration_size_error(0) is None
    assert configuration_size_error(MAX_CONFIGURATION_BYTES) is None


def test_a_configuration_file_over_the_limit_is_refused_with_a_reason():
    """
    An upload is read whole into memory, and DATA_UPLOAD_MAX_MEMORY_SIZE does not
    look at files. A configuration is a handful of kilobytes: anything else is a
    mistake, and reading it costs the memory of the process.
    """
    from flexport.utils import MAX_CONFIGURATION_BYTES, configuration_size_error

    message = configuration_size_error(MAX_CONFIGURATION_BYTES + 1)
    assert message is not None
    assert "%s" % message != ""


# ############################### THE COLUMNS OF A PAGE ###############################


def _source_of(name: str) -> str:
    from pathlib import Path

    return (Path(__file__).resolve().parent.parent / "flexport" / name).read_text(encoding="utf-8")


@pytest.mark.django_db
def test_reading_the_columns_one_by_one_costs_a_handful_of_queries_per_row(make_export, django_assert_num_queries):
    """
    Every row of the inline renders its sheet and its two styles. Read one at a
    time that is three queries per column on top of the one that fetched them,
    which measured 268 queries for 27 columns on a live project.
    """
    from tests.testapp.models import Appezzamento

    from flexport.models import FieldExport, StyleExport

    style = StyleExport.objects.create(name="Header")
    export = make_export(Appezzamento, [("None", "codice", "Codice")] * 3)
    FieldExport.objects.filter(export=export).update(style_field=style, style_column=style)

    def read(queryset):
        for row in queryset:
            assert (row.sheet, row.style_field, row.style_column) is not None

    with django_assert_num_queries(1 + 3 * 3):
        read(FieldExport.objects.filter(export=export))
    with django_assert_num_queries(1):
        read(FieldExport.objects.filter(export=export).select_related("sheet", "style_field", "style_column"))


def test_the_columns_inline_asks_for_what_every_row_shows():
    """The page reads it through get_queryset, which is where the formset looks."""
    import ast

    tree = ast.parse(_source_of("dwadmin.py"))
    inline = next(
        node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "FieldExportInline"
    )
    method = next(node for node in inline.body if isinstance(node, ast.FunctionDef) and node.name == "get_queryset")
    asked = {
        argument.value
        for node in ast.walk(method)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "select_related"
        for argument in node.args
        if isinstance(argument, ast.Constant)
    }
    assert {"sheet", "style_field", "style_column"} <= asked


def test_an_action_that_creates_asks_for_the_permission_to_create():
    """
    The mixin answers the same to all four permissions today, so this changes
    nothing on screen. It stops being harmless the moment a project writes its own
    has_add_permission: duplicating writes new exports.
    """
    import ast

    tree = ast.parse(_source_of("dwadmin.py"))
    action = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "duplicate_exports_action"
    )
    permissions = {
        element.value
        for decorator in action.decorator_list
        if isinstance(decorator, ast.Call)
        for keyword in decorator.keywords
        if keyword.arg == "allowed_permissions" and isinstance(keyword.value, ast.List)
        for element in keyword.value.elts
        if isinstance(element, ast.Constant)
    }
    assert permissions == {"add"}


def test_the_two_screens_refuse_a_file_that_is_too_large():
    """Both readers go through the same limit, and neither reads before asking."""
    for name in ("admin.py", "dwadmin.py"):
        assert "configuration_size_error" in _source_of(name)


# ############################## ROUTES AND THEIR CALLERS ##############################


def test_no_webix_endpoint_is_left_without_a_caller():
    """
    An endpoint nobody reverses is a url open to whoever is logged in and a piece
    of code nobody exercises. The screens name what they use, so the source of the
    package is where a caller has to show up.
    """
    import re
    from pathlib import Path

    package = Path(__file__).resolve().parent.parent / "flexport"
    names = re.findall(r'name="(flexport_webix_[a-z_]+)"', (package / "urls.py").read_text(encoding="utf-8"))
    assert names
    callers = "".join(
        path.read_text(encoding="utf-8")
        for path in list(package.glob("*.py")) + list((package / "templates").rglob("*"))
        if path.is_file() and path.name != "urls.py"
    )
    assert [name for name in names if name not in callers] == []


def test_the_message_of_the_import_screen_speaks_italian():
    from django.utils.translation import activate, deactivate, gettext

    activate("it")
    try:
        assert gettext("Choose a file first.") == "Scegli prima un file."
    finally:
        deactivate()
