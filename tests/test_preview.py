"""
Tests for the preview of an export.

The preview is the extraction itself, truncated: it has to show the very file
the extractor writes, headers deduplicated and format forced to a spreadsheet,
without saving anything on the export it previews.
"""

import pytest
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.preview import PREVIEW_MAX_ROWS, PREVIEW_ROWS, _positive_int, preview_records, preview_sheets

pytestmark = pytest.mark.django_db


# ###################################### ROWS ######################################


def test_the_number_of_rows_falls_back_and_is_capped():
    assert _positive_int(None, PREVIEW_ROWS, PREVIEW_MAX_ROWS) == PREVIEW_ROWS
    assert _positive_int("not a number", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == PREVIEW_ROWS
    assert _positive_int("25", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == 25
    assert _positive_int("9999", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == PREVIEW_MAX_ROWS


def test_the_records_come_as_a_list(make_export, appezzamento):
    """A sliced queryset refuses the prefetch the extractor asks for."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    records = preview_records(export, 10)
    assert isinstance(records, list)
    assert appezzamento.pk in [record.pk for record in records]


def test_a_model_that_left_the_code_says_so(make_export, appezzamento):
    from django.contrib.contenttypes.models import ContentType

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    export.model = ContentType.objects.create(app_label="ghost", model="ghost")
    with pytest.raises(LookupError):
        preview_records(export, 10)


# ###################################### SHEETS ######################################


def test_the_preview_shows_the_headers_and_the_rows(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [("None", "codice", "CODICE"), ("None", "tipo", "TIPO")],
        sheet_name="Dati",
    )
    sheets = preview_sheets(export, 10)
    assert len(sheets) == 1
    assert sheets[0]["name"] == "Dati"
    assert sheets[0]["headers"] == ["CODICE", "TIPO"]
    assert ["AP-2025", "A"] in sheets[0]["rows"]
    assert sheets[0]["records_read"] == 2


def test_the_preview_reads_at_most_the_rows_it_was_asked_for(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    assert preview_sheets(export, 1)[0]["records_read"] == 1


def test_the_preview_leaves_the_export_alone(make_export, appezzamento):
    """The format is forced on a copy in memory, and nothing is written down."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="zip")
    preview_sheets(export, 10)
    export.refresh_from_db()
    assert export.file_type == "zip"


def test_the_preview_of_a_geographic_export_is_still_a_table(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="kml")
    sheets = preview_sheets(export, 10)
    assert sheets[0]["headers"] == ["CODICE"]


def test_the_preview_shows_the_headers_the_file_would_carry(make_export, appezzamento):
    """Two columns asking for the same name are renamed, and the preview says so."""
    export = make_export(
        Appezzamento,
        [("None", "codice", "STESSO"), ("None", "tipo", "STESSO")],
    )
    assert preview_sheets(export, 10)[0]["headers"] == ["STESSO A", "STESSO B"]


def test_an_empty_cell_stays_empty(make_export, appezzamento):
    """The plot of the year before carries no planting date."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE"), ("None", "data_impianto", "DATA")])
    rows = preview_sheets(export, 10)[0]["rows"]
    empty = [row for row in rows if row[0] == "AP-2024"]
    assert empty and empty[0][1] == ""


# ###################################### THE PAGE ######################################


def test_the_page_shows_the_rows(client, admin_user, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(admin_user)
    response = client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code == 200
    body = response.content.decode()
    assert "AP-2025" in body
    assert "CODICE" in body


def test_the_page_reports_a_configuration_that_cannot_be_produced(client, admin_user, make_export, appezzamento):
    from django.contrib.contenttypes.models import ContentType

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    export.model = ContentType.objects.create(app_label="ghost", model="ghost")
    export.save()
    client.force_login(admin_user)
    response = client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code == 200
    assert "Traceback" in response.content.decode()


def test_the_page_is_not_open_to_anybody(client, make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    outsider = django_user_model.objects.create_user(username="outsider", password="x")
    client.force_login(outsider)
    response = client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code in (302, 403)


def test_the_change_form_carries_the_link_to_the_preview(client, admin_user, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(admin_user)
    body = client.get(reverse("admin:flexport_export_change", args=[export.pk])).content.decode()
    assert reverse("admin:flexport_export_preview", args=[export.pk]) in body


# ############################## OPENING WHOLE OR SHORT ##############################


def test_an_export_at_its_defaults_opens_short(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")], depth=3)
    assert export.has_advanced_settings is False


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("file_type", "pdf"),
        ("description", "qualcosa"),
        ("depth", 5),
        ("active", False),
    ],
)
def test_anything_hidden_off_its_default_opens_the_page_whole(make_export, appezzamento, attribute, value):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    setattr(export, attribute, value)
    export.save()
    assert export.has_advanced_settings is True


def test_a_style_of_its_own_opens_the_page_whole(make_export, appezzamento):
    from flexport.models import StyleExport

    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.style_column = StyleExport.objects.create(name="Mine")
    export.save()
    assert export.has_advanced_settings is True


def test_a_chosen_group_opens_the_page_whole(make_export, appezzamento):
    from django.contrib.auth.models import Group

    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.groups.add(Group.objects.create(name="Cantina"))
    assert export.has_advanced_settings is True


def test_an_export_not_saved_yet_opens_short():
    from flexport.models import Export

    assert Export().has_advanced_settings is False


def test_the_change_form_tells_the_page_how_to_open(client, admin_user, make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    client.force_login(admin_user)
    url = reverse("admin:flexport_export_change", args=[export.pk])
    assert "window.flexportAdvanced = false" in client.get(url).content.decode()

    export.description = "questa esportazione ha una descrizione"
    export.save()
    assert "window.flexportAdvanced = true" in client.get(url).content.decode()


# ###################################### PERMISSIONS ######################################


def _staff_who_can_read_exports(django_user_model):
    """Somebody who may open the export screens and nothing else."""
    from django.contrib.auth.models import Permission

    user = django_user_model.objects.create_user(username="reader", password="x", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="view_export", content_type__app_label="flexport"))
    return user


def test_reading_an_export_is_not_reading_what_it_exports(client, django_user_model, make_export, appezzamento):
    """The page shows records of another model entirely, so it asks for that model too."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    client.force_login(_staff_who_can_read_exports(django_user_model))
    response = client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code == 403


def test_the_permission_on_the_exported_model_opens_the_page(client, django_user_model, make_export, appezzamento):
    from django.contrib.auth.models import Permission

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    user = _staff_who_can_read_exports(django_user_model)
    user.user_permissions.add(Permission.objects.get(codename="view_appezzamento", content_type__app_label="testapp"))
    client.force_login(user)
    response = client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code == 200
    assert "AP-2025" in response.content.decode()


def test_the_traceback_is_for_the_superuser_alone(client, admin_user, django_user_model, make_export, appezzamento):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    export.model = ContentType.objects.create(app_label="ghost", model="ghost")
    export.save()
    url = reverse("admin:flexport_export_preview", args=[export.pk])

    client.force_login(admin_user)
    assert "Traceback" in client.get(url).content.decode()

    reader = _staff_who_can_read_exports(django_user_model)
    reader.user_permissions.add(
        Permission.objects.get(codename="view_appezzamento", content_type__app_label="testapp")
    )
    client.force_login(reader)
    body = client.get(url).content.decode()
    assert "Traceback" not in body
    assert "LookupError" in body


def test_an_id_that_is_not_a_number_is_not_a_server_error(client, admin_user):
    """It used to raise ValueError from get_object_or_404, which is a 500 per request."""
    client.force_login(admin_user)
    assert client.get("/admin/flexport/export/abc/preview/").status_code in (302, 404)


# ###################################### CAPS AND SHEETS ######################################


def test_the_preview_never_shows_more_than_its_cap(make_export, appezzamento, monkeypatch):
    """A relation that multiplies the rows must not turn the page into a book."""
    import datetime

    from tests.testapp.models import Trattamento

    from flexport import preview as preview_module

    for number in range(30):
        Trattamento.objects.create(appezzamento=appezzamento, data=datetime.date(2025, 6, 1), prodotto="P%d" % number)
    monkeypatch.setattr(preview_module, "PREVIEW_MAX_OUTPUT", 5)

    export = make_export(
        Appezzamento,
        [("None", "codice", "CODICE"), ("None.trattamenti_rel", "prodotto", "PRODOTTO")],
    )
    rows = preview_sheets(export, 10)[0]["rows"]
    assert len(rows) == 5


def test_the_preview_shows_every_sheet(make_export, appezzamento):
    from flexport.models import FieldExport, SheetExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")], sheet_name="Primo")
    second = SheetExport.objects.create(export=export, order=2, sheet_name="Secondo")
    FieldExport.objects.create(export=export, sheet=second, order=10, model="None", field="tipo", field_header="TIPO")

    sheets = preview_sheets(export, 10)
    assert [sheet["name"] for sheet in sheets] == ["Primo", "Secondo"]
    assert sheets[0]["headers"] == ["CODICE"]
    assert sheets[1]["headers"] == ["TIPO"]


def test_two_sheets_asking_for_one_name_stay_two(make_export, appezzamento):
    """A workbook cannot hold two sheets under one name: the first used to vanish."""
    from flexport.models import FieldExport, SheetExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")], sheet_name="Dati")
    twin = SheetExport.objects.create(export=export, order=2, sheet_name="Dati")
    FieldExport.objects.create(export=export, sheet=twin, order=10, model="None", field="tipo", field_header="TIPO")

    sheets = preview_sheets(export, 10)
    assert len(sheets) == 2
    assert sheets[0]["headers"] == ["CODICE"]
    assert sheets[1]["headers"] == ["TIPO"]
    assert sheets[0]["name"] != sheets[1]["name"]


def test_a_sheet_without_columns_does_not_sink_the_export(make_export, appezzamento):
    """Every export starts like this: the add form only offers the sheets."""
    from flexport.models import SheetExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")], sheet_name="Pieno")
    SheetExport.objects.create(export=export, order=2, sheet_name="Vuoto")

    sheets = preview_sheets(export, 10)
    assert [sheet["name"] for sheet in sheets] == ["Pieno"]


def test_the_preview_does_not_change_the_export_it_was_handed(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="kml")
    preview_sheets(export, 10)
    assert export.file_type == "kml", "l'istanza del chiamante e' stata modificata"


# ################################# NOTHING TO SHOW #################################


@pytest.mark.django_db
def test_an_empty_table_is_explained_and_not_answered_with_a_bare_404(admin_client, make_export):
    """
    The extractor says "nothing came out" by raising Http404. Letting that reach
    the browser shows a bare 404, which reads as a broken page while the truth is
    usually that the table is empty and the configuration is perfectly fine.
    """
    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert not Appezzamento.objects.exists()

    response = admin_client.get(reverse("admin:flexport_export_preview", args=[export.pk]))
    assert response.status_code == 200
    assert b"no records yet" in response.content


@pytest.mark.django_db
def test_the_message_points_at_the_missing_records(make_export):
    from flexport.preview import explain_empty

    export = make_export(Appezzamento, [("None", "codice", "C")])
    assert "records" in explain_empty(export)


@pytest.mark.django_db
def test_an_export_without_columns_is_told_apart_from_an_empty_table(make_export, appezzamento):
    """Two different things to fix, so they must not read the same."""
    from flexport.preview import explain_empty

    export = make_export(Appezzamento, [])
    assert "columns" in explain_empty(export)


# ############################# WHEN THE EXPLANATION FAILS #############################


def test_the_explanation_of_an_empty_preview_never_becomes_a_server_error():
    """
    explain_empty is called inside the handler of the 404 the extractor raises, and
    it counts the records of a model of the host project. A DAL manager of the host project
    refuses to count outside its own context, and letting that out turns a page
    that had something to say into a server error.
    """
    from flexport.preview import explain_empty

    class Manager:
        def exists(self):
            raise RuntimeError("no context params here")

    class Model:
        _default_manager = Manager()

    class Columns:
        def exists(self):
            return True

    class ContentType:
        def model_class(self):
            return Model

    class Export:
        model = ContentType()
        fieldexport_set = Columns()

    assert "%s" % explain_empty(Export()) != ""


def test_the_number_of_rows_falls_back_on_anything_that_is_not_positive():
    """``?rows=-5`` used to show one row instead of ten: max(1, ...) is not a default."""
    assert _positive_int("-5", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == PREVIEW_ROWS
    assert _positive_int("0", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == PREVIEW_ROWS
    assert _positive_int("1", PREVIEW_ROWS, PREVIEW_MAX_ROWS) == 1
