"""Which export formats this installation can actually write.

The list of formats stays fixed on the model: a value already saved keeps its
label, and the geographic drivers are named by ``get_file_type_display()``. What
a project can really produce depends on the libraries of its environment, and a
format whose library is missing shows up only at extraction time, from deep
inside pandas. The form asks here instead, and offers what works.
"""

from importlib.util import find_spec

# what each format needs, on top of Django and pandas
FORMAT_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "xlsx": ("xlsxwriter",),
    "xls": ("xlwt",),
    "pdf": ("weasyprint",),
    "html": (),
    "csv": (),
    "zip": ("geopandas", "fiona", "shapely"),
    "kml": ("geopandas", "fiona", "shapely"),
    "gml": ("geopandas", "fiona", "shapely"),
    "gpx": ("geopandas", "fiona", "shapely"),
    "gpkg": ("geopandas", "fiona", "shapely"),
    "geojson": ("geopandas", "fiona", "shapely"),
}


def is_installed(module: str) -> bool:
    """True when the module can be imported, without importing it."""
    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):  # a parent package missing, or a broken name
        return False


def has_legacy_excel_engine() -> bool:
    """pandas dropped the xlwt engine in 2.0, so xlwt alone is not enough."""
    try:
        import pandas
    except ImportError:
        return False
    major = pandas.__version__.split(".")[0]
    return major.isdigit() and int(major) < 2


def is_available(file_type: str) -> bool:
    """True when everything this format needs is importable here."""
    if file_type == "xls":
        return is_installed("xlwt") and has_legacy_excel_engine()
    return all(is_installed(module) for module in FORMAT_REQUIREMENTS.get(file_type, ()))


def available_choices(choices, keep: str | None = None) -> list[tuple[str, str]]:
    """The choices this installation can honour, plus the one already saved.

    The saved value is kept whatever its libraries: dropping it would clear the
    configuration of that export the first time somebody opens its page.
    """
    kept = []
    for value, label in choices:
        if not value or value == keep or is_available(value):
            kept.append((value, label))
    return kept
