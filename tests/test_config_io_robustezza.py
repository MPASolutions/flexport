"""
Copertura dei fix ai difetti trovati dalla review sullo scambio di
configurazioni (config_io.py): quattro strade verso un errore del server
invece di una risposta, e il "replace" che sceglieva un export ambiguo senza
avvisare. I test che documentano i difetti prima del fix restano in
tests/test_prova_configio.py, aggiornati al comportamento corretto: qui ci
sono i casi che quel file non copriva, propri della forma generica dei fix
(applicati a tutti i campi via introspezione del modello, non solo ai due
misurati dalla review).
"""

import io as iolib
import json

import pytest
from django.test import Client
from django.urls import reverse
from tests.testapp.models import Appezzamento  # noqa: F401  (fixture appezzamento la usa)

from flexport.config_io import inspect_document, load_export, parse_uploaded_document
from flexport.models import Export, FieldExport

pytestmark = pytest.mark.django_db


@pytest.fixture
def superuser(django_user_model):
    return django_user_model.objects.create_superuser(username="root3", password="x")


def _base_document(app_label="testapp", model="appezzamento"):
    return {
        "flexport_format": 1,
        "flexport_version": "0",
        "export": {
            "action_name": "Prova",
            "file_name": "prova",
            "file_type": "xlsx",
            "description": "",
            "depth": 3,
            "active": True,
            "freeze_header": False,
            "autofilter": False,
            "model": [app_label, model],
            "template": None,
            "groups": [],
            "exclude_models": [],
            "styles": {"field": None, "column": None},
        },
        "sheets": [{"order": 1, "sheet_name": "Dati"}],
        "fields": [],
    }


# ##################### parse_uploaded_document: le tre eccezioni di parsing #####################


def test_bytes_non_utf8_diventano_valueerror():
    with pytest.raises(ValueError):
        parse_uploaded_document(b"\xff\xfe\x00\x01")


def test_json_rotto_diventa_valueerror():
    with pytest.raises(ValueError):
        parse_uploaded_document(b"{questo non e' json")


def test_json_annidato_a_fondo_diventa_valueerror_non_recursionerror():
    raw = ("[" * 20000) + ("]" * 20000)
    with pytest.raises(ValueError):
        parse_uploaded_document(raw.encode())


def test_un_documento_valido_passa_invariato():
    document = _base_document()
    documents = parse_uploaded_document(json.dumps(document).encode())
    assert documents == [document]


# ################## il campo con un default salta la INSERT esplicita di None ##################
#
# Prima del fix, il dict comprehension passava sempre ogni chiave di
# EXPORT_FIELDS/FIELD_FIELDS come kwarg esplicito, anche quando il documento
# non la portava: un default del modello (depth=3, all_fields_exclude="")
# veniva scavalcato da un None esplicito, con lo stesso rischio di
# IntegrityError dei campi senza default. _prepared_values ora salta la
# chiave quando manca e il campo ha un default, cosi' il default del modello
# si applica davvero.


def test_depth_assente_prende_il_default_del_modello_invece_di_rompere(appezzamento):
    document = _base_document()
    del document["export"]["depth"]
    report = inspect_document(document)
    assert report["errors"] == []
    export, _report = load_export(document)
    assert export.depth == Export._meta.get_field("depth").get_default() == 3


def test_all_fields_exclude_assente_prende_il_default_del_modello(appezzamento):
    document = _base_document()
    document["fields"] = [{"order": 1, "model": "None", "field": "codice", "field_header": "C"}]
    export, report = load_export(document)
    assert report["errors"] == []
    assert export.fieldexport_set.get().all_fields_exclude == ""


# ####################### il controllo di lunghezza copre ogni CharField, non solo due #######################


def test_field_header_troppo_lungo_e_un_errore_di_report(appezzamento):
    document = _base_document()
    limite = FieldExport._meta.get_field("field_header").max_length
    document["fields"] = [
        {"order": 1, "model": "None", "field": "codice", "field_header": "X" * (limite + 1)},
    ]
    report = inspect_document(document)
    assert any("too long" in str(error) for error in report["errors"])
    with pytest.raises(ValueError):
        load_export(document)


def test_field_header_al_limite_esatto_passa(appezzamento):
    document = _base_document()
    limite = FieldExport._meta.get_field("field_header").max_length
    document["fields"] = [
        {"order": 1, "model": "None", "field": "codice", "field_header": "X" * limite},
    ]
    export, report = load_export(document)
    assert report["errors"] == []
    assert len(export.fieldexport_set.get().field_header) == limite


# ############################### SheetExport.order con un tipo ostile ###############################
#
# Lo stesso schema di FieldExport.order/Export.depth vale anche per
# SheetExport.order, scritto con lo stesso meccanismo (**_prepared_values non
# usato li', ma "order=entry.get('order') or 1" nel chiamante): senza il
# controllo un dict/una lista arriverebbe fino a int() e romperebbe con un
# TypeError.


def test_sheet_order_con_una_lista_e_un_errore_di_report_non_un_typeerror(appezzamento):
    document = _base_document()
    document["sheets"] = [{"order": [1, 2], "sheet_name": "Dati"}]
    report = inspect_document(document)
    assert any("must be a number" in str(error) for error in report["errors"])
    with pytest.raises(ValueError):
        load_export(document)


def test_sheet_senza_order_prende_ancora_il_fallback_a_uno(appezzamento):
    """Comportamento preesistente, non toccato dal fix: nessun errore, order=1."""
    document = _base_document()
    document["sheets"] = [{"sheet_name": "Dati"}]
    export, report = load_export(document)
    assert report["errors"] == []
    assert export.sheetexport_set.get().order == 1


# ############################### la vista admin non risponde mai 500 ###############################
#
# Un giro end to end su ciascuna delle quattro forme ostili insieme in un solo
# file, per provare che tutte e quattro sono coperte dalla stessa vista.


@pytest.mark.parametrize(
    "guasto",
    [
        "depth_lista",
        "action_name_assente",
        "action_name_lunghissimo",
        "json_annidato",
    ],
)
def test_la_vista_admin_non_risponde_mai_500(guasto, superuser):
    if guasto == "json_annidato":
        raw = (("[" * 20000) + ("]" * 20000)).encode()
    else:
        document = _base_document()
        if guasto == "depth_lista":
            document["export"]["depth"] = [1, 2, 3]
        elif guasto == "action_name_assente":
            document["export"].pop("action_name")
        elif guasto == "action_name_lunghissimo":
            document["export"]["action_name"] = "A" * 1000
        raw = json.dumps(document).encode()

    client = Client(raise_request_exception=False)
    client.force_login(superuser)
    response = client.post(
        reverse("admin:flexport_export_import_configuration"),
        {"document": iolib.BytesIO(raw)},
    )
    assert response.status_code == 200
    assert Export.objects.count() == 0


# ################################## "replace" deterministico: coerenza ##################################


def test_replace_sceglie_lo_stesso_export_a_ogni_chiamata(appezzamento):
    """Prova diretta del determinismo: ripetuto piu' volte, il pk toccato non cambia mai."""
    document = _base_document()
    export_a, _r = load_export(document)
    export_b, _r = load_export(document)
    assert export_a.pk < export_b.pk

    for _ in range(5):
        rebuilt, _report = load_export(document, replace=True)
        assert rebuilt.pk == export_a.pk
