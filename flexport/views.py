import io
import mimetypes

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from django_filtersmerger import FilterMerger

from flexport.models import Export
from flexport.utils_configure import get_model_elements, get_related_models_recursive

# ############################ FUNCTION FOR AJAX REQUESTS #############################


@login_required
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


@login_required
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


@login_required
def js_attributes(request, id_extract, follow):
    """
    JSON export of the list of fields for the last model you want to reach
    using the recurrence and depth you set
    """
    EXPORT = get_object_or_404(Export, id=id_extract)
    MODEL = apps.get_model(EXPORT.app_label, EXPORT.model.model)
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


@login_required
def create_extraction(request, id_extract, qs=None):
    export = get_object_or_404(Export, id=id_extract)
    if not export.is_enabled(request):
        raise Http404
    filename = export.get_filename()
    if not qs:
        qs = export.model.model_class().objects.all()
    # apply filtermerger if is present for this queryset
    filter_merger = FilterMerger(request=request)
    qs = filter_merger.get_queryset(qs.model, initial_queryset=qs)

    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=qs, internal_zip_filename=filename)
    buffer.seek(0)
    buffer_bytes = buffer.getvalue()
    buffer.seek(0)

    response = HttpResponse(
        buffer, content_type=mimetypes.guess_type(export.file_type)[0] or "application/octet-stream"
    )
    response["Content-Disposition"] = "attachment; filename=%s" % filename
    response["Content-Length"] = len(buffer_bytes)
    return response
