from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("flexport.urls")),
]

# The webix admin is mounted only where django-webix is installed, the same way a
# host project mounts it. Its screens are then reachable under the dwadmin namespace.
if settings.HAS_DJANGO_WEBIX:
    from django_webix.contrib.admin import site as webix_site

    urlpatterns += [
        # the autocomplete lookup of django-webix, which the forms reverse
        path("django-webix/", include("django_webix.urls")),
        path("dwadmin/", webix_site.urls),
    ]
