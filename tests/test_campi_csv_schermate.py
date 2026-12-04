"""
Le impostazioni del csv si vedono solo quando il tipo di file e' csv.

Seguono il tipo di file come il modello del documento: nascoste per gli altri
formati, mostrate dallo script al cambio del tipo, con i valori che restano
dove sono. Il server non le rifiuta mai: con un altro tipo restano ai default.
"""

import shutil
import subprocess

import pytest
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.utils import CSV_FIELDS

pytestmark = pytest.mark.django_db


@pytest.fixture
def capo(client, django_user_model):
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")
    return client


# ################################### SCHERMATE WEBIX ###################################


def _elementi_csv(export) -> dict:
    pytest.importorskip("django_webix")
    from tests.test_dwadmin import _trova_elemento

    from flexport.dwadmin_forms import ExportWebixForm

    form = ExportWebixForm(instance=export)
    blocchi = form.get_fieldsets()
    return {nome: _trova_elemento(blocchi, form.add_prefix(nome)) for nome in CSV_FIELDS}


def test_webix_con_xlsx_i_campi_csv_partono_nascosti(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="xlsx")

    elementi = _elementi_csv(export)

    assert all(elemento is not None for elemento in elementi.values())
    assert all(elemento.get("hidden") is True for elemento in elementi.values())


def test_webix_con_csv_i_campi_si_vedono(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")

    elementi = _elementi_csv(export)

    assert all(elemento.get("hidden") is not True for elemento in elementi.values())


@pytest.mark.parametrize("nome", ["flexport.export.create", "flexport.export.update"])
def test_webix_lo_script_segue_il_tipo_di_file(capo, make_export, nome):
    """Creazione e modifica portano la stessa regola, con i campi del csv e quello del modello."""
    pytest.importorskip("django_webix")
    from django_webix.contrib.admin import site

    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    kwargs = {"pk": export.pk} if nome.endswith("update") else {}

    corpo = capo.get(reverse("%s:%s" % (site.urls_namespace, nome), kwargs=kwargs)).content.decode()

    assert 'chosen.attachEvent("onChange", review);' in corpo
    assert "{formats: ['csv'], fields: ['id_csv_delimiter'," in corpo
    assert "{formats: ['pdf', 'html'], fields: [\"id_template\"]}" in corpo


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("nome", ["flexport.export.create", "flexport.export.update"])
def test_webix_la_pagina_resta_javascript_valido(capo, make_export, nome, tmp_path):
    pytest.importorskip("django_webix")
    from django_webix.contrib.admin import site

    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    kwargs = {"pk": export.pk} if nome.endswith("update") else {}
    corpo = capo.get(reverse("%s:%s" % (site.urls_namespace, nome), kwargs=kwargs)).content.decode()
    pagina = tmp_path / "pagina.js"
    pagina.write_text(corpo, encoding="utf-8")

    # new Function compila senza eseguire: basta a dire che la sintassi regge
    esito = subprocess.run(
        ["node", "-e", "new Function(require('fs').readFileSync(process.argv[1], 'utf8'))", str(pagina)],
        capture_output=True,
        text=True,
    )

    assert esito.returncode == 0, esito.stderr


def test_con_xlsx_i_campi_csv_ai_default_non_danno_errore(make_export, content_type):
    pytest.importorskip("django_webix")
    from flexport.dwadmin_forms import ExportWebixForm

    form = ExportWebixForm(
        data={
            "action_name": "Excel",
            "file_name": "excel",
            "file_type": "xlsx",
            "app_label": "testapp",
            "model": content_type(Appezzamento).pk,
            "depth": 3,
            "active": True,
            "csv_delimiter": ",",
            "csv_decimal_separator": ".",
        }
    )

    assert form.is_valid(), form.errors
    export = form.save()
    assert (export.csv_delimiter, export.csv_decimal_separator, export.csv_bom, export.csv_date_format) == (
        ",",
        ".",
        False,
        "",
    )


# ################################## ADMIN DI DJANGO ##################################


def test_admin_il_riquadro_csv_ha_la_sua_classe(capo, make_export):
    """Segue il tipo di file e non l'interruttore delle impostazioni avanzate."""
    export = make_export(Appezzamento, [("None", "codice", "Codice")])

    corpo = capo.get(reverse("admin:flexport_export_change", args=[export.pk])).content.decode()

    assert "flexport-csv-group" in corpo
    assert "flexport/js/advanced_toggle.js" in corpo
    for nome in CSV_FIELDS:
        assert 'name="%s"' % nome in corpo


# Un document finto, quanto basta allo script dell'admin: una pagina con il tipo di
# file, un riquadro avanzato e il riquadro del csv. Lo script gira davvero e si
# legge cosa ha mostrato e nascosto.
DOCUMENTO_FINTO = """
function Nodo(nome) {
    this.nome = nome; this.figli = []; this.style = {}; this.attributi = {}; this.ascolti = {};
    var classi = {};
    this.classList = {
        add: function (c) { classi[c] = true; },
        toggle: function (c, si) { if (si) { classi[c] = true; } else { delete classi[c]; } },
        contains: function (c) { return !!classi[c]; }
    };
}
Nodo.prototype.appendChild = function (n) { this.figli.push(n); return n; };
Nodo.prototype.insertBefore = function (n) { this.figli.push(n); return n; };
Nodo.prototype.setAttribute = function (k, v) { this.attributi[k] = v; };
Nodo.prototype.querySelector = function (s) {
    for (var i = 0; i < this.figli.length; i++) {
        if ("." + this.figli[i].className === s) { return this.figli[i]; }
        var dentro = this.figli[i].querySelector(s);
        if (dentro) { return dentro; }
    }
    return null;
};
Nodo.prototype.closest = function () { return this.riga || null; };
Nodo.prototype.addEventListener = function (e, f) { (this.ascolti[e] = this.ascolti[e] || []).push(f); };
Nodo.prototype.lancia = function (e) { (this.ascolti[e] || []).forEach(function (f) { f(); }); };

var tipo = new Nodo("select"); tipo.value = "xlsx"; tipo.riga = new Nodo("riga del tipo");
var avanzato = new Nodo("avanzato"), csv = new Nodo("csv"), titolo = new Nodo("h1"), form = new Nodo("form");
var pronto = [];
global.window = {};
global.document = {
    head: new Nodo("head"),
    createElement: function (n) { return new Nodo(n); },
    getElementById: function (id) { return id === "export_form" ? form : null; },
    querySelector: function (s) {
        if (s === "[name='file_type']") { return tipo; }
        if (s.indexOf("h1") !== -1) { return titolo; }
        return null;
    },
    querySelectorAll: function (s) {
        if (s === ".flexport-advanced-group") { return [avanzato]; }
        if (s === ".flexport-csv-group") { return [csv]; }
        return [];
    },
    addEventListener: function (e, f) { if (e === "DOMContentLoaded") { pronto.push(f); } }
};
require("vm").runInThisContext(require("fs").readFileSync(process.argv[2], "utf8"));
pronto.forEach(function (f) { f(); });
var esito = [csv.style.display];
tipo.value = "csv"; tipo.lancia("change"); esito.push(csv.style.display);
tipo.value = "pdf"; tipo.lancia("change"); esito.push(csv.style.display);
console.log(JSON.stringify(esito));
"""

# Un $$ finto per la regola delle schermate webix: campi che si mostrano e si
# nascondono, e il tipo di file con il suo onChange.
WEBIX_FINTO = """
var campi = {}, cambio = null, tipo = "xlsx";
["id_template", "id_csv_delimiter", "id_csv_decimal_separator", "id_csv_bom", "id_csv_date_format",
 "id_csv_datetime_format"].forEach(function (id) {
    campi[id] = {
        visibile: true,
        show: function () { this.visibile = true; },
        hide: function () { this.visibile = false; }
    };
});
campi.id_file_type = {getValue: function () { return tipo; }, attachEvent: function (e, f) { cambio = f; }};
global.$$ = function (id) { return campi[id]; };
require("vm").runInThisContext(require("fs").readFileSync(process.argv[2], "utf8"));
function stato() {
    return [campi.id_template.visibile, campi.id_csv_delimiter.visibile, campi.id_csv_datetime_format.visibile];
}
var esito = [stato()];
tipo = "csv"; cambio(); esito.push(stato());
tipo = "pdf"; cambio(); esito.push(stato());
console.log(JSON.stringify(esito));
"""


def _esegui(harness: str, script: str, tmp_path) -> list:
    """Esegue lo script vero dentro l'ambiente finto e rende cio' che l'ambiente ha visto."""
    import json

    sorgente = tmp_path / "script.js"
    sorgente.write_text(script, encoding="utf-8")
    prova = tmp_path / "prova.js"
    prova.write_text(harness, encoding="utf-8")
    esito = subprocess.run(["node", str(prova), str(sorgente)], capture_output=True, text=True)
    assert esito.returncode == 0, esito.stderr
    return json.loads(esito.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_admin_lo_script_mostra_il_riquadro_csv_solo_con_csv(tmp_path):
    from django.contrib.staticfiles import finders

    script = open(finders.find("flexport/js/advanced_toggle.js"), encoding="utf-8").read()

    # all'apertura con xlsx, poi scelto csv, poi scelto pdf
    assert _esegui(DOCUMENTO_FINTO, script, tmp_path) == ["none", "", "none"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_webix_lo_script_mostra_i_campi_csv_solo_con_csv(tmp_path):
    """Lo script incluso nelle pagine, reso con il contesto che la schermata gli da'."""
    pytest.importorskip("django_webix")
    from django.template.loader import render_to_string

    from flexport.dwadmin import ExportAdmin
    from flexport.models import Export

    contesto = ExportAdmin(Export, None).get_extra_context(None, None)
    script = render_to_string("flexport/dwadmin/include/file_type_fields.js", contesto)

    # [modello del documento, primo e ultimo campo del csv]: xlsx, poi csv, poi pdf
    assert _esegui(WEBIX_FINTO, script, tmp_path) == [
        [False, False, False],
        [False, True, True],
        [True, False, False],
    ]
