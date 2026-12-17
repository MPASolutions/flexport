"""
The first rows an export would produce.

The preview is the extraction itself, run on a handful of records and truncated,
not a second implementation of it: anything else would eventually disagree with
the file people actually download. The export is copied in memory as a
spreadsheet, whatever format it is configured for, and the result is read back
with pandas.
"""

import copy
import io
from typing import TYPE_CHECKING

from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser, AnonymousUser

    from flexport.models import Export

PREVIEW_ROWS = 10
PREVIEW_MAX_ROWS = 200
# what one preview may show, however many rows the relations multiply out
PREVIEW_MAX_OUTPUT = 500


def _positive_int(raw, default: int, maximum: int) -> int:
    """A number of rows out of the query string, or the default when it is not one."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    # zero rows and minus five rows are as meaningful as "banana": clamping them to
    # one showed a single row where ten were meant, and said nothing about why
    if value <= 0:
        return default
    return min(value, maximum)


def explain_empty(export) -> str:
    """
    Why the preview came out empty, said so that it points at what to fix.

    The extractor answers "nothing came out" with an Http404, which reaching the
    browser as a bare 404 reads like a broken page. It is almost never that: most
    of the time the table is simply empty, and the configuration is fine.

    This runs inside the handler of that 404 and asks questions of a model of the
    host project, whose manager can refuse to answer away from its own context: a
    manager of that kind wants the context params of a request. Whatever comes out of that,
    the page still has to say the plain thing rather than turn into a 500.
    """
    try:
        return _explain_empty(export)
    except Exception:  # any manager of the host project, on any ground of its own
        return _("The export produced no rows.")


def _explain_empty(export) -> str:
    model = export.model.model_class()
    if model is None:
        return _("The model this export reads is not in the code any more.")
    if not export.fieldexport_set.exists():
        return _("Nothing to show: this export has no columns configured yet.")
    if not model._default_manager.exists():
        return _("Nothing to show: the table this export reads has no records yet.")
    return _("The export produced no rows.")


def preview_records(export, rows: int) -> list:
    """
    The records to read, as a list.

    A sliced queryset refuses the prefetch the extractor asks for, so the slice
    is resolved here.
    """
    model = export.model.model_class()
    if model is None:
        raise LookupError("the model of this export is not in the code any more")
    return list(model._default_manager.all()[:rows])


def preview_sheets(
    export: "Export",
    rows: int = PREVIEW_ROWS,
    user: "AbstractBaseUser | AnonymousUser | None" = None,
) -> list[dict]:
    """
    One entry per sheet: its name, its headers and its rows, as plain strings.

    The file is produced in memory and read back, so the headers are the final
    ones, deduplicated, in the order the export configures. The columns are the
    ones ``user`` would get in the file.
    """
    import pandas as pd

    records = preview_records(export, rows)

    # the format is forced to a spreadsheet on a copy that is never saved: a
    # shapefile cannot be read back column by column, and it says nothing more.
    # The copy matters: the caller keeps its own export, still a shapefile.
    spreadsheet = copy.copy(export)
    spreadsheet.file_type = "xlsx"
    buffer = io.BytesIO()
    spreadsheet.extractor(filepath=buffer, qs=records, user=user)
    buffer.seek(0)

    sheets = []
    for name, frame in pd.read_excel(buffer, sheet_name=None).items():
        frame = frame.head(PREVIEW_MAX_OUTPUT)
        # pandas has a missing value per kind of column, and each of them has a
        # readable name of its own: nan, NaT, NA. None of them belongs in a cell
        frame = frame.astype(object).where(frame.notna(), "")
        sheets.append(
            {
                "name": name,
                "headers": [str(header) for header in frame.columns],
                "rows": [[str(value) for value in row] for row in frame.itertuples(index=False, name=None)],
                "records_read": len(records),
            }
        )
    return sheets
