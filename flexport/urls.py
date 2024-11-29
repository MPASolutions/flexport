from django.urls import path

from flexport.add_export_actions import patch_admin_site_actions
from flexport.views import create_extraction, js_attributes, js_models, js_related_models

patch_admin_site_actions()

urlpatterns = [
    path("js/models/", js_models, name="flexport_js_models"),
    path("js/attributes/<int:id_extract>/<str:follow>/", js_attributes, name="flexport_js_attributes"),
    path("js/related_models/<int:id_extract>/", js_related_models, name="flexport_js_related_models"),
    path("extract/<int:id_extract>/", create_extraction, name="flexport_create_extraction"),
]
