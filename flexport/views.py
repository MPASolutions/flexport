import io
import json
import mimetypes
from functools import wraps

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

from flexport.models import Export
from flexport.utils import csv_settings_for, search_content_types
from flexport.utils_configure import get_model_elements, get_related_models_recursive
from flexport.utils_search import ROOT_PATH, resolve_path, search_from_path

try:  # optional: only the host projects that ship it get their list filters applied
    from django_filtersmerger import FilterMerger
except ImportError:  # pragma: no cover - depends on the host project
    FilterMerger = None


def configuration_staff_required(view):
    """
    The endpoints the configuration screens call, open to who configures exports.

    ``staff_member_required`` alone asks nothing about flexport, so any member of
    staff could list every model of the project and walk its relations: that is the
    shape of the database, handed to somebody who has no business with exports.
    The screens these endpoints serve live behind the permission to change an
    export, which is what is asked here as well.

    The Webix screens ask their own question, ``can_manage_flexport``, because they
    do not go through the Django admin at all. Each door keeps the lock of the room
    it opens.
    """

    @wraps(view)
    @staff_member_required
    def wrapped(request, *args, **kwargs):
        if not request.user.has_perm("flexport.change_export"):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


# ############################ FUNCTION FOR AJAX REQUESTS #############################


@configuration_staff_required
def js_models(request):
    MODELS = []
    if request.GET:
        app = request.GET.get("app", None)
        if app is not None:
            for model in ContentType.objects.filter(app_label=app):
                MODELS.append(({"id": model.pk, "model_name": model.name}))
        data = {"models": MODELS}
        return JsonResponse(data)
    else:
        raise Http404


@configuration_staff_required
def content_type_search(request):
    """
    Search every model of the project, by application, by table name and by the
    readable name it carries.

    The readable name lives in the code and not in the database, so the filter
    runs in python. A project has a few hundred content types at most, and one
    query over all of them costs less than the thousands of options the plain
    dropdown used to write into the page.
    """
    limit = _int_param(request, "limit", 30, 200)
    results = search_content_types(term=request.GET.get("q") or "")
    return JsonResponse({"count": len(results), "results": results[:limit]})


@configuration_staff_required
def js_related_models(request, id_extract):
    """
    JSON export to get the list of models linked to the base model
    recursively up to the set depth
    """
    EXPORT = get_object_or_404(Export, id=id_extract)
    MODEL = EXPORT.model.model_class()
    if MODEL:
        JSON_DATA = []
        for models_array in get_related_models_recursive(MODEL, EXPORT.depth, EXPORT.exclude_models.all()):
            value = ""
            text = ""
            for model, field in models_array:
                if value != "":
                    value = value + "."
                value += "%s" % field
                if text != "":
                    text = text + " -> "
                    # I show the link to which field it is associated
                try:  # for translated models
                    text += "%s (%s)" % (model._meta.verbose_name.title(), field)
                except Exception:
                    text += "%s (%s)" % (model._meta.verbose_name, field)
            if {"value": value, "text": text} not in JSON_DATA:
                JSON_DATA.append({"value": value, "text": text})
        data = {"models": JSON_DATA}
        return JsonResponse(data)
    else:
        raise Exception(_("Model not found"))


@configuration_staff_required
def js_attributes(request, id_extract, follow):
    """
    JSON export of the list of fields for the last model you want to reach
    using the recurrence and depth you set
    """
    EXPORT = get_object_or_404(Export, id=id_extract)
    MODEL = EXPORT.model.model_class()
    if MODEL:
        LAST_MODEL = MODEL
        for field in follow.split("."):
            if field != "None":  # None is used to stay on the same starting model
                try:
                    _field = LAST_MODEL._meta.get_field(field)
                except Exception:
                    raise Exception(_("Attribute not found"))
                else:
                    if hasattr(_field, "related_model"):
                        # reverse link
                        LAST_MODEL = getattr(_field, "related_model")
                    else:
                        # direct link
                        LAST_MODEL = _field.remote_field.get_related_field().model
        FIELDS = get_model_elements(LAST_MODEL)
        data = {"fields": [{"value": field, "text": field} for field in FIELDS]}
        return JsonResponse(data)
    else:
        raise Exception(_("Model not found"))


# ############################# FIELD SEARCH (AJAX) #############################


def _int_param(request, name: str, default: int, maximum: int) -> int:
    try:
        value = int(request.GET.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


def _excluded_labels(export) -> frozenset:
    return frozenset(
        "%s.%s" % (content_type.app_label, content_type.model) for content_type in export.exclude_models.all()
    )


@configuration_staff_required
def field_search(request, id_extract):
    """
    Search the fields reachable from the base model, walking the relations only
    as far as the term and the budgets allow.
    """
    export = get_object_or_404(Export, id=id_extract)
    model = export.model.model_class()
    if model is None:
        return JsonResponse({"count": 0, "results": [], "error": _("Model not found")}, status=404)

    term = request.GET.get("q", "")
    path = request.GET.get("path") or ROOT_PATH
    kind = request.GET.get("kind", "all")
    # browsing a path without a term only needs the level right below it
    default_depth = export.depth if (term or path == ROOT_PATH) else 1
    depth = _int_param(request, "depth", default_depth, export.depth)

    data = search_from_path(
        model,
        path=path,
        term=term,
        depth=depth,
        limit=_int_param(request, "limit", 50, 200),
        exclude_labels=_excluded_labels(export),
        include_relations=kind in ("all", "relations"),
        include_leaves=kind in ("all", "leaves"),
    )
    return JsonResponse(data)


@configuration_staff_required
def resolve_paths(request, id_extract):
    """
    Describe every configured pair of one page in a single call, instead of one
    request per inline row.
    """
    export = get_object_or_404(Export, id=id_extract)
    model = export.model.model_class()
    if model is None:
        return JsonResponse({"results": [], "error": _("Model not found")}, status=404)

    if request.method == "POST":
        try:
            pairs = json.loads(request.body.decode("utf-8") or "{}").get("pairs", [])
        except ValueError:
            return JsonResponse({"results": [], "error": _("Malformed request")}, status=400)
    else:
        pairs = [{"model": request.GET.get("model", ROOT_PATH), "field": request.GET.get("field", "")}]

    results = [resolve_path(model, pair.get("model") or ROOT_PATH, pair.get("field") or "") for pair in pairs[:500]]
    return JsonResponse({"results": results})


# ################################ EXTRACTION ################################


def _refuse_unless_allowed_to_read(request, export) -> None:
    """
    Refuse whoever may not read the model an export writes out.

    The same question the preview screen asks, asked where the whole file is
    produced. A project that wants a wider door opens it the way Django says, by
    granting the view permission on that model.
    """
    model = export.model.model_class()
    if model is None:
        return
    codename = "%s.view_%s" % (model._meta.app_label, model._meta.model_name)
    if not request.user.has_perm(codename):
        raise PermissionDenied


def get_base_queryset(request: HttpRequest, model: type[Model]) -> QuerySet:
    """
    The records an export reads when nobody chose them, that is from the extraction url.

    A project whose lists show each user only part of a table (a branch, a
    company, a tenant) names in FLEXPORT_BASE_QUERYSET a function
    ``(request, model) -> QuerySet`` that gives the same part: without it the url
    would write the whole table into the file. Without the setting every record
    is read, as before.
    """
    path = getattr(settings, "FLEXPORT_BASE_QUERYSET", None)
    if not path:
        return model.objects.all()
    qs = import_string(path)(request, model)
    if qs is None:
        # a hook that forgot its return for this model must close the door: the
        # extractor would otherwise read the table with no filter at all
        raise ImproperlyConfigured("FLEXPORT_BASE_QUERYSET returned None for %s" % model._meta.label)
    return qs


@login_required
def create_extraction(request, id_extract, qs=None):
    export = get_object_or_404(Export, id=id_extract)
    if not export.is_enabled(request):
        raise Http404
    filename = export.get_filename()

    # An empty selection must stay empty: `if not qs` would treat it as "no choice"
    # and hand over the whole table. Projects that relied on that can opt back in.
    if qs is None or (not qs and getattr(settings, "FLEXPORT_EMPTY_QUERYSET_EXPORTS_ALL", False)):
        # Nobody chose these records: the whole table is about to be written into a
        # file. An action arrives here with the rows the user was already looking at,
        # and the list they came from decided what they may see; a request straight
        # to the url decides nothing, so the right to read the model is asked here.
        # Without this, any account at all downloads any table this export names.
        _refuse_unless_allowed_to_read(request, export)
        qs = get_base_queryset(request, export.model.model_class())

    # apply filtermerger if is present for this queryset, a plain list has no model
    if FilterMerger is not None and hasattr(qs, "model"):
        filter_merger = FilterMerger(request=request)
        qs = filter_merger.get_queryset(qs.model, initial_queryset=qs)

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=qs, internal_zip_filename=filename, user=request.user)
    buffer.seek(0)
    buffer_bytes = buffer.getvalue()
    buffer.seek(0)

    if csv_settings_for(export.file_type):
        # text, and the encoding the extractor wrote it in
        content_type = "text/csv; charset=utf-8"
    else:
        content_type = mimetypes.guess_type(export.file_type)[0] or "application/octet-stream"
    response = HttpResponse(buffer, content_type=content_type)
    # Quoted and escaped: the name comes from the configuration and may hold a
    # space, a quote or a semicolon, any of which turn a bare header into a
    # different one. content_disposition_header also writes the utf-8 form.
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=filename)
    response["Content-Length"] = len(buffer_bytes)
    return response
