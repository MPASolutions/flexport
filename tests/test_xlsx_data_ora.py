"""
Una data e ora con fuso orario in un xlsx.

Un foglio di calcolo non ha fusi orari: pandas rifiuta di scrivere un valore con
fuso e l'export intero falliva. Il valore esce nell'ora locale del progetto, come
lo legge chi apre il file.
"""

import datetime
import io

import openpyxl
import pytest
from django.test import override_settings
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db


def _celle(export, istanze) -> list[tuple]:
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=istanze)
    return list(openpyxl.load_workbook(io.BytesIO(buffer.getvalue())).active.iter_rows(values_only=True))


@override_settings(TIME_ZONE="Europe/Rome")
def test_una_data_e_ora_con_fuso_esce_nell_ora_locale(make_export, appezzamento):
    appezzamento.visita = datetime.datetime(2026, 1, 15, 23, 30, tzinfo=datetime.UTC)
    export = make_export(Appezzamento, [("None", "codice", "Codice"), ("None", "visita", "Visita")])

    righe = _celle(export, [appezzamento])

    assert righe == [("Codice", "Visita"), ("AP-2025", datetime.datetime(2026, 1, 16, 0, 30))]


def test_una_data_e_ora_senza_fuso_resta_com_e(make_export, appezzamento):
    appezzamento.visita = datetime.datetime(2026, 1, 15, 23, 30)
    export = make_export(Appezzamento, [("None", "visita", "Visita")])

    righe = _celle(export, [appezzamento])

    assert righe == [("Visita",), (datetime.datetime(2026, 1, 15, 23, 30),)]


@override_settings(TIME_ZONE="Europe/Rome")
def test_una_colonna_con_e_senza_valori_si_scrive(make_export, appezzamento):
    vuoto = Appezzamento.objects.create(codice="AP-VUOTO")
    vuoto.visita = None
    appezzamento.visita = datetime.datetime(2026, 7, 1, 8, 0, tzinfo=datetime.UTC)
    export = make_export(Appezzamento, [("None", "visita", "Visita")])

    # an empty row at the end is not written at all: the empty one goes first
    righe = _celle(export, [vuoto, appezzamento])

    assert righe == [("Visita",), (None,), (datetime.datetime(2026, 7, 1, 10, 0),)]


@pytest.fixture
def modello_html():
    from flexport.models import ExportTemplate

    template = ExportTemplate.objects.create(name="tabella")
    template.template.name = "flexport_test_table.html"
    template.save()
    return template


@override_settings(TIME_ZONE="Europe/Rome")
def test_l_html_resta_come_prima(make_export, appezzamento, modello_html, tmp_path):
    appezzamento.visita = datetime.datetime(2026, 1, 15, 23, 30, tzinfo=datetime.UTC)
    export = make_export(Appezzamento, [("None", "visita", "Visita")], file_type="html", template=modello_html)
    target = tmp_path / "export.html"

    export.extractor(filepath=str(target), qs=[appezzamento])

    # the very text flexport main writes: the template shows the value as Django renders it
    assert "<td>Jan. 16, 2026, 12:30 a.m.</td>" in target.read_text()


def test_una_cella_vuota_in_una_colonna_di_data_e_ora_con_lo_stile_di_serie(make_export, appezzamento):
    from django.core.management import call_command

    call_command("flexport_init_styles", "--set-defaults", stdout=io.StringIO())
    vuoto = Appezzamento.objects.create(codice="AP-VUOTO")
    vuoto.visita = None
    appezzamento.visita = datetime.datetime(2026, 7, 1, 8, 0)
    export = make_export(Appezzamento, [("None", "visita", "Visita")])

    righe = _celle(export, [vuoto, appezzamento])

    assert righe == [("Visita",), (None,), (datetime.datetime(2026, 7, 1, 8, 0),)]
