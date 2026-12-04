"""
Il permesso di un export: chi non lo ha non vede l'azione e non scarica il file.

Si somma ai gruppi: un progetto che assegna i diritti con i permessi del ruolo e
non con i gruppi chiude un export senza crearne uno apposta.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.add_export_actions import export_actions_for_model
from flexport.config_io import dump_export, load_export
from flexport.models import Export

pytestmark = pytest.mark.django_db

PERMESSO = "testapp.change_appezzamento"


@pytest.fixture
def lettore(django_user_model):
    """Chi puo' leggere il modello dell'export ma non ha il permesso dell'export."""
    utente = django_user_model.objects.create_user(username="lettore", password="x")
    utente.user_permissions.add(Permission.objects.get(codename="view_appezzamento"))
    return utente


def test_chi_non_ha_il_permesso_non_scarica(client, make_export, appezzamento, lettore):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    client.login(username="lettore", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 404


def test_chi_ha_il_permesso_scarica(client, make_export, appezzamento, lettore):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    lettore.user_permissions.add(Permission.objects.get(codename="change_appezzamento"))
    client.login(username="lettore", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 200


def test_l_azione_non_e_offerta_a_chi_non_ha_il_permesso(rf, make_export, lettore):
    make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    richiesta = rf.get("/")
    richiesta.user = lettore

    assert export_actions_for_model(Appezzamento, richiesta) == []


def test_senza_richiesta_un_export_con_permesso_non_e_abilitato(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)

    assert export.is_enabled(None) is False


def test_un_superuser_e_abilitato(rf, make_export, django_user_model):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    richiesta = rf.get("/")
    richiesta.user = django_user_model.objects.create_superuser(username="capo", password="x", email="")

    assert export.is_enabled(richiesta) is True


def test_permesso_e_gruppi_valgono_insieme(rf, make_export, lettore):
    """Il permesso non apre un export chiuso ai gruppi dell'utente."""
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    export.groups.add(Group.objects.create(name="ufficio"))
    lettore.user_permissions.add(Permission.objects.get(codename="change_appezzamento"))
    richiesta = rf.get("/")
    richiesta.user = lettore

    assert export.is_enabled(richiesta) is False


def test_senza_permesso_l_export_resta_aperto_come_prima(rf, make_export, lettore):
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    richiesta = rf.get("/")
    richiesta.user = lettore

    assert export.is_enabled(richiesta) is True


def test_il_permesso_viaggia_nel_documento(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], permission=PERMESSO)
    documento = dump_export(export)
    Export.objects.all().delete()

    copia, report = load_export(documento)

    assert copia.permission == PERMESSO
