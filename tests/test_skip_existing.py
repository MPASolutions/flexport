"""
Il caricamento "solo se manca": un export gia' presente non si duplica e non si riscrive.

Un progetto che porta i suoi export come dati iniziali li carica a ogni
aggiornamento, e chi li usa puo' averli cambiati nel frattempo.
"""

import json

import pytest
from django.core.management import CommandError, call_command
from tests.testapp.models import Appezzamento

from flexport.config_io import dump_export, load_documents, load_export
from flexport.models import Export, FieldExport

pytestmark = pytest.mark.django_db


@pytest.fixture
def documento(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], action_name="Elenco")
    documento = dump_export(export)
    Export.objects.all().delete()
    return documento


def test_il_primo_caricamento_crea_l_export(documento):
    export, report = load_export(documento, skip_existing=True)

    assert report["skipped"] is False
    assert Export.objects.count() == 1
    assert export.fieldexport_set.count() == 1


def test_il_secondo_caricamento_non_duplica_e_non_riscrive(documento):
    export, report = load_export(documento, skip_existing=True)
    # chi usa l'export lo cambia: il secondo giro deve lasciarlo com'e'
    export.file_name = "cambiato"
    export.save()
    export.fieldexport_set.update(field_header="Mio codice")

    stesso, report = load_export(documento, skip_existing=True)

    assert report["skipped"] is True
    assert stesso.pk == export.pk
    assert Export.objects.count() == 1
    assert FieldExport.objects.count() == 1
    stesso.refresh_from_db()
    assert stesso.file_name == "cambiato"
    assert FieldExport.objects.get().field_header == "Mio codice"


def test_un_export_con_lo_stesso_nome_su_un_altro_modello_non_conta(documento):
    load_export(documento, skip_existing=True)
    altro = json.loads(json.dumps(documento))
    altro["export"]["model"] = ["testapp", "cantina"]
    altro["fields"] = [dict(altro["fields"][0], field="nome")]

    export, report = load_export(altro, skip_existing=True)

    assert report["skipped"] is False
    assert Export.objects.count() == 2


def test_senza_opzione_il_caricamento_resta_come_prima(documento):
    load_export(documento)
    load_export(documento)

    assert Export.objects.count() == 2


def test_replace_e_skip_existing_si_escludono(documento):
    with pytest.raises(ValueError):
        load_export(documento, replace=True, skip_existing=True)


def test_un_file_con_piu_documenti(documento):
    load_documents([documento], skip_existing=True)

    exports, report = load_documents([documento], skip_existing=True)

    assert Export.objects.count() == 1
    assert exports[0].pk == Export.objects.get().pk


def test_il_comando_salta_quello_che_c_e(documento, tmp_path):
    percorso = tmp_path / "export.json"
    percorso.write_text(json.dumps(documento))

    call_command("flexport_import_config", str(percorso), "--skip-existing")
    call_command("flexport_import_config", str(percorso), "--skip-existing")

    assert Export.objects.count() == 1


def test_il_comando_rifiuta_replace_insieme_a_skip_existing(documento, tmp_path):
    percorso = tmp_path / "export.json"
    percorso.write_text(json.dumps(documento))

    with pytest.raises(CommandError):
        call_command("flexport_import_config", str(percorso), "--skip-existing", "--replace")


def test_il_report_del_file_conta_i_saltati_e_non_somma_le_loro_colonne(documento):
    load_documents([documento], skip_existing=True)
    altro = json.loads(json.dumps(documento))
    altro["export"]["action_name"] = "Nuovo"

    exports, report = load_documents([documento, altro], skip_existing=True)

    assert report["skipped"] == 1
    assert (report["sheets"], report["fields"]) == (1, 1)
