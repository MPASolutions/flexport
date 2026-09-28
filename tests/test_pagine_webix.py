"""Le pagine del webix admin si aprono? File di indagine."""

import pytest

pytest.importorskip("django_webix")

from django.urls import reverse  # noqa: E402
from django_webix.contrib.admin import site  # noqa: E402
from tests.testapp.models import Appezzamento  # noqa: E402


@pytest.fixture
def capo(client, django_user_model):
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")
    return client


@pytest.mark.django_db
@pytest.mark.parametrize(
    "nome",
    [
        "flexport.export.list",
        "flexport.export.create",
        "flexport.styleexport.list",
        "flexport.styleexport.create",
        "flexport.exporttemplate.list",
        "flexport.exporttemplate.create",
        "flexport.export.list.import",
    ],
)
def test_le_pagine_senza_oggetto_si_aprono(capo, nome):
    response = capo.get(reverse("%s:%s" % (site.urls_namespace, nome)))
    print("%-40s -> %s" % (nome, response.status_code))
    assert response.status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("nome", ["flexport.export.update", "flexport.export.delete"])
def test_le_pagine_di_un_export_si_aprono(capo, make_export, nome):
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    response = capo.get(reverse("%s:%s" % (site.urls_namespace, nome), kwargs={"pk": export.pk}))
    print("%-40s -> %s" % (nome, response.status_code))
    assert response.status_code == 200


@pytest.mark.django_db
def test_le_pagine_di_uno_stile_si_aprono(capo):
    from flexport.models import StyleExport

    stile = StyleExport.objects.create(name="Grassetto")
    for nome in ("flexport.styleexport.update", "flexport.styleexport.delete"):
        response = capo.get(reverse("%s:%s" % (site.urls_namespace, nome), kwargs={"pk": stile.pk}))
        print("%-40s -> %s" % (nome, response.status_code))
        assert response.status_code == 200
