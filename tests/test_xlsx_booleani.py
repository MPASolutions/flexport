"""
I booleani di un xlsx come "Sì" e "No" tradotti, con FLEXPORT_XLSX_BOOLEAN_LABELS.

Senza l'impostazione il foglio riceve i valori logici, come sempre.
"""

import io

import openpyxl
import pytest
from django.test import override_settings
from django.utils import translation
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db


def _celle(export, qs) -> list[tuple]:
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=qs)
    return list(openpyxl.load_workbook(io.BytesIO(buffer.getvalue())).active.iter_rows(values_only=True))


def test_senza_impostazione_restano_valori_logici(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "attivo", "Attivo")])

    assert _celle(export, Appezzamento.objects.filter(pk=appezzamento.pk)) == [("Attivo",), (True,)]


@override_settings(FLEXPORT_XLSX_BOOLEAN_LABELS=True)
def test_con_impostazione_si_e_no_nella_lingua_attiva(make_export, appezzamento):
    Appezzamento.objects.filter(pk=appezzamento.prev_year_id).update(attivo=False)
    export = make_export(Appezzamento, [("None", "codice", "Codice"), ("None", "attivo", "Attivo")])

    with translation.override("it"):
        righe = _celle(export, Appezzamento.objects.filter(codice__in=["AP-2024", "AP-2025"]).order_by("codice"))

    assert righe == [("Codice", "Attivo"), ("AP-2024", "No"), ("AP-2025", "Sì")]


@override_settings(FLEXPORT_XLSX_BOOLEAN_LABELS=True)
def test_il_csv_non_cambia(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "attivo", "Attivo")], file_type="csv")

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))

    assert buffer.getvalue().decode("utf-8").split("\r\n")[:2] == ["Attivo", "True"]
