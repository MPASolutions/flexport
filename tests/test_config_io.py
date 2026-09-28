"""Tests for duplicating an export and for the portable configuration document."""

import pytest
from django.contrib.auth.models import Group
from tests.testapp.models import Appezzamento

from flexport.config_io import FORMAT_VERSION, dump_export, inspect_document, load_export
from flexport.models import Export, FieldExport, SheetExport, StyleExport

pytestmark = pytest.mark.django_db


@pytest.fixture
def rich_export(make_export, appezzamento):
    """An export with two sheets, several columns, a group and a style."""
    style = StyleExport.objects.create(name="Header", bold=True)
    export = make_export(
        Appezzamento,
        [
            ("None", "codice", "CODICE"),
            ("None.fornitore", "ragione_sociale", "FORNITORE"),
            ("None.fornitore", "", ""),
        ],
        action_name="Riepilogo",
    )
    export.style_field = style
    export.freeze_header = True
    export.save()
    export.groups.add(Group.objects.create(name="Cantina"))

    second = SheetExport.objects.create(export=export, order=2, sheet_name="Altro")
    FieldExport.objects.create(export=export, sheet=second, order=10, model="None", field="tipo", field_header="TIPO")
    return export


# ##################################### DUPLICATE #####################################


def test_duplicating_copies_sheets_and_columns(rich_export):
    copy = rich_export.duplicate()
    assert copy.pk != rich_export.pk
    assert copy.action_name == "Riepilogo (copy)"
    assert copy.sheetexport_set.count() == rich_export.sheetexport_set.count()
    assert copy.fieldexport_set.count() == rich_export.fieldexport_set.count()


def test_duplicating_keeps_every_column_on_its_own_sheet(rich_export):
    copy = rich_export.duplicate()
    by_sheet = {}
    for field in copy.fieldexport_set.all():
        by_sheet.setdefault(field.sheet.sheet_name, []).append(field.field)
    assert sorted(by_sheet) == ["Altro", "Dati"]
    assert by_sheet["Altro"] == ["tipo"]
    # every column points at a sheet of the copy, never at one of the original
    assert all(field.sheet.export_id == copy.pk for field in copy.fieldexport_set.all())


def test_duplicating_shares_the_styles_and_copies_the_groups(rich_export):
    copy = rich_export.duplicate()
    assert copy.style_field == rich_export.style_field
    assert list(copy.groups.all()) == list(rich_export.groups.all())


def test_duplicating_accepts_a_name(rich_export):
    assert rich_export.duplicate("Un altro nome").action_name == "Un altro nome"


def test_duplicating_leaves_the_original_alone(rich_export):
    before = list(rich_export.fieldexport_set.values_list("pk", flat=True))
    rich_export.duplicate()
    rich_export.refresh_from_db()
    assert list(rich_export.fieldexport_set.values_list("pk", flat=True)) == before


# ################################### THE DOCUMENT ###################################


def test_the_document_names_everything_instead_of_numbering_it(rich_export):
    document = dump_export(rich_export)
    assert document["flexport_format"] == FORMAT_VERSION
    assert document["export"]["model"] == ["testapp", "appezzamento"]
    assert document["export"]["styles"]["field"] == "Header"
    assert document["export"]["groups"] == ["Cantina"]
    assert [sheet["sheet_name"] for sheet in document["sheets"]] == ["Dati", "Altro"]
    assert document["fields"][0]["sheet"] == "Dati"
    # no primary key anywhere: that is what makes it portable
    assert "pk" not in str(document)


def test_the_document_can_be_read_back_into_an_identical_export(rich_export):
    document = dump_export(rich_export)
    rebuilt, report = load_export(document)
    assert report["errors"] == []
    rebuilt_document = dump_export(rebuilt)
    # the action name is the only thing that has to differ, and it does not here
    assert rebuilt_document["export"] == document["export"]
    assert rebuilt_document["sheets"] == document["sheets"]
    assert rebuilt_document["fields"] == document["fields"]


def test_reading_it_back_twice_makes_two_exports(rich_export):
    document = dump_export(rich_export)
    load_export(document)
    load_export(document)
    assert Export.objects.filter(action_name="Riepilogo").count() == 3


def test_replacing_reuses_the_export_with_the_same_name(rich_export):
    document = dump_export(rich_export)
    rebuilt, _report = load_export(document, replace=True)
    assert rebuilt.pk == rich_export.pk
    assert Export.objects.filter(action_name="Riepilogo").count() == 1
    assert rebuilt.fieldexport_set.count() == len(document["fields"])


def test_a_missing_style_is_a_warning_and_not_a_failure(rich_export):
    document = dump_export(rich_export)
    StyleExport.objects.all().delete()
    rebuilt, report = load_export(document)
    assert rebuilt.style_field is None
    assert any("Style not found" in str(item) for item in report["warnings"])


def test_a_missing_group_is_a_warning(rich_export):
    document = dump_export(rich_export)
    Group.objects.all().delete()
    rebuilt, report = load_export(document)
    assert rebuilt.groups.count() == 0
    assert any("Group not found" in str(item) for item in report["warnings"])


def test_a_model_that_does_not_exist_here_is_refused(rich_export):
    document = dump_export(rich_export)
    document["export"]["model"] = ["inesistente", "cosa"]
    with pytest.raises(ValueError):
        load_export(document)


def test_an_unknown_format_is_refused(rich_export):
    document = dump_export(rich_export)
    document["flexport_format"] = 99
    assert inspect_document(document)["errors"]
    with pytest.raises(ValueError):
        load_export(document)


def test_inspecting_counts_what_would_be_created(rich_export):
    report = inspect_document(dump_export(rich_export))
    assert report["sheets"] == 2
    assert report["fields"] == 4
    assert report["errors"] == []


def test_inspecting_writes_nothing(rich_export):
    before = Export.objects.count()
    inspect_document(dump_export(rich_export))
    assert Export.objects.count() == before


# ################################ COMMANDS AND ADMIN ################################


def test_the_export_command_writes_the_document(rich_export, tmp_path, capsys):
    import json as jsonlib

    from django.core.management import call_command

    target = tmp_path / "config.json"
    call_command("flexport_export_config", rich_export.pk, "--output", str(target))
    document = jsonlib.loads(target.read_text())
    assert document["export"]["action_name"] == "Riepilogo"


def test_the_export_command_refuses_an_unknown_export():
    from django.core.management import call_command
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("flexport_export_config", 999999)


def test_the_import_command_builds_the_export(rich_export, tmp_path):
    import json as jsonlib

    from django.core.management import call_command

    target = tmp_path / "config.json"
    target.write_text(jsonlib.dumps(dump_export(rich_export), default=str))
    Export.objects.all().delete()
    call_command("flexport_import_config", str(target), verbosity=0)
    assert Export.objects.filter(action_name="Riepilogo").count() == 1


def test_the_import_command_can_try_without_writing(rich_export, tmp_path):
    import json as jsonlib

    from django.core.management import call_command

    target = tmp_path / "config.json"
    target.write_text(jsonlib.dumps(dump_export(rich_export), default=str))
    before = Export.objects.count()
    call_command("flexport_import_config", str(target), "--dry-run", verbosity=0)
    assert Export.objects.count() == before


def test_the_import_command_refuses_a_missing_file(tmp_path):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("flexport_import_config", str(tmp_path / "assente.json"))


@pytest.fixture
def superuser(django_user_model):
    return django_user_model.objects.create_superuser(username="root", password="x")


def test_the_admin_action_duplicates(client, superuser, rich_export):
    from django.urls import reverse

    client.force_login(superuser)
    client.post(
        reverse("admin:flexport_export_changelist"),
        {"action": "duplicate_exports", "_selected_action": [rich_export.pk]},
    )
    assert Export.objects.filter(action_name="Riepilogo (copy)").exists()


def test_the_admin_action_downloads_the_document(client, superuser, rich_export):
    import json as jsonlib

    from django.urls import reverse

    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_changelist"),
        {"action": "download_configuration", "_selected_action": [rich_export.pk]},
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert jsonlib.loads(response.content)["export"]["action_name"] == "Riepilogo"


def test_the_import_screen_renders(client, superuser):
    from django.urls import reverse

    client.force_login(superuser)
    response = client.get(reverse("admin:flexport_export_import_configuration"))
    assert response.status_code == 200
    assert "Configuration file" in response.content.decode()


def test_the_import_screen_reports_before_writing(client, superuser, rich_export):
    import io as iolib
    import json as jsonlib

    from django.urls import reverse

    document = jsonlib.dumps(dump_export(rich_export), default=str).encode()
    client.force_login(superuser)
    before = Export.objects.count()
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(document), "dry_run": "1"},
    )
    assert response.status_code == 200
    assert Export.objects.count() == before


def test_the_import_screen_creates_the_export(client, superuser, rich_export):
    import io as iolib
    import json as jsonlib

    from django.urls import reverse

    document = jsonlib.dumps(dump_export(rich_export), default=str).encode()
    Export.objects.all().delete()
    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(document)},
    )
    assert response.status_code == 302
    assert Export.objects.filter(action_name="Riepilogo").exists()


def test_the_import_screen_refuses_rubbish(client, superuser):
    import io as iolib

    from django.urls import reverse

    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(b"non json")},
    )
    assert response.status_code == 200


def test_an_old_document_still_finds_its_header_style(rich_export):
    """
    Documents written before the two targets carried the header style under
    "model". They are still read, and written back under "field".
    """
    document = dump_export(rich_export)
    document["export"]["styles"] = {"model": "Header", "column": None}
    for entry in document["fields"]:
        entry["styles"] = {"model": "Header", "column": None}
    document["export"]["action_name"] = "Vecchio"

    rebuilt, _report = load_export(document)
    assert rebuilt.style_field.name == "Header"
    assert all(field.style_field.name == "Header" for field in rebuilt.fieldexport_set.all())
    assert "model" not in dump_export(rebuilt)["export"]["styles"]


# ################################ THE SHAPE OF A FILE ################################


@pytest.mark.parametrize("payload", [[], "x", 1, None, True, {"export": {"model": 5}}])
def test_a_document_that_is_not_a_configuration_is_refused_and_does_not_raise(payload):
    """
    Measured before the guard: a bare list, a string, a number and null all raised
    AttributeError, and an export whose model is a number raised TypeError. Both
    reach the import screen straight from a file somebody picked.
    """
    from flexport.config_io import documents_of

    try:
        documents = documents_of(payload)
    except ValueError:
        return
    assert [inspect_document(document)["errors"] for document in documents] != [[]]


def test_the_file_a_multiple_download_writes_is_a_list_and_comes_back(rich_export):
    """
    Downloading the configuration of two or more exports writes a list, so the file
    this very package produces was not readable by the screen that reads files.
    """
    from flexport.config_io import documents_of, load_documents

    document = dump_export(rich_export)
    Export.objects.all().delete()
    exports, report = load_documents(documents_of([document, document]))
    assert len(exports) == 2
    assert report["fields"] == 2 * len(document["fields"])


def test_a_refused_document_leaves_none_of_the_others_behind(rich_export):
    """Half an import is worse than no import: the whole file is one transaction."""
    from flexport.config_io import documents_of, load_documents

    good = dump_export(rich_export)
    bad = dump_export(rich_export)
    bad["export"]["model"] = ["nowhere", "nothing"]
    Export.objects.all().delete()
    with pytest.raises(ValueError):
        load_documents(documents_of([good, bad]))
    assert Export.objects.count() == 0


def test_the_import_screen_answers_a_list_of_exports(client, superuser, rich_export):
    import io as iolib
    import json as jsonlib

    from django.urls import reverse

    document = dump_export(rich_export)
    payload = jsonlib.dumps([document, document], default=str).encode()
    Export.objects.all().delete()
    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(payload)},
    )
    assert response.status_code in (200, 302)
    assert Export.objects.count() == 2


@pytest.mark.parametrize("body", [b"[]", b'"x"', b"1", b"null", b'{"export": {"model": 5}}'])
def test_the_import_screen_never_answers_a_server_error(client, superuser, body):
    import io as iolib

    from django.urls import reverse

    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(body)},
    )
    assert response.status_code == 200
