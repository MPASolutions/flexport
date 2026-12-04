"""
Il formato csv: separatori, BOM, formato delle date e neutralizzazione delle formule.

Un csv non ha tipi: chi lo apre in un foglio di calcolo esegue come formula ogni
testo che comincia per "=", "+", "-", "@", tabulazione o ritorno a capo.
"""

import datetime
import io
from decimal import Decimal

import openpyxl
import pytest
from django.urls import reverse
from tests.testapp.models import Appezzamento

from flexport.config_io import dump_export, load_export
from flexport.models import Export

pytestmark = pytest.mark.django_db


def _righe(export, qs=None) -> list[str]:
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=qs)
    return buffer.getvalue().decode("utf-8").split("\r\n")


def test_una_formula_esce_come_testo(make_export, appezzamento):
    appezzamento.codice = "=1+1"
    appezzamento.save()
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")

    righe = _righe(export, Appezzamento.objects.filter(pk=appezzamento.pk))

    assert righe[:2] == ["Codice", "'=1+1"]


@pytest.mark.parametrize("valore", ["+39 045 000", "-riga", "@SUM(A1)", "\tnascosto", "\r=1+1"])
def test_ogni_carattere_che_apre_una_formula_e_neutralizzato(make_export, appezzamento, valore):
    appezzamento.codice = valore
    appezzamento.save()
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))

    assert ("'" + valore) in buffer.getvalue().decode("utf-8")


def test_le_opzioni_di_default_sono_quelle_del_csv_semplice(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [("None", "codice", "Codice"), ("None", "superficie", "Superficie"), ("None", "data_impianto", "Impianto")],
        file_type="csv",
    )

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))

    contenuto = buffer.getvalue()
    assert not contenuto.startswith(b"\xef\xbb\xbf")
    assert contenuto.decode("utf-8").split("\r\n")[:2] == ["Codice,Superficie,Impianto", "AP-2025,1.25,1998-04-01"]


def test_separatore_decimale_bom_e_data_come_li_vuole_un_foglio_italiano(make_export, appezzamento):
    export = make_export(
        Appezzamento,
        [("None", "codice", "Codice"), ("None", "superficie", "Superficie"), ("None", "data_impianto", "Impianto")],
        file_type="csv",
        csv_delimiter=";",
        csv_decimal_separator=",",
        csv_bom=True,
        csv_date_format="%d/%m/%Y",
    )

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))

    contenuto = buffer.getvalue()
    assert contenuto.startswith(b"\xef\xbb\xbf")
    righe = contenuto.decode("utf-8-sig").split("\r\n")
    assert righe[:2] == ["Codice;Superficie;Impianto", "AP-2025;1,25;01/04/1998"]


def test_un_numero_negativo_resta_un_numero(make_export, appezzamento):
    appezzamento.superficie = Decimal("-3.10")
    appezzamento.save()
    export = make_export(Appezzamento, [("None", "superficie", "Superficie")], file_type="csv")

    righe = _righe(export, Appezzamento.objects.filter(pk=appezzamento.pk))

    assert righe[1] == "-3.10"


def test_il_decimal_non_passa_dal_float(make_export, appezzamento):
    """0.1 + 0.2 in float non fa 0.3: in un csv per la contabilita' l'importo resta esatto."""
    appezzamento.superficie = Decimal("123456.30")
    appezzamento.save()
    export = make_export(Appezzamento, [("None", "superficie", "Superficie")], file_type="csv")

    righe = _righe(export, Appezzamento.objects.filter(pk=appezzamento.pk))

    assert righe[1] == "123456.30"


def test_data_e_ora_col_loro_formato(make_export):
    export = make_export(
        Appezzamento,
        [("None", "codice", "Codice"), ("None", "momento", "Momento")],
        file_type="csv",
        csv_datetime_format="%d/%m/%Y %H:%M",
    )
    riga = Appezzamento(codice="AP-1")
    riga.momento = datetime.datetime(2025, 5, 12, 9, 30)

    righe = _righe(export, [riga])

    assert righe[1] == "AP-1,12/05/2025 09:30"


def test_una_colonna_di_interi_con_un_vuoto_resta_di_interi(make_export):
    """Senza dtype object pandas farebbe di 1 un 1.0 appena una cella manca."""
    export = make_export(Appezzamento, [("None", "codice", "Codice"), ("None", "numero", "Numero")], file_type="csv")
    pieno = Appezzamento(codice="A")
    pieno.numero = 1
    vuoto = Appezzamento(codice="B")
    vuoto.numero = None

    righe = _righe(export, [pieno, vuoto])

    assert righe[1:3] == ["A,1", "B,"]


def test_un_separatore_dentro_il_testo_mette_la_cella_fra_virgolette(make_export, appezzamento):
    appezzamento.codice = "AP;1"
    appezzamento.save()
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv", csv_delimiter=";")

    righe = _righe(export, Appezzamento.objects.filter(pk=appezzamento.pk))

    assert righe[1] == '"AP;1"'


def test_il_csv_si_scrive_anche_su_un_percorso(make_export, appezzamento, tmp_path):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")
    percorso = tmp_path / "uscita.csv"

    export.extractor(filepath=str(percorso), qs=Appezzamento.objects.filter(pk=appezzamento.pk))

    assert percorso.read_bytes().decode("utf-8").split("\r\n")[:2] == ["Codice", "AP-2025"]


VALORI = ["=1+1", "{=SUM(A1:A2)}", "+39 045 000", "-riga", "@SUM(A1)", "\tnascosto", "\rritorno", "normale"]


def _celle_xlsx(export) -> list[str]:
    righe = [Appezzamento(codice=valore) for valore in VALORI]
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=righe)
    buffer.seek(0)
    foglio = openpyxl.load_workbook(buffer).active
    # openpyxl rende il ritorno a capo iniziale come lo scrive il formato, _x000D_
    return [riga[0].replace("_x000D_", "\r") for riga in foglio.iter_rows(min_row=2, values_only=True)]


def test_in_xlsx_di_default_l_apostrofo_resta_solo_sulle_formule(make_export):
    """La resa di prima: apostrofo per "=" e per la formula matrice "{=...}", il resto com'e'."""
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="xlsx")

    assert _celle_xlsx(export) == [
        "'=1+1",
        "'{=SUM(A1:A2)}",
        "+39 045 000",
        "-riga",
        "@SUM(A1)",
        "\tnascosto",
        "\rritorno",
        "normale",
    ]


def test_in_xlsx_l_impostazione_neutralizza_ogni_prefisso(make_export, settings):
    settings.FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES = True
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="xlsx")

    assert _celle_xlsx(export) == [
        "'=1+1",
        "'{=SUM(A1:A2)}",
        "'+39 045 000",
        "'-riga",
        "'@SUM(A1)",
        "'\tnascosto",
        "'\rritorno",
        "normale",
    ]


def test_il_csv_e_neutralizzato_anche_senza_impostazione(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=[Appezzamento(codice=valore) for valore in VALORI])

    contenuto = buffer.getvalue().decode("utf-8")
    for valore in VALORI[2:7]:
        assert "'" + valore in contenuto
    assert "\r\nnormale\r\n" in contenuto


def test_le_opzioni_csv_viaggiano_nel_documento(make_export):
    export = make_export(
        Appezzamento,
        [("None", "codice", "Codice")],
        file_type="csv",
        csv_delimiter=";",
        csv_decimal_separator=",",
        csv_bom=True,
        csv_date_format="%d/%m/%Y",
        csv_datetime_format="%d/%m/%Y %H:%M",
    )
    documento = dump_export(export)
    Export.objects.all().delete()

    copia, report = load_export(documento)

    assert (copia.csv_delimiter, copia.csv_decimal_separator, copia.csv_bom) == (";", ",", True)
    assert (copia.csv_date_format, copia.csv_datetime_format) == ("%d/%m/%Y", "%d/%m/%Y %H:%M")


def test_un_documento_scritto_prima_del_csv_prende_i_default(make_export):
    export = make_export(Appezzamento, [("None", "codice", "Codice")])
    documento = dump_export(export)
    for nome in ("csv_delimiter", "csv_decimal_separator", "csv_bom", "csv_date_format", "csv_datetime_format"):
        documento["export"].pop(nome)
    Export.objects.all().delete()

    copia, report = load_export(documento)

    assert report["errors"] == []
    assert (copia.csv_delimiter, copia.csv_decimal_separator, copia.csv_bom, copia.csv_date_format) == (
        ",",
        ".",
        False,
        "",
    )


# ############################## DATE CON FUSO E NUMERI ##############################


def test_data_e_ora_con_fuso_esce_in_ora_locale(make_export, settings):
    """Le 22:30 UTC del 12 maggio sono le 00:30 del 13 a Roma: per chi legge la riga e' del 13."""
    settings.TIME_ZONE = "Europe/Rome"
    istante = datetime.datetime(2025, 5, 12, 22, 30, 1, 123456, tzinfo=datetime.timezone.utc)
    senza_formato = make_export(Appezzamento, [("None", "momento", "Momento")], file_type="csv")
    con_formato = make_export(
        Appezzamento, [("None", "momento", "Momento")], file_type="csv", csv_datetime_format="%d/%m/%Y %H:%M"
    )
    riga = Appezzamento(codice="AP-1")
    riga.momento = istante

    assert _righe(senza_formato, [riga])[1] == "2025-05-13 00:30:01"
    assert _righe(con_formato, [riga])[1] == "13/05/2025 00:30"


@pytest.mark.parametrize(
    "valore, separatore, atteso",
    [
        (1e-07, ".", "0.0000001"),
        (0.00001, ",", "0,00001"),
        (2.5, ",", "2,5"),
        (float("inf"), ".", ""),
        (float("nan"), ".", ""),
    ],
)
def test_un_float_esce_in_notazione_semplice(make_export, valore, separatore, atteso):
    export = make_export(
        Appezzamento,
        [("None", "codice", "Codice"), ("None", "numero", "Numero")],
        file_type="csv",
        csv_delimiter=";",
        csv_decimal_separator=separatore,
    )
    riga = Appezzamento(codice="AP-1")
    riga.numero = valore

    assert _righe(export, [riga])[1] == "AP-1;" + atteso


def test_i_numeri_di_numpy_restano_numeri(make_export):
    """Un float64 di numpy stampa np.float64(1.5), e un intero negativo non e' una formula."""
    numpy = pytest.importorskip("numpy")
    export = make_export(
        Appezzamento,
        [("None", "decimale", "Decimale"), ("None", "intero", "Intero")],
        file_type="csv",
        csv_delimiter=";",
        csv_decimal_separator=",",
    )
    riga = Appezzamento(codice="AP-1")
    riga.decimale = numpy.float64(1.5)
    riga.intero = numpy.int64(-5)

    assert _righe(export, [riga])[1] == "1,5;-5"


def test_l_intestazione_e_neutralizzata(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "=Codice")], file_type="csv")

    righe = _righe(export, Appezzamento.objects.filter(pk=appezzamento.pk))

    assert righe[0] == "'=Codice"


def test_il_csv_si_scarica_come_testo(client, make_export, appezzamento, django_user_model):
    django_user_model.objects.create_superuser(username="capo", password="x", email="")
    client.login(username="capo", password="x")
    csv_export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="csv")
    xlsx_export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="xlsx")

    risposta_csv = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": csv_export.pk}))
    risposta_xlsx = client.get(reverse("flexport_create_extraction", kwargs={"id_extract": xlsx_export.pk}))

    assert risposta_csv["Content-Type"] == "text/csv; charset=utf-8"
    # l'xlsx resta come prima
    assert risposta_xlsx["Content-Type"] == "application/octet-stream"
