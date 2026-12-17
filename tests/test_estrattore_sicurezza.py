"""
Regressione per i quattro difetti corretti nel motore di estrazione
(flexport/utils_extractor.py), trovati dalla review in tests/test_prova_estrattore.py.

Ogni test qui e' rosso senza il rispettivo fix e verde con il fix: la doppia prova
(fix tolto -> rosso, fix rimesso -> verde) e' descritta nel report della correzione,
non in questo file.
"""

import io
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.conf import settings
from tests.testapp.models import Appezzamento

pytestmark = pytest.mark.django_db

needs_gis = pytest.mark.skipif(not getattr(settings, "HAS_GIS", False), reason="django.contrib.gis is not available")


def _read_xlsx_raw(buffer: io.BytesIO) -> zipfile.ZipFile:
    buffer.seek(0)
    return zipfile.ZipFile(io.BytesIO(buffer.read()))


# ################################### DIFETTO 1: FORMULA INJECTION (XLSX) ###################################


def test_xlsx_formula_payload_diventa_testo_semplice(make_export, appezzamento):
    """
    Un valore che comincia per '=' deve arrivare nel file xlsx come stringa
    condivisa (t="s"), mai come formula OOXML (<f>...</f>): _neutralize_formula
    lo prefissa con un apice prima che pandas lo passi a xlsxwriter.
    """
    payload = "=cmd|'/c calc'!A0"
    appezzamento.fornitore.ragione_sociale = payload
    appezzamento.fornitore.save()

    export = make_export(
        Appezzamento,
        [("None.fornitore", "ragione_sociale", "FORNITORE")],
        file_type="xlsx",
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)

    zf = _read_xlsx_raw(buffer)
    sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode()
    shared_strings = zf.read("xl/sharedStrings.xml").decode()

    assert "<f>" not in sheet_xml and "<f " not in sheet_xml, "nessuna cella deve contenere una formula: %s" % (
        sheet_xml
    )
    assert ("'" + payload) in shared_strings


def test_xlsx_array_formula_e_neutralizzata_anche_lei(make_export, appezzamento):
    """
    xlsxwriter tratta un valore '{=...}' come array formula IN MODO INCONDIZIONATO,
    ignorando l'opzione 'strings_to_formulas' (verificato leggendo
    xlsxwriter.worksheet._write_token_as_string). Un fix a livello di engine_kwargs
    (disabilitare solo 'strings_to_formulas') NON basterebbe a chiudere questo
    caso: solo la sanitizzazione del valore in _neutralize_formula lo copre.
    """
    payload = "{=cmd|'/c calc'!A0}"
    appezzamento.fornitore.ragione_sociale = payload
    appezzamento.fornitore.save()

    export = make_export(
        Appezzamento,
        [("None.fornitore", "ragione_sociale", "FORNITORE")],
        file_type="xlsx",
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)

    zf = _read_xlsx_raw(buffer)
    sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode()
    assert "<f " not in sheet_xml and "<f>" not in sheet_xml, "nessuna array formula deve sopravvivere: %s" % (
        sheet_xml
    )


def test_xlsx_allow_formulas_setting_ripristina_il_vecchio_comportamento(make_export, appezzamento, settings):
    """
    FLEXPORT_XLSX_ALLOW_FORMULAS e' la via di ritorno per un progetto che scrive
    formule nei campi di export apposta.
    """
    settings.FLEXPORT_XLSX_ALLOW_FORMULAS = True
    payload = "=1+1"
    appezzamento.fornitore.ragione_sociale = payload
    appezzamento.fornitore.save()

    export = make_export(
        Appezzamento,
        [("None.fornitore", "ragione_sociale", "FORNITORE")],
        file_type="xlsx",
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)

    zf = _read_xlsx_raw(buffer)
    sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode()
    assert "<f>1+1</f>" in sheet_xml


# ################################### DIFETTO 2: ZIP PATH TRAVERSAL IN SCRITTURA ###################################


@needs_gis
@pytest.mark.usefixtures("geo_libs")
def test_shapefile_internal_zip_filename_traversal_non_scrive_fuori_sandbox(make_export, tmp_path):
    """
    'basename' viene passato per os.path.basename() prima di comporre il path
    temporaneo del gruppo shapefile: un 'internal_zip_filename' con segmenti '../'
    non deve piu' far scrivere nulla fuori dalla TemporaryDirectory.
    """
    from django.contrib.gis.geos import Point
    from tests.testapp.models import Rilievo

    rilievo = Rilievo(pk=1, codice="RIL-1", note="prima", geo=Point(11.5, 46.5, srid=4326))

    escape_dir = tmp_path / "fuori_sandbox"
    escape_dir.mkdir()

    export = make_export(Rilievo, [("None", "codice", "CODICE"), ("None", "geo", "")], file_type="zip")
    target = tmp_path / "risposta.zip"

    traversal_name = "../" * 6 + str(escape_dir).lstrip("/") + "/evaso.zip"
    export.extractor(filepath=str(target), qs=[rilievo], internal_zip_filename=traversal_name)

    assert target.read_bytes()[:2] == b"PK"
    assert list(escape_dir.glob("evaso*")) == [], "niente deve essere scritto fuori dalla sandbox temporanea"


# ################################### DIFETTO 3: WEASYPRINT SSRF/LFI ###################################


class _OneShotHTTPServer:
    """Un server HTTP locale usa e getta, per provare che weasyprint contatta la rete."""

    def __init__(self):
        self.hits = []
        handler = self._make_handler()
        self.server = HTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _make_handler(self):
        hits = self.hits

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                # 1x1 png trasparente valido, cosi' weasyprint non solleva errori
                png = (
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
                    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
                )
                self.wfile.write(png)

            def log_message(self, format, *args):
                pass

        return Handler

    def _serve(self):
        self.server.handle_request()

    def start(self):
        self.thread.start()
        time.sleep(0.05)

    def stop(self):
        self.server.server_close()


def test_weasyprint_non_contatta_un_host_http_di_default():
    """
    html_to_pdf() passa a weasyprint un URLFetcher con
    allowed_protocols={"https", "data"}: 'http' non e' permesso, quindi la richiesta
    verso il server locale non deve partire.
    """
    from flexport.utils_extractor import html_to_pdf

    server = _OneShotHTTPServer()
    server.start()
    try:
        html = f'<html><body><img src="http://127.0.0.1:{server.port}/ssrf-probe"></body></html>'
        response = html_to_pdf(html)
        assert response["Content-Type"] == "application/pdf"
    finally:
        server.stop()

    assert server.hits == [], "nessuna richiesta deve raggiungere il server locale"


def test_weasyprint_allowed_protocols_setting_puo_riaprire_http(settings):
    """
    FLEXPORT_PDF_ALLOWED_PROTOCOLS e' la via di configurazione per chi ha bisogno
    di un protocollo diverso dal default sicuro (https + data).
    """
    from flexport.utils_extractor import html_to_pdf

    settings.FLEXPORT_PDF_ALLOWED_PROTOCOLS = {"http", "https", "data"}

    server = _OneShotHTTPServer()
    server.start()
    try:
        html = f'<html><body><img src="http://127.0.0.1:{server.port}/ssrf-probe"></body></html>'
        html_to_pdf(html)
    finally:
        server.stop()

    assert server.hits == ["/ssrf-probe"]


class _RedirectHTTPServer(_OneShotHTTPServer):
    """Come _OneShotHTTPServer, ma risponde con un redirect verso location."""

    def __init__(self, location):
        self.location = location
        super().__init__()

    def _make_handler(self):
        hits = self.hits
        location = self.location

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(302)
                self.send_header("Location", location)
                self.end_headers()

            def log_message(self, format, *args):
                pass

        return Handler


def test_weasyprint_fetcher_rifiuta_i_file_locali():
    """
    Il fetcher passato a weasyprint rifiuta file:// con ogni versione di weasyprint,
    sia la funzione usata fino alla 67 sia l'URLFetcher dalla 68.
    """
    from flexport.utils_extractor import _pdf_url_fetcher

    with pytest.raises(ValueError):
        _pdf_url_fetcher()("file:///etc/hostname")


def test_weasyprint_non_segue_i_redirect(settings):
    """
    Un indirizzo permesso non puo' rimandare altrove: i redirect non si seguono, come
    nel fetcher predefinito di weasyprint 68 e 69. L'URLFetcher che li segue lascia la
    destinazione rifiutata in sospeso e la apre alla richiesta successiva.
    """
    from flexport import utils_extractor

    if utils_extractor._weasyprint_url_fetcher_class() is None:
        pytest.skip("weasyprint precedente alla 68: niente URLFetcher, urllib segue i redirect da solo")

    settings.FLEXPORT_PDF_ALLOWED_PROTOCOLS = {"http"}

    interno = _OneShotHTTPServer()
    interno.start()
    server = _RedirectHTTPServer(f"http://127.0.0.1:{interno.port}/interno")
    server.start()
    try:
        html = f'<html><body><img src="http://127.0.0.1:{server.port}/primo"></body></html>'
        utils_extractor.html_to_pdf(html)
    finally:
        server.stop()
        interno.stop()

    assert server.hits == ["/primo"]
    assert interno.hits == [], "il redirect non deve raggiungere un altro indirizzo"


# ################################### DIFETTO 4: FILE HTML VUOTO SU TEMPLATE MANCANTE ################################


def test_html_template_mancante_non_lascia_file_vuoto(make_export, appezzamento, tmp_path):
    """
    Quando 'export.template.template.name' non risolve a nessun template
    installato, render_to_string() solleva PRIMA che il file di destinazione
    venga aperto: nessun file da 0 byte deve restare sul disco.
    """
    from django.template import TemplateDoesNotExist

    from flexport.models import ExportTemplate

    template = ExportTemplate.objects.create(name="assente")
    template.template.name = "questo_template_non_esiste_da_nessuna_parte.html"
    template.save()

    export = make_export(Appezzamento, [("None", "codice", "CODICE")], file_type="html", template=template)
    target = tmp_path / "export.html"
    with pytest.raises(TemplateDoesNotExist):
        export.extractor(filepath=str(target))

    assert not target.exists(), "un render fallito non deve lasciare un file vuoto"
