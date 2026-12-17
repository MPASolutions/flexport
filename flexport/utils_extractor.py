import csv
import datetime
import functools
import io
import numbers
import os
import tempfile
import urllib.parse
from collections import Counter
from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from flexport.utils import csv_settings_for

if TYPE_CHECKING:
    import pandas
    from django.contrib.auth.models import AbstractBaseUser, AnonymousUser
    from django.db.models import QuerySet

    from flexport.models import Export


def _deduplicate_headers(columns: list[str]) -> list[str]:
    """
    Rename duplicate column headers with a progressive suffix (` A`, ` B`, ...,
    ` Z`, ` AA`, ` AB`, ...). Unique headers are returned unchanged.
    Used to keep the exported dataframe column names unique without aborting
    the extraction when the underlying configuration produces collisions.
    """

    def _suffix(idx: int) -> str:
        # 0 -> "A", 25 -> "Z", 26 -> "AA", 27 -> "AB", ...
        chars = []
        n = idx
        while True:
            chars.append(chr(ord("A") + (n % 26)))
            n = n // 26 - 1
            if n < 0:
                break
        return "".join(reversed(chars))

    total = Counter(columns)
    seen: Counter[str] = Counter()
    new_columns: list[str] = []
    for col in columns:
        if total[col] > 1:
            new_columns.append(f"{col} {_suffix(seen[col])}")
            seen[col] += 1
        else:
            new_columns.append(col)
    return new_columns


# ################################# BASE PDF FUNCTIONS ##################################

# weasyprint's default fetcher accepts http, https, ftp, file and data with no
# restriction. A PDF template that puts a domain-controlled value in an <img src>,
# <link href> or CSS url() would make the server fetch it, reaching internal hosts
# (SSRF) or the local filesystem (LFI via file://). https and data cover every
# legitimate use of a template (a remote logo, an inlined image) without either risk.
DEFAULT_PDF_ALLOWED_PROTOCOLS = frozenset({"https", "data"})


def _allowed_protocols() -> frozenset[str]:
    """The schemes a pdf may fetch: FLEXPORT_PDF_ALLOWED_PROTOCOLS or the safe default."""
    return frozenset(getattr(settings, "FLEXPORT_PDF_ALLOWED_PROTOCOLS", DEFAULT_PDF_ALLOWED_PROTOCOLS))


@functools.cache
def _weasyprint_url_fetcher_class() -> type | None:
    """
    The URLFetcher class of weasyprint, None before 68 which has no such class.

    weasyprint 68 brought the URLFetcher class, 70 removed default_url_fetcher and the
    plain callables. Imported on first use: weasyprint is heavy and only the pdf needs it.
    """
    try:
        from weasyprint import URLFetcher
    except ImportError:
        return None
    return URLFetcher


def _allowed_url_fetcher(url):
    """
    Fetch what a document template asks for, and only over the schemes allowed.

    The plain callable for weasyprint before 68, which has no URLFetcher class
    (70 is the version the package is developed against).
    """
    from weasyprint import default_url_fetcher

    allowed = _allowed_protocols()
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in allowed:
        raise ValueError("flexport: the %s scheme is not allowed while building a pdf" % (scheme or "empty"))
    return default_url_fetcher(url)


def _pdf_url_fetcher() -> Callable[[str], object]:
    """
    The url_fetcher given to weasyprint, limited to the allowed schemes.

    From 70 weasyprint only accepts a URLFetcher. Redirects are not followed, as in
    the default_url_fetcher of 68 and 69: the URLFetcher keeps a redirect it refused
    and opens it on the next resource of the document. A new one per document, so
    the threads of a worker never share one.
    """
    url_fetcher_class = _weasyprint_url_fetcher_class()
    if url_fetcher_class is None:
        return _allowed_url_fetcher
    return url_fetcher_class(allowed_protocols=_allowed_protocols(), allow_redirects=False)


def html_to_pdf(html, filename=None, download=True):
    import weasyprint

    response = HttpResponse(content_type="application/pdf")
    weasyprint.HTML(string=html, url_fetcher=_pdf_url_fetcher()).write_pdf(response)
    if filename is not None:
        if download is True:
            response["Content-Disposition"] = "attachment; filename=%s.pdf" % (filename)
        else:
            response["Content-Disposition"] = "filename=%s.pdf" % (filename)
    return response


def create_pdf(request, template, context):
    html = render_to_string(template, context)
    return html_to_pdf(html)


# ################################# BASE UTILS FUNCTIONS ##################################


def adapt_value(value):
    if type(value) is not Decimal:
        return value
    else:
        return float(value)


# A text starting with one of these is read as a formula by a spreadsheet (OWASP
# CSV Injection): "+", "-" and "@" open one as well as "=", and a leading tab or
# carriage return hides the character that follows from the check of some programs.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _neutralize_formula(value: object, every_prefix: bool = False) -> object:
    """
    Defuse formula/DDE injection in xlsx and csv cells (OWASP CSV/Formula Injection).

    xlsxwriter writes a real OOXML formula, executed by Excel or LibreOffice on
    open, for a string starting with "=" (gated by its own "strings_to_formulas"
    option) or with "{=" and ending with "}" (an array formula, written
    unconditionally, ignoring that option): those two are always prefixed. A csv
    has no types at all, so there ``every_prefix`` covers every text starting
    with one of FORMULA_PREFIXES, which is a formula to whoever opens it; an xlsx
    asks for it with FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES, since a file saved
    again as csv turns those texts into formulas. Prefixing with an apostrophe
    keeps the content but makes it a plain string. Numbers are not touched: a
    negative amount is a value, not a text.
    """
    if not isinstance(value, str):
        return value
    prefixes = FORMULA_PREFIXES if every_prefix else ("=",)
    if value.startswith(prefixes) or (value.startswith("{=") and value.endswith("}")):
        return "'" + value
    return value


def csv_cell(value: object, export: "Export") -> str:
    """
    The text of one csv cell, written the way the export asks.

    Dates and numbers are formatted here and not by pandas: its options only reach
    the columns it typed itself, while the cells of an export hold python objects.
    A Decimal is written as it is, without passing through a float. The text is
    neutralized before the formatting, so a negative number stays a number.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "%s" % value
    if isinstance(value, datetime.datetime):
        # an aware value is written in the local time of the project, as the people
        # reading the file count their days: in UTC an evening falls on the next day
        if timezone.is_aware(value):
            value = timezone.localtime(value).replace(tzinfo=None)
        if export.csv_datetime_format:
            return value.strftime(export.csv_datetime_format)
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, datetime.date):
        if export.csv_date_format:
            return value.strftime(export.csv_date_format)
        return value.isoformat()
    if isinstance(value, numbers.Integral):  # numpy integers too, which are not int
        return "%d" % value
    if isinstance(value, (Decimal, numbers.Real)):
        # numpy floats too. Written in plain notation: 1e-07 is not a number to a
        # spreadsheet. The empty cells pandas leaves behind are nan, and an infinite
        # value has no plain notation at all, so both leave the cell empty.
        number = value if isinstance(value, Decimal) else Decimal(float.__repr__(float(value)))
        if not number.is_finite():
            return ""
        return format(number, "f").replace(".", export.csv_decimal_separator or ".")
    return _neutralize_formula("%s" % value, every_prefix=True)


def write_csv(df: "pandas.DataFrame", export: "Export", filepath: str | io.BytesIO) -> None:
    """
    Write one sheet as csv, with the separators, the encoding and the dates the export asks for.

    The header is neutralized as well: a column named by a dictionary key comes from
    the data, not from the configuration.
    """
    text = io.StringIO()
    writer = csv.writer(text, delimiter=export.csv_delimiter or ",", lineterminator="\r\n")
    writer.writerow([_neutralize_formula("%s" % header, every_prefix=True) for header in df.columns])
    for row in df.itertuples(index=False, name=None):
        writer.writerow([csv_cell(value, export) for value in row])
    content = text.getvalue().encode("utf-8-sig" if export.csv_bom else "utf-8")
    if type(filepath) is str:
        with open(filepath, "wb") as handle:
            handle.write(content)
    else:
        filepath.write(content)


def column_kind(values) -> str:
    """
    The kind of a column, read off the first value that says something.

    The kind comes from the data and not from the Django field, so it holds for
    properties and for the columns a dictionary generates as well. The order of
    the checks matters: bool is a subclass of int, and datetime one of date.
    """
    for value in values:
        if value is None or value == "":
            continue
        if isinstance(value, float) and value != value:  # the empty cells pandas leaves behind
            continue
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, datetime.datetime):
            return "datetime"
        if isinstance(value, datetime.date):
            return "date"
        if isinstance(value, datetime.time):
            return "time"
        if isinstance(value, int):
            return "integer"
        if isinstance(value, (float, Decimal)):
            return "decimal"
        if isinstance(value, str):
            return "text"
        return ""
    return ""


def read_attribute(instance, name: str):
    """
    The value of one configured attribute, and nothing else.

    ``rgetattr`` walks a dotted chain, which is what the configuration needs for
    the internal calls but not for a column: a column names one attribute of one
    model. Left unchecked, a path like ``_meta.app_config.models_module.settings
    .SECRET_KEY`` reads the secret key of the project and writes it into a cell.
    Nothing legitimate uses either a dot or a leading underscore here, so both
    are refused and the column comes out empty.
    """
    if not name or "." in name or name.startswith("_"):
        return None
    return rgetattr(instance, name)


def rgetattr(instance=None, field=""):
    """
    Custom robust getattr because Instance can be None
    """
    if instance is None or field == "":
        return None
    else:
        try:
            out = instance
            for lnk in field.split("."):
                out = getattr(out, lnk)
            return out
        except Exception:
            return None


# ################################# UTIL FUNCTIONS ##################################


def build_nested_structure(base_model_origin, paths):
    """
    It is used to create a summary dictionary with all the paths set in the export
    """
    output = {"fields": [], "children": {}}
    for path in paths:
        base_model = base_model_origin
        current_level = output  # I load the initial one and append all the paths
        __path = path["model"].split(".")
        for j, part in enumerate(__path):
            if part != "None":
                base_model = base_model._meta.get_field(part).related_model
            if part not in current_level["children"]:
                current_level["children"][part] = {"fields": [], "children": {}, "model": base_model}
            if len(__path) == j + 1:  # if at the end of the path
                every_field = path["field"] in [None, ""]
                if not every_field:
                    fields_name = [path["field"]]
                else:
                    excluded = {
                        name.strip() for name in (path.get("all_fields_exclude") or "").split(",") if name.strip()
                    }
                    fields_name = [
                        _field.attname
                        for _field in base_model._meta.fields
                        if _field.attname not in excluded and _field.name not in excluded
                    ]
                for field_name in fields_name:
                    _obj = base_model()
                    # <name>_styles is the twin of <name>_keys: it names, per key,
                    # the style of the column that key produces. Without it the
                    # whole family shares the style configured on the row, which
                    # is wrong as soon as the keys hold different kinds of value.
                    styles_by_key = getattr(_obj, field_name + "_styles", None)
                    if not isinstance(styles_by_key, dict):
                        styles_by_key = {}
                    if getattr(_obj, field_name + "_keys", None) is not None:
                        header = getattr(_obj, field_name + "_keys")
                    elif every_field:
                        # one header per column, taken from the field itself: a single
                        # configured header repeated would come out as "NAME A", "NAME B"
                        header = None
                    else:
                        header = path["field_header"]
                    current_level["children"][part]["fields"].append(
                        {
                            "name": field_name,
                            "order": path["order"],
                            "header": header,
                            "style_column_id": path["style_column_id"],
                            "style_field_id": path["style_field_id"],
                            "styles_by_key": styles_by_key,
                        }
                    )
            current_level = current_level["children"][part]
    return output


def build_django_paths_models(base_model_origin, paths, debug=False):
    OUT = []
    for path in paths:
        base_model = base_model_origin
        __path = path["model"].replace("None.", "").replace("None", "").split(".")
        if __path != [""]:
            __full_path = ""
            __path_internal = []
            for _path in __path:
                if debug:
                    print(base_model, _path)
                if _path != "":
                    field = base_model._meta.get_field(_path)
                    base_model = field.related_model
                    if hasattr(field, "get_related_field"):
                        __path_internal.append(field.get_accessor_name())
                    else:
                        __path_internal.append(getattr(field, "name"))
            __full_path = "__".join(__path_internal)
            if __full_path != "" and __full_path not in OUT:
                OUT.append(__full_path)
    return OUT


def _get_instances(instance, part):
    """
    Utility function for extracting path instances
    """
    if instance is None:
        return []

    field = instance._meta.get_field(part)
    if hasattr(field, "get_accessor_name"):
        part = field.get_accessor_name()
        try:
            attr = getattr(instance, part)
        except ObjectDoesNotExist:  # a reverse one to one without its record: empty cells
            return []
    else:
        attr = getattr(instance, part)
    try:  # following the reverse foreign keys
        _instances = attr.all()
    except Exception:  # follow direct FK
        try:
            _instances = [attr]
        except Exception:  # example for ONETOONE there is None
            _instances = []

    return _instances


def get_fields(instance, structure):
    _fields = []
    for field in structure["fields"]:
        if instance is None:
            _value = None
        else:
            _value = read_attribute(instance, field["name"])
        if field["header"] not in ["", None]:
            header = field["header"]
        else:
            try:
                header = capfirst(structure["model"]._meta.get_field(field["name"]).verbose_name.strip())
            except Exception:
                header = field["header"] or field["name"]
        if type(_value) is functools.partial:
            _value = _value()
        _fields.append(
            {
                field["name"]: {
                    "value": _value,
                    "order": field["order"],
                    "header": header,
                    "style_column_id": field["style_column_id"],
                    "style_field_id": field["style_field_id"],
                    "styles_by_key": field.get("styles_by_key") or {},
                }
            }
        )
    return _fields


def build_nested_data(instance, structure):  # structure = {'children':DICT, 'fields': []}
    children = {}
    for key, value in structure["children"].items():
        _instances = _get_instances(instance, key)  # are all instances given by the single children key
        children[key] = []
        for _instance in _instances:
            children[key].append(build_nested_data(_instance, value))
        if len(children[key]) == 0:  # create the structure with name as element value
            children[key].append(build_nested_data(None, value))
    return {"children": children, "fields": get_fields(instance, structure)}


def add_right(fields_groups, new_fields):  # at least [[]] , [[]]
    if len(new_fields) == 0:
        return fields_groups
    if len(fields_groups) == 0:
        return new_fields
    _out = []
    for fields_group in fields_groups:
        for new_field in new_fields:
            _out.append(fields_group + new_field)
    return _out


def add_field(output, _field):
    key, field = [i for i in _field.items()][0]
    val = field["value"]
    if type(val) is functools.partial:
        val = val()
    styles_by_key = field.get("styles_by_key") or {}

    if (type(field["header"]) is not type([])) and (type(val) not in [type({}), type([])]):
        output = add_right(output, [[field]])

    elif type(val) is type([]):
        _output = []

        if len(val) > 0 and type(val[0]) is not type({}):
            for j, _val in enumerate(val):
                header = capfirst(
                    field["header"] if (field["header"] not in ["", "", None]) else key.replace("_", " ").strip()
                )
                _output.append(
                    [
                        {
                            "value": _val,
                            "order": field["order"],
                            "header": header,
                            "style_column_id": field["style_column_id"],
                            "style_field_id": field["style_field_id"],
                            "style_column_name": None,
                        }
                    ]
                )
            output = add_right(output, _output)

        if len(val) > 0 and type(val[0]) is type({}):
            _rows = []
            for j, _val in enumerate(val):
                _row = []
                if field["header"] is None:
                    keys = list(_val.keys())
                else:
                    keys = field["header"]
                for key in keys:
                    _row.append(
                        {
                            "value": _val.get(key, None),
                            "order": field["order"],
                            "header": capfirst(key.replace("_", " ").strip()),
                            "style_column_id": field["style_column_id"],
                            "style_field_id": field["style_field_id"],
                            "style_column_name": styles_by_key.get(key),
                        }
                    )
                _rows.append(_row)
            output = add_right(output, _rows)

    elif (type(val) is type({})) or (type(field["header"]) is type([])):  # it used to be an or here
        if field["header"] in ["", None]:
            keys = list(val.keys())
        else:
            if field["header"] is not None and type(field["header"]) is type([]):
                keys = field["header"]
            else:  # a text written in there is left alone
                keys = list(val.keys())

        for key in keys:
            output = add_right(
                output,
                [
                    [
                        {
                            "value": val.get(key, None) if val is not None else None,
                            "order": field["order"],
                            "header": capfirst(key.replace("_", " ").strip()),
                            "style_column_id": field["style_column_id"],
                            "style_field_id": field["style_field_id"],
                            "style_column_name": styles_by_key.get(key),
                        }
                    ]
                ],
            )

    return output


def get_flat_fields(data, output=None):
    # INFO: Returns [[A,B,C]] or [[A,B,C1],[A,B,C2]] if one or more fields returns multiple values.
    # INFO: This properly traverses the entire structure created containing the data... now it must be flattened.
    # INFO: Be careful -> here I also have to duplicate the rows and append data inside (only on that path).
    if output is None:
        output = []
    for field in data["fields"]:
        output = add_field(output, field)  # this works with dict, list, list(dict) fields, etc.
    for key, child in data[
        "children"
    ].items():  # each children has a key -> if I have [] I make space, otherwise I duplicate the rows if > 1
        _output = []
        for _c in child:
            _output += get_flat_fields(_c)
        output = add_right(output, _output)
    return output


def _load_named_styles(workbook, names, formats: dict, widths: dict, properties: dict, debug: bool = False) -> dict:
    """
    Add the styles a model named through <name>_styles to the workbook.

    Which styles those are is only known after the records have been read, so
    they cannot join the ones loaded up front. A name nobody knows is skipped in
    silence: a model naming a style this project never installed must not stop
    the export.
    """
    from flexport.models import StyleExport

    wanted = {name for name in names if name}
    if not wanted:
        return {}

    by_name = {}
    for style in StyleExport.objects.filter(name__in=wanted).order_by("id"):
        by_name[style.name] = style.id
        if style.id in formats:
            continue
        try:
            formats[style.id] = workbook.add_format(style.to_xlsxwriter(debug=debug))
            properties[style.id] = style.to_xlsxwriter(debug=debug)
        except Exception as error:  # a broken style must not sink the whole export
            if debug:
                print("flexport: style %s ignored (%s)" % (style.pk, error))
            formats[style.id] = workbook.add_format({})
            properties[style.id] = {}
        widths[style.id] = style.column_width

    if debug:
        missing = sorted(wanted - set(by_name))
        if missing:
            print("flexport: styles named but not installed: %s" % ", ".join(missing))
    return by_name


def _load_default_styles(workbook, formats: dict, widths: dict, properties: dict, debug: bool = False) -> dict:
    """
    Add the styles that stand for a kind of column, and say which is which.

    They are the last step of the cascade, so they are wanted whatever the
    export configures. There are at most as many as there are kinds.
    """
    from flexport.models import StyleExport

    chosen = {}
    for style in StyleExport.objects.exclude(default_for="").order_by("id"):
        chosen[style.default_for] = style.id
        if style.id in formats:
            continue
        try:
            formats[style.id] = workbook.add_format(style.to_xlsxwriter(debug=debug))
            properties[style.id] = style.to_xlsxwriter(debug=debug)
        except Exception as error:  # a broken style must not sink the whole export
            if debug:
                print("flexport: style %s ignored (%s)" % (style.pk, error))
            formats[style.id] = workbook.add_format({})
            properties[style.id] = {}
        widths[style.id] = style.column_width
    if debug and chosen:
        print("flexport: default styles %s" % chosen)
    return chosen


def _restyle_dates(worksheet, column, position: int, workbook, properties: dict, cache: dict) -> None:
    """
    Write the date cells of a column again, with the style on them.

    pandas hands every date to the writer with a number format of its own, and a
    format written on the cell beats the one set_column carries for the column.
    The cells are therefore written a second time with a format that merges the
    style and a date number format, so a styled column looks the same whatever
    it holds.

    The style keeps its own number format when it has one: whoever wrote it was
    talking about these very cells.
    """

    values = list(column)
    if not any(isinstance(value, (datetime.date, datetime.datetime)) for value in values):
        return

    with_time = any(
        isinstance(value, datetime.datetime) and (value.hour or value.minute or value.second) for value in values
    )
    default_format = "yyyy-mm-dd hh:mm:ss" if with_time else "yyyy-mm-dd"
    merged = dict(properties)
    merged.setdefault("num_format", default_format)

    key = (id(properties), default_format)
    if key not in cache:
        cache[key] = workbook.add_format(merged)

    for offset, value in enumerate(values, start=1):
        # an empty cell of a datetime column is NaT for pandas, a datetime that cannot be written
        if isinstance(value, (datetime.date, datetime.datetime)) and value == value:
            worksheet.write_datetime(offset, position, value, cache[key])


# ################################# MAIN FUNCTION ##################################


def is_column_allowed(permission: str, user: "AbstractBaseUser | AnonymousUser | None") -> bool:
    """
    Whether the user gets a column that asks for a permission.

    A column without a permission is for everybody. One with a permission is left
    out when nobody is named: an extraction run without a user cannot tell who
    is going to read the file.
    """
    if not permission:
        return True
    return user is not None and user.has_perm(permission)


def extractor(
    export: "Export",
    filepath: str | io.BytesIO | None = None,
    qs: "QuerySet | list | None" = None,
    internal_zip_filename: str | None = None,
    debug: bool = False,
    user: "AbstractBaseUser | AnonymousUser | None" = None,
) -> io.BytesIO | HttpResponse | None:
    """
    Configurable export function for model instance attributes/properties to various file formats

    The columns with a permission come out only when ``user`` holds it.
    """
    import pandas as pd

    base_model = export.model.model_class()
    if qs is None:  # without a queryset, read a bounded slice of the table
        limit = getattr(settings, "FLEXPORT_DEFAULT_QUERYSET_LIMIT", 300)
        qs = base_model.objects.all()[:limit]
        if debug:
            print("no queryset given, limited to", limit, "records")

    # #########################################################
    if type(filepath) is str:  # writes to filesystem with the same name => concurrency
        _path = str(filepath)
        if os.path.exists(filepath):
            try:
                os.unlink(filepath)
            except Exception:
                raise Exception(_("Cannot delete old temporary file: %(filepath)s") % ({"filepath": filepath}))
    else:
        _path = filepath

    # ############################ EXCEL HEADER #############################
    if export.file_type in ["xlsx", "xls"]:
        if export.file_type == "xls":
            # pandas dropped the xlwt engine in 2.0, so the legacy Excel 97/2003
            # format has no writer any more. Say so instead of failing on an
            # opaque "No Excel writer" deep inside pandas.
            try:
                writer = pd.ExcelWriter(_path, engine="xlwt")
            except ValueError as error:
                raise Exception(
                    _(
                        "The legacy xls format is no longer supported by pandas. "
                        "Switch this export to xlsx. (%(error)s)"
                    )
                    % {"error": error}
                )
        else:  # default xlsx
            # XlsxWriter is a Python module for writing files in the Excel 2007+ XLSX file format.
            writer = pd.ExcelWriter(_path, engine="xlsxwriter")
        if debug:
            print("created EXCEL", filepath)

        workbook = writer.book
        STILI = {}
        STILE_LARGHEZZE = {}
        # the raw properties are kept as well: a date cell needs a format built
        # from the style plus a date number format, which add_format cannot merge
        STILE_PROPRIETA = {}
        # If I put it at the top of the file, it causes problems because urls resolves this url first.
        # Because of dynamic actions before models.
        from flexport.models import StyleExport

        # add selected styles to the workbook
        for style in (
            StyleExport.objects.filter(
                Q(
                    id__in=[
                        rgetattr(export.style_column, "id"),
                        rgetattr(export.style_field, "id"),
                    ]
                )
                | Q(id__in=export.fieldexport_set.values_list("style_column__id"))
                | Q(id__in=export.fieldexport_set.values_list("style_field__id"))
            )
            .distinct()
            .order_by("id")
        ):
            try:
                STILI[style.id] = workbook.add_format(style.to_xlsxwriter(debug=debug))
                STILE_PROPRIETA[style.id] = style.to_xlsxwriter(debug=debug)
            except Exception as error:  # a broken style must not sink the whole export
                if debug:
                    print("flexport: style %s ignored (%s)" % (style.pk, error))
                STILI[style.id] = workbook.add_format({})
                STILE_PROPRIETA[style.id] = {}
            STILE_LARGHEZZE[style.id] = style.column_width
    # #########################################################
    # process each sheet
    dfs = []
    as_csv = csv_settings_for(export.file_type)
    as_excel = export.file_type in ["xlsx", "xls"]
    # a spreadsheet shows TRUE and FALSE in the language of the program: a project
    # can ask for the yes and no of its own language instead
    boolean_labels = as_excel and getattr(settings, "FLEXPORT_XLSX_BOOLEAN_LABELS", False)
    sheets = list(export.sheetexport_set.all().order_by("order"))
    if as_csv:
        # a csv has room for one sheet: the first one configured, and never another
        # one in its place when this user may read none of its columns
        sheets = sheets[:1]
    # whether a sheet came out empty because of the permissions of its columns
    refused = False
    # A workbook cannot hold two sheets under one name: the writer would drop
    # the first one and nobody would be told. The names are made distinct the
    # same way the headers are.
    sheet_names = dict(zip([sheet.pk for sheet in sheets], _deduplicate_headers([s.sheet_name for s in sheets])))
    for sheet in sheets:
        sheet_name = sheet_names.get(sheet.pk, sheet.sheet_name)
        # create dict structure of the configuration, without the columns this user may not read
        configured = list(
            sheet.fieldexport_set.values(
                "model",
                "field",
                "order",
                "field_header",
                "all_fields_exclude",
                "style_column_id",
                "style_field_id",
                "permission",
            ).distinct()
        )
        paths = [path for path in configured if is_column_allowed(path["permission"], user)]
        refused = refused or bool(configured and not paths)
        if not paths:
            # a sheet with no column has nothing to build a structure from, and
            # asking for one used to end in KeyError: 'None'
            if debug:
                print("flexport: sheet %s has no column, skipped" % sheet.sheet_name)
            continue
        structure = build_nested_structure(base_model, paths)["children"]["None"]
        ROWS_OUT = []
        # A dict property does not have to carry the same keys on every record,
        # and a record met later can bring a column the first one never had. The
        # columns are therefore the union of everything seen, and a row that has
        # nothing to say about a column leaves its cell empty. Reading the
        # columns off the first record alone used to end in "Length mismatch".
        descriptors = {}
        column_order = []
        # elaborate queryset: iterate once, a plain list of instances is allowed too
        models_paths = build_django_paths_models(base_model, paths, debug)
        if debug:
            print(models_paths)
        records = qs.prefetch_related(*models_paths) if hasattr(qs, "prefetch_related") else qs
        for j, instance in enumerate(records):
            # data creation
            data = build_nested_data(instance, structure)
            if debug:
                print("##1##", data)
            data_flat = get_flat_fields(data)
            if debug:
                print("##2##", data_flat)
            for flat_row in data_flat:
                raw_headers = [item["header"] for item in flat_row]
                names = _deduplicate_headers(raw_headers)
                if debug and j == 0 and names != raw_headers:
                    _dups = sorted({h for h, c in Counter(raw_headers).items() if c > 1})
                    print(
                        f"## duplicate headers in export.pk={export.pk} "
                        f"sheet={sheet_name}: {_dups} ## raw={raw_headers}"
                    )
                row = {}
                for name, item in zip(names, flat_row):
                    if name not in descriptors:
                        descriptors[name] = item
                        column_order.append(name)
                    # a csv is text: the Decimal is written as it is, a float would
                    # bring its rounding into the file
                    row[name] = item["value"] if as_csv else adapt_value(item["value"])
                    if boolean_labels and isinstance(item["value"], bool):
                        row[name] = _("Yes") if item["value"] else _("No")
                    if as_excel and isinstance(item["value"], datetime.datetime) and timezone.is_aware(item["value"]):
                        # a spreadsheet has no time zones and pandas refuses to write one:
                        # local wall time. The other formats keep the value as it is
                        row[name] = timezone.localtime(item["value"]).replace(tzinfo=None)
                ROWS_OUT.append(row)

        if column_order:
            # load the data into sheet: for a csv the cells stay python objects, or
            # pandas would turn an integer column with an empty cell into floats
            df = pd.DataFrame(ROWS_OUT, columns=column_order, dtype=object if as_csv else None)
            # column reordering: sorted is stable, so columns sharing an order
            # keep the sequence they were met in
            _header_order = sorted(column_order, key=lambda name: descriptors[name]["order"])
            df = df[_header_order]

            # ############################ EXCEL EXPORT #############################

            if export.file_type in ["xlsx", "xls"]:
                # data export: a cell coming from the database must not turn into a
                # formula (see _neutralize_formula); a project that writes formulas
                # into export fields on purpose can opt back in via settings.
                if not getattr(settings, "FLEXPORT_XLSX_ALLOW_FORMULAS", False):
                    every_prefix = getattr(settings, "FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES", False)
                    df = df.map(_neutralize_formula, every_prefix=every_prefix)
                    # The header too: a dictionary key or a configured heading such as
                    # "=1+1" was written as a real formula. The styles below look the
                    # columns up by their final name, so they follow the rename.
                    headers = {name: _neutralize_formula(name, every_prefix=every_prefix) for name in df.columns}
                    df = df.rename(columns=headers)
                    descriptors = {headers.get(name, name): item for name, item in descriptors.items()}
                df.to_excel(writer, sheet_name=sheet_name, index=False)
                date_formats = {}
                # the styles named by the <name>_styles convention are only known
                # once the records have been read, so they join the workbook here
                named_styles = _load_named_styles(
                    workbook,
                    {item.get("style_column_name") for item in descriptors.values()},
                    STILI,
                    STILE_LARGHEZZE,
                    STILE_PROPRIETA,
                    debug,
                )
                # the last step of the cascade: what a column takes when neither
                # it nor its export says anything about its style
                default_styles = _load_default_styles(workbook, STILI, STILE_LARGHEZZE, STILE_PROPRIETA, debug)
                # apply sheet styles
                worksheet = writer.sheets[sheet_name]
                # the descriptors are keyed by final header, so a column keeps its
                # own style whatever position the reordering gave it
                for position, header in enumerate(df.columns):
                    col = descriptors.get(header)
                    if col is None:
                        continue

                    header_style_id = (
                        col["style_field_id"] or rgetattr(export.style_field, "id") or default_styles.get("header")
                    )
                    column_style_id = (
                        named_styles.get(col.get("style_column_name"))
                        or col["style_column_id"]
                        or rgetattr(export.style_column, "id")
                        or default_styles.get(column_kind(df[header]))
                    )

                    width = STILE_LARGHEZZE.get(column_style_id)
                    if column_style_id or width:
                        worksheet.set_column(
                            position, position, width, STILI.get(column_style_id) if column_style_id else None
                        )
                    if header_style_id and header_style_id in STILI:
                        # rewriting a cell is allowed and the last write wins
                        worksheet.write(0, position, header, STILI[header_style_id])
                    if column_style_id:
                        _restyle_dates(
                            worksheet,
                            df[header],
                            position,
                            workbook,
                            STILE_PROPRIETA.get(column_style_id) or {},
                            date_formats,
                        )

                if export.freeze_header:
                    worksheet.freeze_panes(1, 0)
                if export.autofilter and len(df.columns):
                    worksheet.autofilter(0, 0, len(ROWS_OUT), len(df.columns) - 1)
            # Safety net: dedup has already been applied on _header_columns above.
            # If duplicates somehow survived (e.g. dataframe reshaped downstream),
            # rename them here to keep the file consistent instead of failing.
            if len(df.columns) != len(set(df.columns)):
                df.columns = _deduplicate_headers(list(df.columns))
            dfs.append(df)

    if debug:
        print("df", df)

    # ############################ SAVE FILE #############################
    if len(dfs) == 0:
        # nothing to write because every column asks for a permission this user
        # lacks is a refusal, not a missing file
        if refused:
            raise PermissionDenied
        raise Http404

    if filepath is None:
        _path.seek(0)
        return _path

    if export.file_type in ["xlsx", "xls"]:
        if debug:
            print("save EXCEL")
        if hasattr(writer, "save"):
            writer.save()
        else:
            writer.close()
        if debug:
            print("saved EXCEL")

    elif export.file_type in [
        "zip",
        "kml",
        "gml",
        "gpx",
        "gpkg",
        "geojson",
    ]:  # there should be only one sheet here
        # IMPORT ONLY FOR THIS TYPE OF EXPORT

        import fiona
        import geopandas as gpd
        from django.contrib.gis.db.models import GeometryField
        from shapely import wkt

        if debug:
            print("save SHP")

        # find first model geometry field configured in flexport columns
        fgeo = None
        geo_field = None
        for f in base_model._meta.fields:
            if issubclass(type(f), GeometryField):
                geocol = capfirst(f.verbose_name.strip())
                if geocol in df.columns:
                    fgeo = f.name
                    geo_field = f
                    break
        if fgeo is None:
            raise Http404

        # build geodaframe from df and geometry field
        df[geocol] = df[geocol].apply(
            lambda x: wkt.loads(x.wkt) if x is not None else wkt.loads(geo_field.geom_type + " EMPTY")
        )

        # the "+init=epsg:" form is deprecated since PROJ 6 and fails without a
        # database context: the authority string is the portable spelling
        gdf = gpd.GeoDataFrame(df, geometry=geocol, crs="EPSG:{}".format(base_model._meta.get_field(fgeo).srid))

        # cast datetime, date, time otherwise shapefile error: Invalid field type <class 'datetime.date'>
        # only datetime are datetime64, date and time are always object
        for dtcol in gdf.infer_objects().select_dtypes(include=["datetime64"]).columns:
            gdf[dtcol] = gdf[dtcol].dt.strftime("%Y-%m-%d %H:%M:%S")
        # so convert all other object cols (minly string, date, time or all None) to str
        objectcols = gdf.select_dtypes(include=["object", "string"]).columns
        gdf[objectcols] = gdf[objectcols].astype(str).replace({"None": None})  # or .fillna('').astype(str)

        # export to file or zip archive for shapefile (because are multiple files)
        if export.file_type == "zip":
            with tempfile.TemporaryDirectory() as tmpdirname:
                # strip extension (e.g. ".zip") to avoid double extension in internal shapefile names
                basename = os.path.splitext(internal_zip_filename)[0] if internal_zip_filename else "export"
                # keep only the last path segment: a configured name must never write
                # outside the temporary directory through a "../" traversal
                basename = os.path.basename(basename) or "export"
                tmpfile = os.path.join(tmpdirname, f"{basename}.shz")
                gdf.to_file(tmpfile, driver="ESRI Shapefile")
                if type(filepath) is str:
                    with open(filepath, "wb") as f:
                        f.write(open(tmpfile, "rb").read())
                else:
                    filepath.write(open(tmpfile, "rb").read())
        elif export.file_type == "kml":
            fiona.supported_drivers["KML"] = "rw"
            gdf.to_file(filepath, driver=export.get_file_type_display(), engine="fiona")
            # https://geopandas.org/en/latest/docs/user_guide/fiona_to_pyogrio.html
            # https://geopandas.org/en/stable/docs/changelog.html
            # io_engine: Starting from GeoPandas version 1.0, the global default has changed from Fiona to Pyogrio.
            # pyogrio engine mixes dataframe columns with native KML attributes (name and description)
            # fiona engine (old default) seems to export them correctly (see issue below with fix)
            # Field names mixed up writing via "KML" driver: https://github.com/Toblerity/Fiona/issues/916
            # Fix schema mapping if driver includes default fields: https://github.com/Toblerity/Fiona/pull/918
        else:
            gdf.to_file(filepath, driver=export.get_file_type_display())

        if debug:
            print("saved SHP")

    elif as_csv:
        write_csv(dfs[0], export, filepath)

    elif export.file_type == "html":
        # there should be only one sheet here
        # INFO: using last df
        # render before opening the destination file: a missing or broken template
        # raises here and must not leave a truncated, empty file behind
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,
                "ROWS_RESTORED": df,
            },
        )
        if type(filepath) is str:
            with open(filepath, "w") as f:
                f.write(html)
        else:
            filepath.write(html.encode("utf-8"))

    elif export.file_type == "pdf":  # there should be only one sheet here
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,
                "ROWS_RESTORED": df,
            },
        )

        if type(filepath) is str:
            return html_to_pdf(html, filename=filepath, download=True)
        # a buffer is what the caller serves: the pdf goes into it, not into a response nobody reads
        filepath.write(html_to_pdf(html).content)
    else:
        raise Exception(_("Unknown file type, nothing was saved"))
