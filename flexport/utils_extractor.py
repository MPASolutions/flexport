import functools
import os
import pprint
from decimal import Decimal

import pandas as pd
import weasyprint
from django.apps import apps
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils.text import capfirst
from django.utils.translation import gettext as _

pp = pprint.PrettyPrinter(indent=2)


def get_model(app, model):
    return apps.get_app_config(app).get_model(model)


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


# ################################# UTILS FUNCTIONS ##################################
def adapt_value(value):
    if type(value) is not Decimal:
        return value
    else:
        return float(value)


def rgetattr(instance=None, field=""):
    """
    Custom robust getattr because Istance can be None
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


# -------------------------- COSTRUZIONE STRUTTURA ------------------------------------


def build_nested_structure(base_model_origin, paths):
    """
    Serve per realizzare un dizionario di sintesi con tutti i path impostati nell'esportazione
    """
    OUT = {"fields": [], "children": {}}
    for path in paths:
        base_model = base_model_origin
        current_level = OUT  # carico quello iniziale e appendo tutti i percorsi
        __path = path["model"].split(".")
        for j, part in enumerate(__path):
            if part != "None":
                base_model = base_model._meta.get_field(part).related_model
            if part not in current_level["children"]:
                current_level["children"][part] = {"fields": [], "children": {}, "model": base_model}
            if len(__path) == j + 1:  # se sono in fondo al path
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
    return OUT


def build_django_paths_fields(base_model_origin, paths):
    OUT = []
    for path in paths:
        # base_model = base_model_origin
        __path = path["model"].replace("None.", "").replace("None", "").split(".")
        if __path != [""]:
            __full_path = "__".join(__path)
            if path["field"] not in [None, "", "None"]:
                __full_path = __full_path + "__" + path["field"]
            if __full_path != "" and __full_path not in OUT:
                OUT.append(__full_path)
    return OUT


def build_django_paths_models(base_model_origin, paths, show=False):
    OUT = []
    for path in paths:
        base_model = base_model_origin
        __path = path["model"].replace("None.", "").replace("None", "").split(".")
        if __path != [""]:
            __full_path = ""
            __path_internal = []
            for _path in __path:
                if show:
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


# -------------------------- ESTRAZIONE DATI TREE ------------------------------------


def _get_instances(instance, part):
    """
    Funzione di utilità per l'estrazione delle istanze del path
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
    except Exception:  # seguo FK DIRETTE
        try:
            _instances = [attr]
        except Exception:  # esempio per ONETOONE non avvalorate
            _instances = []

    return _instances


def get_fields(instance, structure):
    FIELDS = []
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
        FIELDS.append(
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
    return FIELDS


def build_nested_data(instance, structure):  # structure = {'children':DICT, 'fields': []}
    children = {}
    # m0 = show_mem()
    for key, value in structure["children"].items():
        _instances = _get_instances(instance, key)  # sono tutte le istanze data dalla singola chiave del children
        children[key] = []
        for _instance in _instances:
            children[key].append(build_nested_data(_instance, value))
        if len(children[key]) == 0:  # creo la struttura con none come valore dell'elemento
            children[key].append(build_nested_data(None, value))
    # m1 = show_mem()
    # if m1-m0:
    return {"children": children, "fields": get_fields(instance, structure)}


# -------------------------- RICSOTRUZIONE DATI FLAT ----------------------------------


def appendi_destra(fields_groups, new_fields):  # almeno [[]] , [[]]
    if len(new_fields) == 0:
        return fields_groups
    if len(fields_groups) == 0:
        return new_fields
    OUT = []
    for fields_group in fields_groups:
        for new_field in new_fields:
            OUT.append(fields_group + new_field)
    return OUT


def add_field(OUT, _field):
    key, field = [i for i in _field.items()][0]
    val = field["value"]
    if type(val) is functools.partial:
        val = val()

    if (type(field["header"]) is not type([])) and (type(val) not in [type({}), type([])]):
        OUT = appendi_destra(OUT, [[field]])

    elif type(val) is type([]):
        _OUTPUT = []

        if len(val) > 0 and type(val[0]) is not type({}):
            for j, _val in enumerate(val):
                header = capfirst(
                    field["header"] if (field["header"] not in ["", "", None]) else key.replace("_", " ").strip()
                )
                _OUTPUT.append(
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
            OUT = appendi_destra(OUT, _OUTPUT)

        if len(val) > 0 and type(val[0]) is type({}):
            for j, _val in enumerate(val):
                __OUTPUT = []
                if field["header"] is None:
                    keys = [key in val.keys()]
                else:
                    keys = field["header"]
                for key in keys:
                    __OUTPUT.append(
                        {
                            "value": _val.get(key, None),
                            "order": field["order"],
                            "header": capfirst(key.replace("_", " ").strip()),
                            "style_column_id": field["style_column_id"],
                            "style_field_id": field["style_field_id"],
                            "style_model_id": field["style_model_id"],
                        }
                    )
                _OUTPUT.append(__OUTPUT)
            OUT = appendi_destra(OUT, _OUTPUT)

    elif (type(val) is type({})) or (type(field["header"]) is type([])):  # *** prima era or
        if field["header"] in ["", None]:
            keys = list(val.keys())
        else:
            if field["header"] is not None and type(field["header"]) is type([]):
                keys = field["header"]
            else:  # se hanno messo un testo lo bypasso
                keys = list(val.keys())

        for key in keys:
            OUT = appendi_destra(
                OUT,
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

    return OUT


def get_flat_fields(
    data, OUT=None
):  # NOTA: ritorna [[A,B,C]] oppure [[A,B,C1],[A,B,C2]] nel caso in cui uno o piu campi ritona piu valori
    # NOTA: questo attraversa in modo opportuno tutta la struttura creata contente i dati... ora deve farli flat
    # NOTA : attenzione -> qui devo anche duplicare le righe e appendere dentro dati (solo su quel percorso)
    if OUT is None:
        OUT = []
    for field in data["fields"]:
        OUT = add_field(OUT, field)  # questo lavora con campi dict, list, list(dict), ecc.
    for key, child in data[
        "children"
    ].items():  # ogni children ha una chiave -> se ho [] faccio spazio, altrimenti duplico le righe se > 1
        _OUT = []
        for _c in child:
            _OUT += get_flat_fields(_c)
        OUT = appendi_destra(OUT, _OUT)
    return OUT


# ################################# MAIN FUNCTION ##################################


def extractor(export, filepath=None, qs=None, show=False):
    """
    Funzione per esportazione configurabile di attributi di istenze dei modelli
    """
    base_model = get_model(export.app_label, export.model.model)
    if not qs:
        qs = base_model.objects.all()[:300]
    if filepath is None:
        filepath = export.get_filepath()

    # #########################################################
    if filepath:  # BUG: scrive nel filesystem con lo stesso nome => problema concorrenza
        if os.path.exists(filepath):
            try:
                os.unlink(filepath)
            except Exception:
                raise Exception(_("Cannot delete old temporary file: %(filepath)s") % ({"filepath": filepath}))

    # ############################ EXCEL HEADER #############################
    if export.file_type in ["xlsx", "xls"]:
        if export.file_type == "xls":
            writer = pd.ExcelWriter(filepath, engine="xlwt")  # , options={'encoding': 'utf-8'}
        else:  # default xlsx
            writer = pd.ExcelWriter(filepath, engine="xlsxwriter")
        if show:
            print("created EXCEL", filepath)

        workbook = writer.book
        STILI = {}
        # se lo metto in cima al file da problemi perchè urls risolve prima questo url
        # a causa di action dinamiche prima dei models
        from flexport.models import StyleExport

        # AGGIUNGO STILI SCELTI
        for style in (
            StyleExport.objects.filter(
                Q(
                    id__in=[  # rgetattr(export.style_field,'id'),
                        rgetattr(export.style_model, "id"),
                        rgetattr(export.style_column, "id"),
                    ]
                )
                |
                #   Q(id__in=export.fieldexport_set.values_list('style_field__id'))|
                Q(id__in=export.fieldexport_set.values_list("style_model__id"))
                | Q(id__in=export.fieldexport_set.values_list("style_column__id"))
            )
            .distinct()
            .order_by("id")
        ):
            STILI[style.id] = workbook.add_format(style.css)
    # #########################################################
    # ELABORO OGNI SHEET
    dfs = []
    for sheet in export.sheetexport_set.all():
        # CREAZIONE STRUTTURA DICT DELLA CONFIGURAZIONE
        paths = sheet.fieldexport_set.values(
            "model", "field", "order", "field_header", "style_column_id", "style_field_id", "style_model_id"
        ).distinct()
        structure = build_nested_structure(base_model, paths)["children"]["None"]
        ROWS_OUT = []
        # ELABORO IL QUERYSET
        if len(list(qs)) > 0:
            models_paths = build_django_paths_models(base_model, paths, show)
            if show:
                print(models_paths)
            for j, instance in enumerate(qs.prefetch_related(*models_paths).only()):
                if show:
                    print(3)
                # CREAZIONE DATI
                data = build_nested_data(instance, structure)
                if show:
                    print("##1##", data)
                data_flat = get_flat_fields(data)
                if show:
                    print("##2##", data_flat)
                for a in data_flat:
                    ROWS_OUT.append([adapt_value(i["value"]) for i in a])
                # CREAZIONE HEADER
                if j == 0:
                    num_colonne = len(data_flat)
                    # num_righe = len(data_flat[0])
                    _header_columns = [i["header"] for i in data_flat[0]]
                    _header_order = [i["header"] for i in sorted(data_flat[0], key=lambda k: k["order"])]
            # CARICO I DATI NELLO SHEET
            df = pd.DataFrame(ROWS_OUT)
            df.columns = _header_columns
            # RIORDINO LE COLONNE
            df = df[_header_order]
            # ############################ EXCEL EXPORT #############################
            if export.file_type in ["xlsx", "xls"]:
                # ESPORTO I DATI
                df.to_excel(writer, sheet_name=sheet.sheet_name, index=False)
                # APPLICO GLI STILI DELLO SHEET
                worksheet = writer.sheets[sheet.sheet_name]
                for j, col in enumerate(data_flat[0]):
                    # print(j)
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
            #  else:
            if len(df.columns) != len(set(df.columns)):
                raise Exception(
                    f"ERRORE: colonne del flexport {export.pk} mal configurate,i verbose name dei campi sono duplicati"
                )
            dfs.append(df)

    if show:
        print("df", df)
    # ############################ SAVE FILE #############################
    if len(dfs) == 0:
        raise Http404

    if export.file_type in ["xlsx", "xls"]:
        if show:
            print("save EXCEL")
        if hasattr(writer, "save"):
            writer.save()
        else:
            writer.close()
        if show:
            print("saved EXCEL")
    elif export.file_type in [
        "zip",
        "kml",
        "gml",
        "gpx",
        "gpkg",
        "geojson",
    ]:  # occhio che qui ci deve essere solo uno sheet
        # IMPORT ONLY FOR THIS TYPE OF EXPORT
        from zipfile import ZIP_DEFLATED, ZipFile

        import fiona
        import geopandas as gpd
        from django.contrib.gis.db.models import GeometryField
        from shapely import wkt

        if show:
            print("save SHP")

        # find first model geomety field configured in flexport columns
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
        # only datetime are datetime64, date and time are allways object
        for dtcol in gdf.infer_objects().select_dtypes(include=["datetime64"]).columns:
            gdf[dtcol] = gdf[dtcol].dt.strftime("%Y-%m-%d %H:%M:%S")
        # so convert all other object cols (minly string, date, time or all None) to str
        objectcols = gdf.select_dtypes(include="object").columns
        gdf[objectcols] = gdf[objectcols].astype(str).replace({"None": None})  # or .fillna('').astype(str)

        # export to file or zip archive for shapefile (because are multiple files)
        if export.file_type == "zip":
            filepath_woext = os.path.splitext(filepath)[0]
            # strip extension from filepath, which must be zip because it is used for downlaoding filename
            gdf.to_file(filepath_woext + ".shp")
            zip_file = ZipFile(filepath, "w", ZIP_DEFLATED)
            for ext in ["cpg", "dbf", "prj", "shp", "shx"]:
                file = "{}.{}".format(filepath_woext, ext)
                if os.path.isfile(file):
                    zip_file.write(file, os.path.basename(file))
                    os.remove(file)
            zip_file.close()
        elif export.file_type == "kml":
            fiona.supported_drivers["KML"] = "rw"
            gdf.to_file(filepath, driver=export.get_file_type_display(), engine='fiona')
            # https://geopandas.org/en/latest/docs/user_guide/fiona_to_pyogrio.html
            # https://geopandas.org/en/stable/docs/changelog.html
            # io_engine: Starting from GeoPandas version 1.0, the global default has changed from Fiona to Pyogrio.
            # pyogrio engine mischia le colonne del dataframe con gli attirbuti nativi del KML name e description
            # fiona engine (vecchio default) sembra esportarle correttamente (vedi issue sotto con fix)
            # Field names mixed up writing via "KML" driver: https://github.com/Toblerity/Fiona/issues/916
            # Fix schema mapping if driver includes default fields: https://github.com/Toblerity/Fiona/pull/918
        else:
            gdf.to_file(filepath, driver=export.get_file_type_display())

        if show:
            print("saved SHP")
    elif export.file_type == "html":  # occhio che qui ci deve essere solo uno sheet
        f = open(filepath, "w")
        # NOTA: qui uso l'ultimo df
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,  # NOTA: lavorare sul porting dell'html
                "ROWS_RESTORED": df,
            },
        )
        f.write(html)
        f.close()
    elif export.file_type == "pdf":  # occhio che qui ci deve essere solo uno sheet
        html = render_to_string(
            os.path.basename(export.template.template.name),
            {
                "COLUMNS_HEADER": df.columns,  # NOTA: lavorare sul porting dell'html
                "ROWS_RESTORED": df,
            },
        )

        return html_to_pdf(html, filename=filepath, download=True)
    else:
        raise Exception(_("No filetype found for saving"))
