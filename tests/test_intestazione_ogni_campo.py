"""
Una colonna che esporta ogni campo prende le intestazioni dal modello, e quella
scritta a mano non viene mai letta. Le due schermate lo dicono nello stesso modo.
"""

import pytest
from tests.testapp.models import Appezzamento

from flexport.utils import PAIR_SEPARATOR, header_refused_for_every_field


def test_la_regola_parla_solo_quando_serve():
    assert header_refused_for_every_field("codice", "Codice") is None
    assert header_refused_for_every_field("", "") is None
    assert header_refused_for_every_field("", "   ") is None
    assert header_refused_for_every_field(None, "Scritta a mano") is not None


@pytest.mark.django_db
def test_la_schermata_django_rifiuta_l_intestazione(make_export):
    from flexport.forms import FieldExportForm

    export = make_export(Appezzamento, [("None", "codice", "C")])
    form = FieldExportForm(
        data={"model": "None", "field": "", "field_header": "Scritta a mano", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid() is False
    assert "field_header" in form.errors


@pytest.mark.django_db
def test_la_schermata_webix_rifiuta_la_stessa_cosa(make_export):
    pytest.importorskip("django_webix")
    from flexport.dwadmin_forms import FieldExportWebixForm

    export = make_export(Appezzamento, [("None", "codice", "C")])
    form = FieldExportWebixForm(
        data={"model": "None" + PAIR_SEPARATOR, "field_header": "Scritta a mano", "all_fields_exclude": ""},
        export=export,
    )

    assert form.is_valid() is False
    assert "field_header" in form.errors


@pytest.mark.django_db
def test_con_un_attributo_scelto_l_intestazione_resta_libera(make_export):
    pytest.importorskip("django_webix")
    from flexport.dwadmin_forms import FieldExportWebixForm

    export = make_export(Appezzamento, [("None", "codice", "C")])
    form = FieldExportWebixForm(
        data={
            "model": "None" + PAIR_SEPARATOR + "superficie",
            "field_header": "Superficie in ettari",
            "all_fields_exclude": "",
        },
        export=export,
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["field_header"] == "Superficie in ettari"
