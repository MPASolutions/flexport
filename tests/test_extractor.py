"""
End to end tests of the extractor, one per output format and per kind of input.

They are the regression net: any change to the pipeline has to keep producing
the same columns, the same rows and a file the corresponding reader accepts.
"""

import io
import os

import pandas as pd
import pytest
from django.conf import settings
from django.http import Http404
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db

needs_gis = pytest.mark.skipif(not getattr(settings, "HAS_GIS", False), reason="django.contrib.gis is not available")


def _read_xlsx(buffer):
    buffer.seek(0)
    return pd.read_excel(buffer)


# ##################################### XLSX #####################################


def test_xlsx_produces_the_configured_columns(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [("None", "codice", "CODICE"), ("None.fornitore", "ragione_sociale", "FORNITORE")],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    frame = _read_xlsx(buffer)
    assert list(frame.columns) == ["CODICE", "FORNITORE"]
    assert "AP-2025" in list(frame["CODICE"])


def test_xlsx_orders_the_columns_by_the_configured_order(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "tipo", "field_header": "SECONDA", "order": 20},
            {"model": "None", "field": "codice", "field_header": "PRIMA", "order": 10},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert list(_read_xlsx(buffer).columns) == ["PRIMA", "SECONDA"]


def test_xlsx_renames_colliding_headers_instead_of_failing(make_export, appezzamento):
    """Two different paths ending on the same label would produce twin columns."""
    export = make_export(
        Appezzamento,
        [("None.scheda", "note", ""), ("None.trattamenti_rel", "note", "")],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert list(_read_xlsx(buffer).columns) == ["Notes A", "Notes B"]


def test_xlsx_writes_one_sheet_per_configured_sheet(make_export, appezzamento):
    from flexport.models import FieldExport, SheetExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    second = SheetExport.objects.create(export=export, order=2, sheet_name="Altro")
    FieldExport.objects.create(export=export, sheet=second, order=10, model="None", field="tipo", field_header="TIPO")
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    buffer.seek(0)
    sheets = pd.read_excel(buffer, sheet_name=None)
    assert set(sheets) == {"Dati", "Altro"}
    assert list(sheets["Altro"].columns) == ["TIPO"]


def test_xlsx_multiplies_the_rows_on_a_multi_valued_property(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE"), ("None", "trattamenti", "")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    frame = _read_xlsx(buffer)
    assert list(frame.columns) == ["CODICE", "Data", "Prodotto"]
    assert len(frame) == 2


def test_xlsx_expands_every_concrete_field_when_the_field_is_empty(make_export, appezzamento):
    export = make_export(Appezzamento, [("None.fornitore", "", "")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert list(_read_xlsx(buffer).columns) == ["ID", "Company name", "Winery"]


def test_xlsx_writes_to_a_filesystem_path(make_export, appezzamento, tmp_path):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    target = tmp_path / "export.xlsx"
    export.extractor(filepath=str(target))
    assert target.exists() and target.stat().st_size > 0


def test_xlsx_overwrites_an_existing_file(make_export, appezzamento, tmp_path):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    target = tmp_path / "export.xlsx"
    target.write_bytes(b"vecchio contenuto")
    export.extractor(filepath=str(target))
    assert target.read_bytes()[:2] == b"PK"


# ###################################### XLS ######################################


def test_xls_reports_that_pandas_dropped_the_legacy_writer(make_export, appezzamento, tmp_path):
    """
    pandas removed the xlwt engine in 2.0, so an export configured as xls cannot
    be produced any more. The message has to say that, not leak a pandas error.
    """
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="xls")
    with pytest.raises(Exception, match="xls"):
        export.extractor(filepath=str(tmp_path / "export.xls"))


# ############################### QUERYSET FLAVOURS ###############################


def test_a_plain_python_list_is_accepted(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=[appezzamento])
    assert list(_read_xlsx(buffer)["CODICE"]) == ["AP-2025"]


def test_an_empty_queryset_produces_no_file(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    with pytest.raises(Http404):
        export.extractor(filepath=io.BytesIO(), qs=Appezzamento.objects.none())


def test_without_a_queryset_the_whole_table_is_read(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert len(_read_xlsx(buffer)) == Appezzamento.objects.count()


def test_the_default_queryset_is_capped_by_the_setting(make_export, appezzamento, settings):
    settings.FLEXPORT_DEFAULT_QUERYSET_LIMIT = 1
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert len(_read_xlsx(buffer)) == 1


# ##################################### HTML #####################################


@pytest.fixture
def html_template():
    from flexport.models import ExportTemplate

    template = ExportTemplate.objects.create(name="tabella")
    template.template.name = "flexport_test_table.html"
    template.save()
    return template


def test_html_renders_the_configured_template(make_export, appezzamento, html_template, tmp_path):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="html", template=html_template)
    target = tmp_path / "export.html"
    export.extractor(filepath=str(target))
    body = target.read_text()
    assert "<th>CODICE</th>" in body
    assert "AP-2025" in body


def test_pdf_returns_a_pdf_response(make_export, appezzamento, html_template):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="pdf", template=html_template)
    response = export.extractor(filepath="export")
    assert response["Content-Type"] == "application/pdf"
    assert response.content[:4] == b"%PDF"


# ################################### GEOGRAPHIC ###################################


@pytest.fixture
def rilievo():
    """An unsaved survey: the geographic branch never needs the database."""
    from django.contrib.gis.geos import Point
    from tests.testapp.models import Rilievo

    return Rilievo(pk=1, codice="RIL-1", note="prima", geo=Point(11.5, 46.5, srid=4326))


@needs_gis
@pytest.mark.usefixtures("geo_libs")
@pytest.mark.parametrize(
    "file_type,marker",
    [
        ("geojson", b'"type"'),
        ("gpkg", b"SQLite format 3"),
        ("kml", b"<kml"),
        ("gml", b"<ogr:FeatureCollection"),
    ],
)
def test_geographic_formats_are_written(make_export, rilievo, tmp_path, file_type, marker):
    from tests.testapp.models import Rilievo

    export = make_export(
        Rilievo,
        [("None", "codice", "CODICE"), ("None", "geo", "")],
        file_type=file_type,
    )
    target = tmp_path / ("export." + file_type)
    export.extractor(filepath=str(target), qs=[rilievo])
    assert marker in target.read_bytes()


@needs_gis
@pytest.mark.usefixtures("geo_libs")
def test_shapefile_is_zipped(make_export, rilievo, tmp_path):
    from tests.testapp.models import Rilievo

    export = make_export(Rilievo, [("None", "codice", "CODICE"), ("None", "geo", "")], file_type="zip")
    target = tmp_path / "export.zip"
    export.extractor(filepath=str(target), qs=[rilievo], internal_zip_filename="rilievi.zip")
    assert target.read_bytes()[:2] == b"PK"


@needs_gis
@pytest.mark.usefixtures("geo_libs")
def test_a_geographic_export_without_a_geometry_column_is_refused(make_export, rilievo, tmp_path):
    from tests.testapp.models import Rilievo

    export = make_export(Rilievo, [("None", "codice", "CODICE")], file_type="geojson")
    with pytest.raises(Http404):
        export.extractor(filepath=str(tmp_path / "export.geojson"), qs=[rilievo])


# ################################### FILE NAME ###################################


def test_get_filename_renders_the_django_template(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")], file_name="dati_{% now 'Y' %}")
    import datetime

    assert export.get_filename() == "dati_%s.xlsx" % datetime.date.today().year


def test_get_filename_appends_the_file_type(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "C")], file_name="statico")
    assert export.get_filename() == "statico.xlsx"


def test_an_unknown_file_type_is_refused(make_export, appezzamento, tmp_path):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    export.file_type = "sconosciuto"
    export.save()
    with pytest.raises(Exception):
        export.extractor(filepath=str(tmp_path / "export.bin"))


def test_the_temporary_file_is_removed_before_writing(make_export, appezzamento, tmp_path):
    """A stale file with the same name must not survive the new extraction."""
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    target = tmp_path / "export.xlsx"
    target.write_bytes(b"x" * 5000)
    export.extractor(filepath=str(target))
    assert os.path.getsize(target) != 5000


# ################################# EVERY FIELD MODE #################################


def test_every_field_uses_one_header_per_column(make_export, appezzamento):
    """
    A single configured header repeated on every column used to come out as
    "ANAGRAFICA A", "ANAGRAFICA B": each column now names itself.
    """
    export = make_export(Appezzamento, [("None.fornitore", "", "ANAGRAFICA")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert list(_read_xlsx(buffer).columns) == ["ID", "Company name", "Winery"]


def test_every_field_can_leave_columns_out(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [{"model": "None.fornitore", "field": "", "field_header": "", "all_fields_exclude": "id, cantina_id"}],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert list(_read_xlsx(buffer).columns) == ["Company name"]


def test_every_field_accepts_the_field_name_as_well_as_the_column_name(make_export, appezzamento):
    """A foreign key is stored as cantina_id but a human writes cantina."""
    export = make_export(
        Appezzamento,
        [{"model": "None.fornitore", "field": "", "field_header": "", "all_fields_exclude": "cantina"}],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert "Winery" not in list(_read_xlsx(buffer).columns)


def test_every_field_on_the_base_model(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "", "")])
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    columns = list(_read_xlsx(buffer).columns)
    assert "Code" in columns
    assert "Surface" in columns


def test_the_model_reports_the_every_field_mode(make_export, appezzamento):
    from flexport.models import FieldExport

    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "codice", "field_header": "C"},
            {"model": "None.fornitore", "field": "", "field_header": "", "all_fields_exclude": " id , nome "},
        ],
    )
    rows = list(FieldExport.objects.filter(export=export).order_by("order"))
    assert rows[0].is_every_field is False
    assert rows[1].is_every_field is True
    assert rows[1].excluded_field_names() == ["id", "nome"]


# ############################# COLUMNS ACROSS RECORDS #############################


def test_a_dict_property_may_bring_new_keys_on_a_later_record(make_export, appezzamento, monkeypatch):
    """
    The columns are the union of what every record carries, not what the first
    one happened to have. Reading them off the first record alone ended in
    "Length mismatch: Expected axis has 4 elements, new values have 2".
    """
    other = Appezzamento.objects.create(codice="AP-OTHER", tipo="B")
    values = {
        appezzamento.pk: {"alt": 250, "pend": 12},
        other.pk: {"alt": 300, "pend": 8, "esposizione": "sud"},
    }
    monkeypatch.setattr(Appezzamento, "misure", property(lambda self: values[self.pk]), raising=False)

    export = make_export(Appezzamento, [("None", "codice", "CODICE"), ("None", "misure", "")])
    buffer = io.BytesIO()
    export.extractor(
        filepath=buffer,
        qs=Appezzamento.objects.filter(pk__in=[appezzamento.pk, other.pk]).order_by("pk"),
    )
    frame = _read_xlsx(buffer)

    assert set(frame.columns) == {"CODICE", "Alt", "Pend", "Esposizione"}
    first = frame[frame["CODICE"] == "AP-2025"].iloc[0]
    assert pd.isna(first["Esposizione"])
    second = frame[frame["CODICE"] == "AP-OTHER"].iloc[0]
    assert second["Esposizione"] == "sud"


def test_a_column_cannot_reach_beyond_the_attributes_of_its_model(make_export, appezzamento):
    """
    A dotted path used to walk anywhere: the settings module, and the secret key
    with it. One attribute of one model is all a column names.
    """
    import io

    import openpyxl

    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "_meta.app_config.models_module.settings.SECRET_KEY", "field_header": "LEAK"},
            {"model": "None", "field": "_meta", "field_header": "META"},
            {"model": "None", "field": "codice", "field_header": "CODICE"},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    assert sheet["A2"].value is None
    assert sheet["B2"].value is None
    # the column that names a real field still works
    assert sheet["C2"].value == "AP-2025"
