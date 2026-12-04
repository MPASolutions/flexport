"""
Il permesso di una colonna: chi non lo ha riceve il file senza quella colonna.

Le altre colonne e le righe restano le stesse: il permesso toglie un dato, non
il file.
"""

import io

import openpyxl
import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.config_io import dump_export, load_export
from flexport.models import Export, FieldExport, SheetExport
from flexport.views import create_extraction

pytestmark = pytest.mark.django_db

COLONNE = [
    ("None", "codice", "Codice"),
    {
        "model": "None",
        "field": "superficie",
        "field_header": "Superficie",
        "permission": "testapp.change_appezzamento",
    },
]


def _intestazioni(contenuto: bytes) -> list[str]:
    foglio = openpyxl.load_workbook(io.BytesIO(contenuto)).active
    return [cella.value for cella in foglio[1]]


def _estrai(export, user) -> bytes:
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.all(), user=user)
    return buffer.getvalue()


def test_chi_non_ha_il_permesso_non_riceve_la_colonna(make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    utente = django_user_model.objects.create_user(username="operatore", password="x")

    assert _intestazioni(_estrai(export, utente)) == ["Codice"]


def test_chi_ha_il_permesso_la_riceve(make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    utente = django_user_model.objects.create_user(username="titolare", password="x")
    utente.user_permissions.add(Permission.objects.get(codename="change_appezzamento"))

    assert _intestazioni(_estrai(export, utente)) == ["Codice", "Superficie"]


def test_un_superuser_la_riceve(make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    capo = django_user_model.objects.create_superuser(username="capo", password="x", email="")

    assert _intestazioni(_estrai(export, capo)) == ["Codice", "Superficie"]


def test_senza_utente_la_colonna_non_esce(make_export, appezzamento):
    """Un'estrazione lanciata senza dire per chi non sa chi leggera' il file."""
    export = make_export(Appezzamento, COLONNE)

    assert _intestazioni(_estrai(export, None)) == ["Codice"]


def test_una_colonna_senza_permesso_resta_di_tutti(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "Codice"), ("None", "superficie", "Superficie")])

    assert _intestazioni(_estrai(export, None)) == ["Codice", "Superficie"]


def test_anche_in_csv(make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE, file_type="csv")
    utente = django_user_model.objects.create_user(username="operatore", password="x")

    assert _estrai(export, utente).decode("utf-8").split("\r\n")[0] == "Codice"


def test_l_azione_della_lista_toglie_la_colonna(rf, make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    richiesta = rf.get("/")
    richiesta.user = django_user_model.objects.create_user(username="operatore", password="x")

    response = create_extraction(richiesta, export.pk, Appezzamento.objects.all())

    assert _intestazioni(response.content) == ["Codice"]


def test_l_url_diretto_toglie_la_colonna(client, make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    utente = django_user_model.objects.create_user(username="lettore", password="x")
    utente.user_permissions.add(Permission.objects.get(codename="view_appezzamento"))
    client.login(username="lettore", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert _intestazioni(response.content) == ["Codice"]


def test_il_permesso_viaggia_nel_documento(make_export):
    export = make_export(Appezzamento, COLONNE)
    documento = dump_export(export)
    Export.objects.all().delete()

    copia, report = load_export(documento)

    assert list(copia.fieldexport_set.order_by("order").values_list("permission", flat=True)) == [
        "",
        "testapp.change_appezzamento",
    ]


# ############################ CHI HA IL PERMESSO LA RICEVE ############################


def test_l_azione_della_lista_porta_la_colonna_a_chi_ha_il_permesso(rf, make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    richiesta = rf.get("/")
    richiesta.user = django_user_model.objects.create_user(username="titolare", password="x")
    richiesta.user.user_permissions.add(Permission.objects.get(codename="change_appezzamento"))

    response = create_extraction(richiesta, export.pk, Appezzamento.objects.all())

    assert _intestazioni(response.content) == ["Codice", "Superficie"]


def test_l_url_diretto_porta_la_colonna_a_chi_ha_il_permesso(client, make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE)
    utente = django_user_model.objects.create_user(username="titolare", password="x")
    utente.user_permissions.add(
        Permission.objects.get(codename="view_appezzamento"), Permission.objects.get(codename="change_appezzamento")
    )
    client.login(username="titolare", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert _intestazioni(response.content) == ["Codice", "Superficie"]


def test_l_anteprima_di_django_mostra_la_colonna_a_chi_ha_il_permesso(
    client, make_export, appezzamento, django_user_model
):
    export = make_export(Appezzamento, COLONNE)
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")

    corpo = client.get(reverse("admin:flexport_export_preview", args=[export.pk])).content.decode()

    assert "Superficie" in corpo


def test_l_anteprima_webix_mostra_la_colonna_a_chi_ha_il_permesso(
    client, make_export, appezzamento, django_user_model
):
    pytest.importorskip("django_webix")
    from django_webix.contrib.admin import site

    export = make_export(Appezzamento, COLONNE)
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")

    corpo = client.get(
        reverse("%s:flexport.export.list.preview" % site.urls_namespace, kwargs={"object_id": export.pk})
    ).content.decode()

    assert "Superficie" in corpo


# ################################ FOGLI E RIFIUTI ################################


def test_senza_nessuna_colonna_permessa_il_file_e_rifiutato(make_export, appezzamento, django_user_model):
    export = make_export(Appezzamento, COLONNE[1:])
    utente = django_user_model.objects.create_user(username="operatore", password="x")

    with pytest.raises(PermissionDenied):
        _estrai(export, utente)


def test_il_csv_non_scrive_un_altro_foglio_al_posto_del_primo(make_export, appezzamento, django_user_model):
    """Il csv scrive il primo foglio configurato: se non resta niente di quello e' un rifiuto."""
    export = make_export(Appezzamento, COLONNE[1:], file_type="csv")
    secondo = SheetExport.objects.create(export=export, order=2, sheet_name="Libero")
    FieldExport.objects.create(export=export, sheet=secondo, order=10, model="None", field="tipo", field_header="Tipo")
    utente = django_user_model.objects.create_user(username="operatore", password="x")

    with pytest.raises(PermissionDenied):
        _estrai(export, utente)
