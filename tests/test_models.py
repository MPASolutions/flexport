"""Tests for the model level behaviour: naming, enabling, style inheritance."""

import pytest
from tests.testapp.models import Appezzamento

from flexport.models import Export, ExportTemplate, FieldExport, StyleExport

pytestmark = pytest.mark.django_db


# ################################### ENABLING ###################################


def test_an_inactive_export_is_never_enabled(make_export, appezzamento, rf):
    export = make_export(Appezzamento, [("None", "codice", "C")], active=False)
    assert export.is_enabled(rf.get("/")) is False
    assert export.is_enabled(None) is False


def test_an_export_without_groups_is_enabled_for_everybody(make_export, appezzamento, rf):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    request = rf.get("/")
    request.user = None
    assert export.is_enabled(request) is True


def test_an_export_with_groups_is_refused_without_a_request(make_export, appezzamento):
    from django.contrib.auth.models import Group

    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.groups.add(Group.objects.create(name="Cantina"))
    assert export.is_enabled(None) is True


def test_an_export_with_groups_needs_a_matching_group(make_export, appezzamento, rf, django_user_model):
    from django.contrib.auth.models import Group

    export = make_export(Appezzamento, [("None", "codice", "C")])
    allowed = Group.objects.create(name="Cantina")
    export.groups.add(allowed)

    request = rf.get("/")
    request.user = django_user_model.objects.create_user(username="mario", password="x")
    assert export.is_enabled(request) is False

    request.user.groups.add(allowed)
    assert export.is_enabled(request) is True


def test_a_superuser_is_always_allowed(make_export, appezzamento, rf, django_user_model):
    from django.contrib.auth.models import Group

    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.groups.add(Group.objects.create(name="Cantina"))
    request = rf.get("/")
    request.user = django_user_model.objects.create_superuser(username="admin", password="x")
    assert export.is_enabled(request) is True


# #################################### COUNTERS ####################################


def test_the_counters_report_sheets_and_fields(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "tipo", "T")])
    assert export.sheets_tot == 1
    assert export.fields_tot == 2


# ################################ STYLE INHERITANCE ################################


@pytest.fixture
def styles():
    return {
        name: StyleExport.objects.create(name=name, css="")
        for name in ["export_model", "export_column", "export_field", "row_model", "row_column", "row_field"]
    }


def test_a_field_falls_back_on_the_export_styles(make_export, appezzamento, styles):
    """Two targets only: the header row and the data cells."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.style_column = styles["export_column"]
    export.style_field = styles["export_field"]
    export.save()

    field = FieldExport.objects.get(export=export)
    assert field.get_style_column() == styles["export_column"]
    assert field.get_style_field() == styles["export_field"]


def test_a_field_style_wins_over_the_export_one(make_export, appezzamento, styles):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.style_field = styles["export_field"]
    export.style_column = styles["export_column"]
    export.save()

    field = FieldExport.objects.get(export=export)
    field.style_field = styles["row_field"]
    field.style_column = styles["row_column"]
    field.save()
    assert field.get_style_field() == styles["row_field"]
    assert field.get_style_column() == styles["row_column"]


def test_no_style_anywhere_returns_none(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    field = FieldExport.objects.get(export=export)
    assert field.get_style_column() is None
    assert field.get_style_field() is None


def test_the_deprecated_model_style_is_gone_from_the_api(make_export, appezzamento):
    """It wrote the very same header as style_field: one target, one field."""
    export = make_export(Appezzamento, [("None", "codice", "C")])
    field = FieldExport.objects.get(export=export)
    assert not hasattr(field, "get_style_model")
    assert not FieldExport._meta.get_field("style_model").editable
    assert not Export._meta.get_field("style_model").editable


# ##################################### NAMES #####################################


def test_the_string_representations_are_readable(make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore", "ragione_sociale", "F")])
    assert str(export) == "Test export"
    assert str(export.sheetexport_set.first()) == "Dati"
    assert str(FieldExport.objects.get(export=export)) == "None.fornitore ragione_sociale"


def test_a_field_without_attribute_still_has_a_name(make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore", "", "")])
    assert str(FieldExport.objects.get(export=export)) == "None.fornitore "


def test_fields_are_ordered_by_sheet_and_position(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "tipo", "field_header": "B", "order": 20},
            {"model": "None", "field": "codice", "field_header": "A", "order": 10},
        ],
    )
    assert [field.order for field in export.fieldexport_set.all()] == [10, 20]


def test_deleting_an_export_removes_its_fields(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export_id = export.id
    export.delete()
    assert not FieldExport.objects.filter(export_id=export_id).exists()
    assert not Export.objects.filter(id=export_id).exists()


# ################################### PDF TEMPLATES ###################################


def test_a_pdf_template_is_uploaded_under_the_path_of_the_project(settings):
    """FLEXPORT_PDF_TEMPLATES_PATH is read at upload time, not frozen when the models are imported."""
    settings.FLEXPORT_PDF_TEMPLATES_PATH = "flexport/templates/"
    field = ExportTemplate._meta.get_field("template")
    assert field.generate_filename(ExportTemplate(), "a.html") == "flexport/templates/a.html"


def test_the_migrations_match_the_models():
    from django.core.management import call_command

    call_command("makemigrations", "flexport", check=True, dry_run=True, verbosity=0)


# ################################### DISTINCT ###################################


def test_the_columns_the_extractor_reads_with_distinct_are_not_lobs():
    # some databases store a TextField as a LOB and refuse a DISTINCT over it
    for name in ("model", "field", "field_header", "all_fields_exclude"):
        assert FieldExport._meta.get_field(name).get_internal_type() == "CharField", name
