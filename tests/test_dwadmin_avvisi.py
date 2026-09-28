"""
Dopo un cambio di modello o di profondita', le schermate Webix dicono cosa e'
successo alle colonne. Prima lo diceva solo l'admin Django, con le stesse funzioni.
"""

import pytest

pytest.importorskip("django_webix", reason="le schermate webix hanno bisogno di django-webix")

from django.contrib.messages.storage.base import BaseStorage, Message  # noqa: E402
from django_webix.contrib.admin import site  # noqa: E402
from tests.testapp.models import Appezzamento, Cantina  # noqa: E402

from flexport.dwadmin import ExportAdmin  # noqa: E402
from flexport.models import Export  # noqa: E402


class _Messaggi(BaseStorage):
    """Raccoglie i messaggi senza sessione ne' cookie."""

    def __init__(self):
        self.raccolti = []

    def add(self, level, message, extra_tags=""):
        self.raccolti.append(Message(level, message, extra_tags))


class _VistaBase:
    """
    Il gradino che l'hook richiama.

    L'admin chiama `super(view.__class__, view).post_forms_valid(...)`, che e' il
    modo con cui il framework incatena gli hook: la vista vera lo eredita, e qui
    serve una base che lo esponga per la stessa ragione.
    """

    def __init__(self, request, object):
        self.request = request
        self.object = object

    def post_forms_valid(self, form=None, inlines=None, **kwargs):
        self.catena_chiamata = True
        return None


class _Vista(_VistaBase):
    pass


class _Form:
    def __init__(self, changed_data, initial=None):
        self.changed_data = changed_data
        self.initial = initial or {}


def _admin_e_vista(rf, export):
    richiesta = rf.post("/")
    richiesta._messages = _Messaggi()
    return ExportAdmin(Export, site), _Vista(richiesta, export)


@pytest.mark.django_db
def test_il_cambio_di_modello_dice_quante_colonne_non_risolvono(rf, make_export, content_type):
    export = make_export(Appezzamento, [("None", "codice", "C"), ("None", "superficie", "S")])
    export.model = content_type(Cantina)
    export.save()
    admin, vista = _admin_e_vista(rf, export)

    admin.post_forms_valid(vista, form=_Form(["model"]), inlines=[])

    testi = [str(m) for m in vista.request._messages.raccolti]
    assert testi, "nessun avviso"
    assert "2" in testi[0]


@pytest.mark.django_db
def test_senza_cambio_di_modello_non_dice_niente(rf, make_export):
    export = make_export(Appezzamento, [("None", "codice", "C")])
    admin, vista = _admin_e_vista(rf, export)

    admin.post_forms_valid(vista, form=_Form(["action_name"]), inlines=[])

    assert vista.request._messages.raccolti == []


@pytest.mark.django_db
def test_abbassare_la_profondita_avvisa_delle_colonne_che_il_selettore_non_trova_piu(rf, make_export):
    # tre segmenti: il selettore con profondita' 1 non arriva piu' fin qui
    export = make_export(Appezzamento, [("fornitore.cantina.zona", "descrizione", "Zona")], depth=3)
    export.depth = 1
    export.save()
    admin, vista = _admin_e_vista(rf, export)

    admin.post_forms_valid(vista, form=_Form(["depth"], {"depth": 3}), inlines=[])

    testi = [str(m) for m in vista.request._messages.raccolti]
    assert testi, "nessun avviso"
    assert "1" in testi[0]
