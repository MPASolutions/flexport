import functools
import io
import logging
import os
import tempfile
from collections import Counter
from decimal import Decimal

import pandas as pd
import weasyprint
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils.text import capfirst
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)


def _deduplicate_headers(columns: list[str]) -> list[str]:
    """
    Restituisce columns rinominando intestazioni duplicate con suffisso ` A`, ` B`, ...
    progressivo per ogni occorrenza. Le colonne uniche restano invariate.
    Oltre la 26esima occorrenza usa suffisso ` AA`, ` AB`, ... per evitare collisioni.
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


def html_to_pdf(html, filename=None, download=True):
    response = HttpResponse(content_type="application/pdf")
    weasyprint.HTML(string=html).write_pdf(response)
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
                if path["field"] not in [None, "", ""]:
                    fields_name = [path["field"]]
                else:
                    fields_name = [_field.attname for _field in base_model._meta.fields]
                for field_name in fields_name:
                    _obj = base_model()
                    if getattr(_obj, field_name + "_keys", None) is not None:
                        header = getattr(_obj, field_name + "_keys")
                    else:
                        header = path["field_header"]
                    current_level["children"][part]["fields"].append(
                        {
                            "name": field_name,
                            "order": path["order"],
                            "header": header,
                            "style_column_id": path["style_column_id"],
                            "style_field_id": path["style_field_id"],
                            "style_model_id": path["style_model_id"],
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
        attr = getattr(instance, part)
    else:
        attr = getattr(instance, part)
    try:  # seguo FK INVERSE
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
            _value = rgetattr(instance, field["name"])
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
                    "style_model_id": field["style_model_id"],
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
                            "style_model_id": field["style_model_id"],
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
                            "style_model_id": field["style_model_id"],
                        }
                    )
                _rows.append(_row)
            output = add_right(output, _rows)

    elif (type(val) is type({})) or (type(field["header"]) is type([])):  # *** prima era or
        if field["header"] in ["", None]:
            keys = list(val.keys())
        else:
            if field["header"] is not None and type(field["header"]) is type([]):
                keys = field["header"]
            else:  # se hanno messo un testo lo bypasso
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
                            "style_model_id": field["style_model_id"],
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


# ################################# MAIN FUNCTION ##################################


def extractor(export, filepath: str | io.BytesIO = None, qs=None, internal_zip_filename=None, debug=False):
    """
    Configurable export function for model instance attributes/properties to various file formats

    """
    base_model = export.model.model_class()
    if not qs:  # without qs, limit to 300 instances
        qs = base_model.objects.all()[:300]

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
            # xlwt: Library to create spreadsheet files compatible with MS Excel 97/2000/XP/2003 XLS files,
            # on ONLY any platform, with Python 2.6, 2.7, 3.3+
            writer = pd.ExcelWriter(_path, engine="xlwt")  # xlwt is not compatible with Python 3.8+
        else:  # default xlsx
            # XlsxWriter is a Python module for writing files in the Excel 2007+ XLSX file format.
            writer = pd.ExcelWriter(_path, engine="xlsxwriter")
        if debug:
            print("created EXCEL", filepath)

        workbook = writer.book
        STILI = {}
        # If I put it at the top of the file, it causes problems because urls resolves this url first.
        # Because of dynamic actions before models.
        from flexport.models import StyleExport

        # add selected styles to the workbook
        for style in (
            StyleExport.objects.filter(
                Q(
                    id__in=[
                        rgetattr(export.style_model, "id"),
                        rgetattr(export.style_column, "id"),
                    ]
                )
                | Q(id__in=export.fieldexport_set.values_list("style_model__id"))
                | Q(id__in=export.fieldexport_set.values_list("style_column__id"))
            )
            .distinct()
            .order_by("id")
        ):
            STILI[style.id] = workbook.add_format(style.css)
    # #########################################################
    # process each sheet
    dfs = []
    for sheet in export.sheetexport_set.all():
        # create dict structure of the configuration
        paths = sheet.fieldexport_set.values(
            "model", "field", "order", "field_header", "style_column_id", "style_field_id", "style_model_id"
        ).distinct()
        structure = build_nested_structure(base_model, paths)["children"]["None"]
        ROWS_OUT = []
        # elaborate queryset
        if len(list(qs)) > 0:
            models_paths = build_django_paths_models(base_model, paths, debug)
            if debug:
                print(models_paths)
            for j, instance in enumerate(qs.prefetch_related(*models_paths).only()):
                if debug:
                    print(3)
                # data creation
                data = build_nested_data(instance, structure)
                if debug:
                    print("##1##", data)
                data_flat = get_flat_fields(data)
                if debug:
                    print("##2##", data_flat)
                for a in data_flat:
                    ROWS_OUT.append([adapt_value(i["value"]) for i in a])
                # header creation
                if j == 0:
                    num_colonne = len(data_flat)
                    _raw_headers = [i["header"] for i in data_flat[0]]
                    _header_columns = _deduplicate_headers(_raw_headers)
                    if _header_columns != _raw_headers:
                        _dups = sorted({h for h, c in Counter(_raw_headers).items() if c > 1})
                        logger.warning(
                            "flexport extractor export.pk=%s sheet=%s: duplicate headers detected %s; "
                            "renamed with progressive suffix. Raw headers: %s",
                            export.pk,
                            sheet.sheet_name,
                            _dups,
                            _raw_headers,
                        )
                    _sorted_indices = sorted(range(len(_raw_headers)), key=lambda i: data_flat[0][i]["order"])
                    _header_order = [_header_columns[i] for i in _sorted_indices]
            # load the data into sheet
            df = pd.DataFrame(ROWS_OUT)
            df.columns = _header_columns
            # column reordering
            df = df[_header_order]

            # ############################ EXCEL EXPORT #############################

            if export.file_type in ["xlsx", "xls"]:
                # data export
                df.to_excel(writer, sheet_name=sheet.sheet_name, index=False)
                # apply sheet styles
                worksheet = writer.sheets[sheet.sheet_name]
                for j, col in enumerate(data_flat[0]):
                    column_style_id = col["style_column_id"] or rgetattr(export.style_model, "id")
                    if column_style_id is not None and column_style_id > 0:
                        worksheet.conditional_format(
                            1, j, num_colonne + 1, j, {"type": "no_errors", "format": STILI[column_style_id]}
                        )
                    model_style_id = col["style_model_id"] or rgetattr(export.style_model, "id")
                    if model_style_id is not None and model_style_id > 0:
                        worksheet.conditional_format(
                            0, j, 0, j, {"type": "no_errors", "format": STILI[model_style_id]}
                        )
            if len(df.columns) != len(set(df.columns)):
                # Safety: dedup gia' applicata su _header_columns; se ancora duplicati
                # qui c'e' un bug a monte. Logghiamo e applichiamo dedup di emergenza
                # per evitare di rompere export utenti.
                _residual_dups = sorted({c for c, n in Counter(df.columns).items() if n > 1})
                logger.error(
                    "flexport extractor export.pk=%s sheet=%s: residual duplicate columns after dedup: %s. "
                    "Applying emergency dedup.",
                    export.pk,
                    sheet.sheet_name,
                    _residual_dups,
                )
                df.columns = _deduplicate_headers(list(df.columns))
            dfs.append(df)

    if debug:
        print("df", df)

    # ############################ SAVE FILE #############################
    if len(dfs) == 0:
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

        gdf = gpd.GeoDataFrame(
            df, geometry=geocol, crs={"init": "epsg:{}".format(base_model._meta.get_field(fgeo).srid)}
        )

        # cast datetime, date, time otherwise shapefile error: Invalid field type <class 'datetime.date'>
        # only datetime are datetime64, date and time are always object
        for dtcol in gdf.infer_objects().select_dtypes(include=["datetime64"]).columns:
            gdf[dtcol] = gdf[dtcol].dt.strftime("%Y-%m-%d %H:%M:%S")
        # so convert all other object cols (minly string, date, time or all None) to str
        objectcols = gdf.select_dtypes(include="object").columns
        gdf[objectcols] = gdf[objectcols].astype(str).replace({"None": None})  # or .fillna('').astype(str)

        # export to file or zip archive for shapefile (because are multiple files)
        if export.file_type == "zip":
            with tempfile.TemporaryDirectory() as tmpdirname:
                tmpfile = os.path.join(tmpdirname, f"{internal_zip_filename or 'export'}.shz")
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

    elif export.file_type == "html":
        # there should be only one sheet here
        f = open(filepath, "w")
        # INFO: using last df
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,
                "ROWS_RESTORED": df,
            },
        )
        f.write(html)
        f.close()

    elif export.file_type == "pdf":  # there should be only one sheet here
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,
                "ROWS_RESTORED": df,
            },
        )

        return html_to_pdf(html, filename=filepath, download=True)
    else:
        raise Exception(_("No filetype found for saving"))
