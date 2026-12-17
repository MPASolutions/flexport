"""Shared fixtures for the flexport test suite."""

import datetime
from decimal import Decimal

import pytest


@pytest.fixture
def geo_libs():
    """Skip the test when the geographic extra (fiona, geopandas, shapely) is not installed."""
    for module in ("fiona", "geopandas", "shapely"):
        pytest.importorskip(module)


@pytest.fixture
def content_type():
    """Return the ContentType of a model from the test app."""
    from django.contrib.contenttypes.models import ContentType

    def _get(model):
        return ContentType.objects.get_for_model(model)

    return _get


@pytest.fixture
def make_export(content_type):
    """Build an Export with one sheet and the given field rows.

    ``fields`` is a list of tuples ``(model_path, field, header)`` or of dicts
    with the same keys plus anything else accepted by FieldExport.
    """
    from flexport.models import Export, FieldExport, SheetExport

    def _make(model, fields, file_type="xlsx", sheet_name="Dati", **kwargs):
        ct = content_type(model)
        export = Export.objects.create(
            action_name=kwargs.pop("action_name", "Test export"),
            file_name=kwargs.pop("file_name", "test"),
            file_type=file_type,
            app_label=ct.app_label,
            model=ct,
            depth=kwargs.pop("depth", 3),
            **kwargs,
        )
        sheet = SheetExport.objects.create(export=export, order=1, sheet_name=sheet_name)
        for position, row in enumerate(fields, start=1):
            if isinstance(row, dict):
                data = dict(row)
            else:
                model_path, field, header = row
                data = {"model": model_path, "field": field, "field_header": header}
            data.setdefault("order", position * 10)
            FieldExport.objects.create(export=export, sheet=sheet, **data)
        return export

    return _make


@pytest.fixture
def appezzamento():
    """One fully populated plot, with its whole relation chain."""
    from tests.testapp.models import Appezzamento, Cantina, Fornitore, SchedaTecnica, Trattamento, Varieta, Zona

    zona = Zona.objects.create(descrizione="Collina")
    cantina = Cantina.objects.create(nome="Cantina Alta", zona=zona)
    fornitore = Fornitore.objects.create(ragione_sociale="Rossi soc. agr.", cantina=cantina)
    scheda = SchedaTecnica.objects.create(note="scheda 1")
    precedente = Appezzamento.objects.create(codice="AP-2024", tipo="B")
    plot = Appezzamento.objects.create(
        codice="AP-2025",
        tipo="A",
        superficie=Decimal("1.25"),
        data_impianto=datetime.date(1998, 4, 1),
        fornitore=fornitore,
        prev_year=precedente,
        scheda=scheda,
    )
    plot.varieta.add(Varieta.objects.create(descrizione="Glera"))
    Trattamento.objects.create(appezzamento=plot, data=datetime.date(2025, 5, 12), prodotto="Zolfo")
    Trattamento.objects.create(appezzamento=plot, data=datetime.date(2025, 6, 2), prodotto="Rame")
    return plot
