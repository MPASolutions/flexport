"""
L'intestazione di un xlsx segue la regola delle celle.

Una chiave di dizionario o un'intestazione configurata come "=1+1" usciva come
formula vera. Ora prende l'apostrofo davanti come una cella, con la stessa
regola: di default solo "=" e "{=...}", tutti i prefissi con l'impostazione.
"""

import io

import openpyxl
import pytest
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db


def _intestazione(export) -> openpyxl.cell.Cell:
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=[Appezzamento(codice="AP-1")])
    buffer.seek(0)
    return openpyxl.load_workbook(buffer).active["A1"]


def test_un_intestazione_che_inizia_per_uguale_non_e_una_formula(make_export):
    export = make_export(Appezzamento, [("None", "codice", "=1+1")])

    cella = _intestazione(export)

    assert cella.data_type == "s"
    assert cella.value == "'=1+1"


def test_di_default_le_altre_intestazioni_restano_come_prima(make_export):
    export = make_export(Appezzamento, [("None", "codice", "+39 Codice")])

    assert _intestazione(export).value == "+39 Codice"


def test_con_l_impostazione_vale_per_ogni_prefisso(make_export, settings):
    settings.FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES = True
    export = make_export(Appezzamento, [("None", "codice", "+39 Codice")])

    assert _intestazione(export).value == "'+39 Codice"


def test_chi_vuole_le_formule_le_ha_anche_nell_intestazione(make_export, settings):
    settings.FLEXPORT_XLSX_ALLOW_FORMULAS = True
    export = make_export(Appezzamento, [("None", "codice", "=1+1")])

    assert _intestazione(export).data_type == "f"


def test_lo_stile_dell_intestazione_resta_sulla_colonna_rinominata(make_export):
    from flexport.models import StyleExport

    stile = StyleExport.objects.create(name="Corsivo prova", italic=True)
    export = make_export(
        Appezzamento, [{"model": "None", "field": "codice", "field_header": "=1+1", "style_field": stile}]
    )

    # il corsivo e non il grassetto, che pandas mette da se' a ogni intestazione
    assert _intestazione(export).font.i is True
