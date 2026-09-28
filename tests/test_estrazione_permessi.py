"""
Chi puo' far scrivere il file, e come esce il suo nome.

Un export raggiunto per url non porta con se' nessuna selezione, quindi produce la
tabella intera: e' il momento in cui va chiesto il permesso di leggerla. Un export
raggiunto come azione porta le righe che l'utente stava gia' guardando, e li' la
lista ha gia' deciso.
"""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from tests.testapp.models import Cantina, Zona


@pytest.fixture
def cantine(db):
    zona = Zona.objects.create(descrizione="z")
    Cantina.objects.create(nome="RISERVATA", zona=zona)
    Cantina.objects.create(nome="ALTRA", zona=zona)


@pytest.mark.django_db
def test_chi_non_puo_leggere_il_modello_non_scarica_la_tabella(client, django_user_model, make_export, cantine):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    django_user_model.objects.create_user(username="estraneo", password="x")
    client.login(username="estraneo", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 403


@pytest.mark.django_db
def test_chi_puo_leggere_il_modello_scarica(client, django_user_model, make_export, cantine):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    utente = django_user_model.objects.create_user(username="lettore", password="x")
    utente.user_permissions.add(Permission.objects.get(codename="view_cantina"))
    client.login(username="lettore", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 200
    assert response["Content-Length"] != "0"


@pytest.mark.django_db
def test_un_superuser_scarica(client, django_user_model, make_export, cantine):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response.status_code == 200


@pytest.mark.django_db
def test_una_selezione_di_righe_non_chiede_il_permesso_sul_modello(rf, django_user_model, make_export, cantine):
    """La via delle azioni: le righe arrivano da una lista che ha gia' deciso."""
    from flexport.views import create_extraction

    export = make_export(Cantina, [("None", "nome", "Nome")])
    richiesta = rf.get("/")
    richiesta.user = django_user_model.objects.create_user(username="operatore", password="x")

    response = create_extraction(richiesta, export.pk, Cantina.objects.filter(nome="ALTRA"))

    assert response.status_code == 200


@pytest.mark.django_db
def test_il_nome_del_file_esce_fra_virgolette(client, django_user_model, make_export, cantine):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    export.file_name = "nome con spazi"
    export.save()
    django_user_model.objects.create_superuser(username="capo2", password="x", email="")
    client.login(username="capo2", password="x")

    response = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": export.pk}))

    assert response["Content-Disposition"] == 'attachment; filename="nome con spazi.xlsx"'


# ############################ GLI ENDPOINT DI CONFIGURAZIONE ############################


@pytest.mark.django_db
def test_uno_staff_senza_permessi_non_enumera_i_modelli(client, django_user_model, make_export, cantine):
    """Erano aperti a chiunque fosse staff, e mostrano la forma del database."""
    export = make_export(Cantina, [("None", "nome", "Nome")])
    django_user_model.objects.create_user(username="impiegato", password="x", is_staff=True)
    client.login(username="impiegato", password="x")

    assert client.get(reverse("flexport_js_model_search"), {"q": ""}).status_code == 403
    assert (
        client.get(reverse("flexport_js_field_search", kwargs={"id_extract": export.pk}), {"q": ""}).status_code == 403
    )


@pytest.mark.django_db
def test_uno_staff_che_configura_gli_export_li_usa(client, django_user_model, make_export, cantine):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    utente = django_user_model.objects.create_user(username="configuratore", password="x", is_staff=True)
    utente.user_permissions.add(Permission.objects.get(codename="change_export"))
    client.login(username="configuratore", password="x")

    assert client.get(reverse("flexport_js_model_search"), {"q": ""}).status_code == 200
    assert (
        client.get(reverse("flexport_js_field_search", kwargs={"id_extract": export.pk}), {"q": ""}).status_code == 200
    )
