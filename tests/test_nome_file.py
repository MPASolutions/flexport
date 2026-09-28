"""
Il nome del file e' un template, e legge solo i campi dell'export.

Restava una via per leggere il database dal nome di un file scaricato, la stessa
famiglia del percorso di attributo che scriveva la chiave segreta in una cella.
"""

import pytest
from tests.testapp.models import Cantina, Zona


@pytest.mark.django_db
def test_un_campo_dell_export_viene_reso(make_export):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    export.file_name = "{{ self.action_name }}-{{ self.file_type }}"
    export.save()

    assert export.get_filename() == "%s-xlsx.xlsx" % export.action_name


@pytest.mark.django_db
def test_una_relazione_esce_come_testo_e_la_catena_si_ferma(make_export):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    Cantina.objects.create(nome="NON-DEVE-USCIRE", zona=Zona.objects.create(descrizione="z"))
    export.file_name = "{{ self.model }}|{{ self.model.model_class.objects.first }}"
    export.save()

    nome = export.get_filename()

    assert "cantina" in nome
    assert "NON-DEVE-USCIRE" not in nome


@pytest.mark.django_db
def test_il_campo_si_scrive_anche_senza_il_prefisso(make_export):
    export = make_export(Cantina, [("None", "nome", "Nome")])
    export.file_name = "{{ action_name }}"
    export.save()

    assert export.get_filename() == "%s.xlsx" % export.action_name


@pytest.mark.django_db
def test_un_nome_semplice_resta_quello_che_e(make_export):
    export = make_export(Cantina, [("None", "nome", "Nome")], file_name="estrazione")

    assert export.get_filename() == "estrazione.xlsx"


@pytest.mark.django_db
def test_il_numero_dell_export_si_puo_scrivere_nel_nome(make_export):
    """pk non e' un campo, e un nome che lo porta e' una cosa che si scrive."""
    export = make_export(Cantina, [("None", "nome", "Nome")])
    export.file_name = "estrazione-{{ self.pk }}"
    export.save()

    assert export.get_filename() == "estrazione-%s.xlsx" % export.pk
