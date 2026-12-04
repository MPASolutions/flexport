"""
Il queryset di base dell'url di estrazione, agganciabile dal progetto.

L'url non porta righe scelte da una lista: senza aggancio scrive la tabella
intera. Un progetto che mostra a ogni utente solo una parte dei dati la ridà qui.
"""

import io

import openpyxl
import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from tests.testapp.models import Cantina, Zona

from flexport.views import create_extraction

pytestmark = pytest.mark.django_db


def solo_la_zona_dell_utente(request, model):
    """L'aggancio di prova: le cantine della zona che porta il nome dell'utente."""
    return model.objects.filter(zona__descrizione=request.user.username)


@pytest.fixture
def cantine(db):
    nord = Zona.objects.create(descrizione="nord")
    sud = Zona.objects.create(descrizione="sud")
    Cantina.objects.create(nome="DEL NORD", zona=nord)
    Cantina.objects.create(nome="DEL SUD", zona=sud)


@pytest.fixture
def utente_del_nord(django_user_model):
    utente = django_user_model.objects.create_user(username="nord", password="x")
    utente.user_permissions.add(Permission.objects.get(codename="view_cantina"))
    return utente


def _nomi(contenuto: bytes) -> list[str]:
    foglio = openpyxl.load_workbook(io.BytesIO(contenuto)).active
    return sorted(riga[0] for riga in foglio.iter_rows(min_row=2, values_only=True))


def test_l_url_legge_il_queryset_del_progetto(client, settings, make_export, cantine, utente_del_nord):
    settings.FLEXPORT_BASE_QUERYSET = "tests.test_queryset_base.solo_la_zona_dell_utente"
    export = make_export(Cantina, [("None", "nome", "Nome")])
    client.login(username="nord", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert _nomi(response.content) == ["DEL NORD"]


def test_senza_aggancio_l_url_legge_tutta_la_tabella(client, make_export, cantine, utente_del_nord):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    client.login(username="nord", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert _nomi(response.content) == ["DEL NORD", "DEL SUD"]


def test_le_righe_di_una_lista_non_passano_dall_aggancio(rf, settings, make_export, cantine, utente_del_nord):
    """La lista ha gia' deciso cosa mostrare: l'aggancio non le restringe di nuovo."""
    settings.FLEXPORT_BASE_QUERYSET = "tests.test_queryset_base.solo_la_zona_dell_utente"
    export = make_export(Cantina, [("None", "nome", "Nome")])
    richiesta = rf.get("/")
    richiesta.user = utente_del_nord

    response = create_extraction(richiesta, export.pk, Cantina.objects.filter(nome="DEL SUD"))

    assert _nomi(response.content) == ["DEL SUD"]


def test_il_permesso_sul_modello_viene_prima_dell_aggancio(client, settings, make_export, cantine, django_user_model):
    settings.FLEXPORT_BASE_QUERYSET = "tests.test_queryset_base.solo_la_zona_dell_utente"
    export = make_export(Cantina, [("None", "nome", "Nome")])
    django_user_model.objects.create_user(username="nord2", password="x")
    client.login(username="nord2", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 403


CHIAMATE = []


def aggancio_che_registra(request, model):
    """Registra di essere stato chiamato: serve a dire se il permesso e' venuto prima."""
    CHIAMATE.append(model)
    return model.objects.all()


def aggancio_senza_return(request, model):
    """Un aggancio che si e' dimenticato il return per questo modello."""


def test_il_permesso_e_chiesto_prima_di_chiamare_l_aggancio(client, settings, make_export, cantine, django_user_model):
    settings.FLEXPORT_BASE_QUERYSET = "tests.test_queryset_base.aggancio_che_registra"
    CHIAMATE.clear()
    export = make_export(Cantina, [("None", "nome", "Nome")])
    django_user_model.objects.create_user(username="estraneo", password="x")
    client.login(username="estraneo", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 403
    assert CHIAMATE == []


def test_un_aggancio_che_ritorna_none_non_apre_la_tabella(client, settings, make_export, cantine, utente_del_nord):
    settings.FLEXPORT_BASE_QUERYSET = "tests.test_queryset_base.aggancio_senza_return"
    export = make_export(Cantina, [("None", "nome", "Nome")])
    client.login(username="nord", password="x")

    with pytest.raises(ImproperlyConfigured):
        client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))
