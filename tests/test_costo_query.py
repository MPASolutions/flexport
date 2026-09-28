"""
Quanto costa aprire le schermate, in query.

Non e' una misura per curiosita': la pagina di modifica e' costata venti query per
colonna finche' ogni riga dell'inline ha letto per conto suo gli elenchi che sono
uguali per tutte. Un export vero in produzione ha novantadue colonne, e a quel
prezzo la pagina fa quasi duemila query. Le soglie qui sotto sono larghe per non
diventare fragili, e strette abbastanza da accorgersi del ritorno del difetto.
"""

import pytest

pytest.importorskip("django_webix", reason="le schermate webix hanno bisogno di django-webix")

from django.db import connection  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.urls import reverse  # noqa: E402
from django_webix.contrib.admin import site  # noqa: E402
from tests.testapp.models import Appezzamento  # noqa: E402

# Quante query in piu' ogni colonna puo' costare. Oggi la pagina ne fa venticinque
# e non cresce affatto, con una colonna come con novantadue: il margine qui sotto
# e' solo per non rendere il test fragile, non e' un costo che ci si aspetta.
QUERY_PER_COLONNA = 1


def _colonne(quante):
    campi = ["codice", "tipo", "superficie", "data_impianto", "attivo"]
    return [("None", campi[indice % len(campi)], "Colonna %d" % indice) for indice in range(quante)]


@pytest.fixture
def capo(client, django_user_model):
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")
    return client


@pytest.mark.django_db
def test_la_pagina_di_modifica_non_costa_di_piu_per_ogni_colonna(capo, make_export):
    piccolo = make_export(Appezzamento, _colonne(1), action_name="Piccolo")
    grande = make_export(Appezzamento, _colonne(21), action_name="Grande")

    with CaptureQueriesContext(connection) as poche:
        capo.get(reverse("%s:flexport.export.update" % site.urls_namespace, kwargs={"pk": piccolo.pk}))
    with CaptureQueriesContext(connection) as tante:
        capo.get(reverse("%s:flexport.export.update" % site.urls_namespace, kwargs={"pk": grande.pk}))

    crescita = (len(tante) - len(poche)) / 20
    assert crescita <= QUERY_PER_COLONNA, "%.1f query per colonna, erano venti prima del rimedio" % crescita


@pytest.mark.django_db
def test_la_lista_costa_uguale_con_un_export_e_con_cinquanta(capo, make_export):
    make_export(Appezzamento, _colonne(3), action_name="Uno")
    with CaptureQueriesContext(connection) as uno:
        capo.get(reverse("%s:flexport.export.list" % site.urls_namespace))

    for indice in range(49):
        make_export(Appezzamento, _colonne(3), action_name="Export %d" % indice)
    with CaptureQueriesContext(connection) as cinquanta:
        capo.get(reverse("%s:flexport.export.list" % site.urls_namespace))

    assert len(cinquanta) == len(uno)
