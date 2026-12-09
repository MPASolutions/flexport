"""
Una relazione uno a uno letta dal lato inverso, quando il record collegato non c'e'.

Django solleva un'eccezione invece di restituire None: la colonna resta vuota e
l'export non si interrompe.
"""

import io

import openpyxl
import pytest
from tests.testapp.models import Appezzamento, SchedaTecnica

pytestmark = pytest.mark.django_db


def test_un_record_senza_il_collegato_lascia_la_cella_vuota(make_export, appezzamento):
    sola = SchedaTecnica.objects.create(note="scheda senza appezzamento")
    export = make_export(SchedaTecnica, [("None", "note", "Note"), ("None.appezzamento", "codice", "Appezzamento")])

    buffer = io.BytesIO()
    export.extractor(
        filepath=buffer, qs=SchedaTecnica.objects.filter(pk__in=[appezzamento.scheda_id, sola.pk]).order_by("pk")
    )
    righe = list(openpyxl.load_workbook(io.BytesIO(buffer.getvalue())).active.iter_rows(values_only=True))

    assert righe == [("Note", "Appezzamento"), ("scheda 1", "AP-2025"), ("scheda senza appezzamento", None)]
    assert Appezzamento.objects.filter(scheda=sola).count() == 0
