"""
Il permesso si scrive app_label.codename, la forma che has_perm legge.

Un codename senza applicazione o con uno spazio in coda rifiuterebbe tutti tranne
i superuser, che di solito sono proprio chi configura e non se ne accorge. La
forma si controlla nei form e nei documenti importati; un codename che il progetto
non ha passa la forma e viene segnalato con un avviso.
"""

import pytest
from django.contrib import admin
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from tests.testapp.models import Appezzamento

from flexport.admin import ExportAdmin
from flexport.config_io import dump_export, inspect_document
from flexport.forms import ExportForm, FieldExportForm
from flexport.models import Export
from flexport.utils import unknown_permissions

pytestmark = pytest.mark.django_db


def _dati_export(content_type, permesso: str) -> dict:
    return {
        "action_name": "Excel",
        "file_name": "excel",
        "file_type": "xlsx",
        "app_label": "testapp",
        "model": content_type(Appezzamento).pk,
        "depth": 3,
        "active": True,
        "permission": permesso,
    }


@pytest.mark.parametrize("permesso", ["senza punto", "view_appezzamento", "testapp.", "a.b.c"])
def test_l_export_rifiuta_un_permesso_scritto_male(content_type, permesso):
    form = ExportForm(data=_dati_export(content_type, permesso))

    assert not form.is_valid()
    assert "permission" in form.errors


@pytest.mark.parametrize("permesso", ["", "testapp.view_appezzamento"])
def test_l_export_accetta_un_permesso_vuoto_o_nella_forma_giusta(content_type, permesso):
    form = ExportForm(data=_dati_export(content_type, permesso))

    assert form.is_valid(), form.errors


def test_la_colonna_rifiuta_un_permesso_scritto_male(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    form = FieldExportForm(
        data={"model": "None", "field": "codice", "permission": "view_appezzamento"},
        export=export,
    )

    assert not form.is_valid()
    assert "permission" in form.errors


def test_la_colonna_rifiuta_un_permesso_scritto_male_anche_su_webix(make_export):
    pytest.importorskip("django_webix")
    from flexport.dwadmin_forms import ExportWebixForm

    form = ExportWebixForm(data={"action_name": "Excel", "permission": "view_appezzamento"})

    assert not form.is_valid()
    assert "permission" in form.errors


@pytest.mark.parametrize("permesso", ["view_appezzamento", "testapp.view_appezzamento "])
def test_un_documento_con_un_permesso_scritto_male_e_rifiutato(make_export, permesso):
    """Un documento non passa dai form, e nemmeno dal loro strip degli spazi."""
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    documento = dump_export(export)
    documento["fields"][0]["permission"] = permesso
    documento["export"]["permission"] = permesso

    assert len(inspect_document(documento)["errors"]) == 2


def test_un_permesso_che_non_esiste_e_segnalato(make_export):
    export = make_export(
        Appezzamento,
        [{"model": "None", "field": "codice", "field_header": "C", "permission": "testapp.vedi_tutto"}],
        permission="testapp.view_appezzamento",
    )

    assert unknown_permissions(export) == ["testapp.vedi_tutto"]


def test_l_admin_di_django_avvisa_del_permesso_che_non_esiste(rf, make_export, django_user_model):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission="testapp.vedi_tutto")
    richiesta = rf.post("/")
    richiesta.user = django_user_model.objects.create_superuser(username="capo", password="x", email="")
    richiesta.session = "sessione"
    richiesta._messages = FallbackStorage(richiesta)

    class _Form:
        instance = export

        def save_m2m(self):
            """Il salvataggio dei molti a molti non c'entra con l'avviso."""

    ExportAdmin(Export, admin.site).save_related(richiesta, _Form(), [], True)

    assert any("testapp.vedi_tutto" in str(messaggio) for messaggio in get_messages(richiesta))
