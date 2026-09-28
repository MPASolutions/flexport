from django.urls import path

from flexport.add_export_actions import patch_admin_site_actions
from flexport.views import (
    content_type_search,
    create_extraction,
    field_search,
    js_attributes,
    js_models,
    js_related_models,
    resolve_paths,
)
from flexport.views_webix import webix_field_search

patch_admin_site_actions()

urlpatterns = [
    # current configuration screens
    path("js/field-search/<int:id_extract>/", field_search, name="flexport_js_field_search"),
    path("js/resolve/<int:id_extract>/", resolve_paths, name="flexport_js_resolve_paths"),
    path("js/model-search/", content_type_search, name="flexport_js_model_search"),
    # the same service, in the shape a Webix suggest reads
    path("webix/field-search/<int:id_extract>/", webix_field_search, name="flexport_webix_field_search"),
    # kept for compatibility with the previous screens
    path("js/models/", js_models, name="flexport_js_models"),
    path("js/attributes/<int:id_extract>/<str:follow>/", js_attributes, name="flexport_js_attributes"),
    path("js/related_models/<int:id_extract>/", js_related_models, name="flexport_js_related_models"),
    path("extract/<int:id_extract>/", create_extraction, name="flexport_create_extraction"),
]
