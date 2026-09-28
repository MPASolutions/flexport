"""
Endpoints the Webix configuration screens read.

The screens of the Django admin already have their endpoints, and those answer in
the shape their picker wants: a wrapper, a count, and a row per result carrying a
path and a label apart. A Webix suggest reads something else entirely, a bare list
of id and value, so this translates rather than duplicates. The search itself
stays where it was.

Only what a screen actually calls lives here. A url nobody reverses is a page open
to anybody logged in, and code no test ever runs: the field search is reversed by
the form of a column, and that is the whole list.

Nothing here imports django_webix: a project can serve these without ever having
installed it, and one that never opens the Webix screens simply never calls them.
"""

import json
from typing import Any

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404

from flexport.models import Export
from flexport.utils import as_webix_options, can_manage_flexport
from flexport.utils_search import ROOT_PATH, search_from_path
from flexport.views import _excluded_labels, _int_param

# What a Webix suggest asks for. It never reaches the query string of these views
# by any other name, so reading anything else would silently search for nothing.
TERM_PARAM = "filter[value]"


def _term(request: HttpRequest) -> str:
    """The text typed into the suggest, whichever way it was sent."""
    return request.GET.get(TERM_PARAM) or request.GET.get("q") or ""


def _refuse_unless_manager(request: HttpRequest) -> None:
    """
    Configuring an export means reading any model of the project, so these views
    are as restricted as the screens that call them.

    A view added to a ModelWebixAdmin never passes through the site wrapper that
    checks permissions, so the check has to happen here and not be assumed.
    """
    if not can_manage_flexport(getattr(request, "user", None)):
        raise PermissionDenied


def _webix_json(payload: list[dict[str, Any]]) -> HttpResponse:
    """
    A bare list, served the way the autocomplete of django-webix serves its own.

    The content type matters twice over: Webix reads it, and the response passes
    through the javascript minifier of the host framework on its way out. JSON
    survives that untouched, having neither comments nor template literals.
    """
    return HttpResponse(json.dumps(payload), content_type="application/javascript")


@login_required
def webix_field_search(request: HttpRequest, id_extract: int) -> HttpResponse:
    """The fields reachable from the model of an export, as suggest options."""
    _refuse_unless_manager(request)
    export = get_object_or_404(Export, id=id_extract)
    model = export.model.model_class()
    if model is None:
        return _webix_json([])

    term = _term(request)
    path = request.GET.get("path") or ROOT_PATH
    # Browsing without a term only needs the level right below the current path:
    # walking the whole tree to show what is one step away costs for nothing.
    default_depth = export.depth if (term or path == ROOT_PATH) else 1

    data = search_from_path(
        model,
        path=path,
        term=term,
        depth=_int_param(request, "depth", default_depth, export.depth),
        limit=_int_param(request, "limit", 50, 200),
        exclude_labels=_excluded_labels(export),
    )
    return _webix_json(as_webix_options(data.get("results", [])))
