"""Minimal settings to exercise the package on its own, without a host project."""

import importlib.util

SECRET_KEY = "flexport-tests"
DEBUG = False
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en"

# Plain sqlite on purpose. The geographic exports are covered with an unmanaged
# model and unsaved instances, so no spatial backend is needed: loading both
# libspatialite and pyproj in one process gives two conflicting PROJ copies.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

try:  # the geometry field only needs GDAL and GEOS, not a spatial database
    from django.contrib.gis.db import models as _gis_models  # noqa: F401

    HAS_GIS = True
except Exception:  # pragma: no cover - depends on the system libraries
    HAS_GIS = False

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.messages",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "flexport",
    "tests.testapp",
]

# django-webix is optional: flexport runs without it, and the projects that do
# not serve the webix admin never install it. Where it is installed the webix
# screens are part of the suite, so the apps they need go in.
HAS_DJANGO_WEBIX = importlib.util.find_spec("django_webix") is not None

if HAS_DJANGO_WEBIX:
    INSTALLED_APPS += [
        "mptt",
        "sorl.thumbnail",
        "django_webix",
        "django_webix.contrib.admin",
    ]
    WEBIX_LICENSE = "PRO"
    WEBIX_VERSION = "9.4.0"
    WEBIX_CONTAINER_ID = "content_right"
    WEBIX_FONTAWESOME_CSS_URL = "fontawesome/css/all.min.css"
    WEBIX_FONTAWESOME_VERSION = "5.12.0"
    # Django dropped USE_L10N in 5.0 and django_webix/forms/forms.py still reads it.
    USE_L10N = True

# django-webix pulls django-filtersmerger in, and flexport hands the queryset to
# it whenever it can be imported. The projects that have it also configure it.
if importlib.util.find_spec("django_filtersmerger") is not None:
    FILTER_MERGER_CLASSES = []
    if HAS_DJANGO_WEBIX:
        # the webix list template loads its tag library
        INSTALLED_APPS += ["django_filtersmerger"]

# With base installed the flexport models are MpaModel, whose DAL manager checks
# the permission of cxpr.user even when ExportForm is built at import time. Every
# project that has django-dal declares its context params: without them cxpr has
# no user and the check raises AttributeError before a single test is collected.
if importlib.util.find_spec("django_dal") is not None:
    CONTEXT_PARAMS = "tests.testapp.context_params.TestContextParams"

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

if HAS_DJANGO_WEBIX:
    # the webix admin reads request.user_agent to decide the mobile layout
    MIDDLEWARE += ["django_user_agents.middleware.UserAgentMiddleware"]
    INSTALLED_APPS += ["django_user_agents"]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

ROOT_URLCONF = "tests.urls"
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# settings read by flexport itself
FLEXPORT_PDF_TEMPLATES_PATH = "templates_pdf/"
FLEXPORT_TEMP_PATH = "/tmp/"
