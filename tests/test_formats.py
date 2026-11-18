"""
Tests for ``flexport.formats``: what this installation can actually write.

The point of the module is to keep a format out of the form when its library is
missing, and to keep a saved value on the list even then, so that opening the
page of a broken export does not clear its configuration.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from flexport import formats

# ###################################### MODULES ######################################


def test_is_installed_finds_a_module_of_the_standard_library():
    assert formats.is_installed("json") is True


def test_is_installed_says_no_for_a_name_that_does_not_exist():
    assert formats.is_installed("flexport_no_such_module") is False


def test_is_installed_says_no_when_the_parent_package_is_missing():
    assert formats.is_installed("flexport_no_such_module.child") is False


# ###################################### FORMATS ######################################


def test_html_needs_nothing_beyond_django():
    assert formats.is_available("html") is True


def test_an_unknown_format_needs_nothing_and_is_offered():
    assert formats.is_available("made-up") is True


def test_a_geographic_format_follows_its_libraries(monkeypatch):
    monkeypatch.setattr(formats, "is_installed", lambda module: module != "fiona")
    assert formats.is_available("gpkg") is False
    assert formats.is_available("xlsx") is True


def test_legacy_excel_needs_the_engine_and_a_pandas_that_still_has_it(monkeypatch):
    monkeypatch.setattr(formats, "is_installed", lambda module: True)
    monkeypatch.setattr(formats, "has_legacy_excel_engine", lambda: False)
    assert formats.is_available("xls") is False
    monkeypatch.setattr(formats, "has_legacy_excel_engine", lambda: True)
    assert formats.is_available("xls") is True


def test_the_installed_pandas_no_longer_has_legacy_excel_engine():
    """pandas dropped the xlwt engine in 2.0, and the package runs on 2.x."""
    import pandas

    assert formats.has_legacy_excel_engine() is (int(pandas.__version__.split(".")[0]) < 2)


# ###################################### CHOICES ######################################

CHOICES = [("", "---------"), ("xlsx", "Excel XLSX"), ("xls", "Excel XLS"), ("gpkg", "GPKG")]


def test_available_choices_drops_what_cannot_be_written(monkeypatch):
    monkeypatch.setattr(formats, "is_available", lambda value: value == "xlsx")
    assert formats.available_choices(CHOICES) == [("", "---------"), ("xlsx", "Excel XLSX")]


def test_available_choices_keeps_the_value_already_saved(monkeypatch):
    monkeypatch.setattr(formats, "is_available", lambda value: value == "xlsx")
    kept = formats.available_choices(CHOICES, keep="xls")
    assert ("xls", "Excel XLS") in kept
    assert ("gpkg", "GPKG") not in kept


def test_available_choices_keeps_the_empty_choice(monkeypatch):
    monkeypatch.setattr(formats, "is_available", lambda value: False)
    assert formats.available_choices(CHOICES) == [("", "---------")]


def test_available_choices_keeps_the_order_of_the_model(monkeypatch):
    monkeypatch.setattr(formats, "is_available", lambda value: True)
    assert formats.available_choices(CHOICES) == CHOICES


# ###################################### FORM ######################################


@pytest.mark.django_db
def test_the_form_offers_only_what_can_be_written(monkeypatch):
    from flexport import forms as flexport_forms
    from flexport.forms import ExportForm

    monkeypatch.setattr(flexport_forms, "is_available", lambda value: value == "xlsx")
    monkeypatch.setattr(formats, "is_available", lambda value: value == "xlsx")

    offered = [value for value, label in ExportForm().fields["file_type"].choices]
    assert "xlsx" in offered
    assert "gpkg" not in offered


@pytest.mark.django_db
def test_the_form_keeps_the_saved_format_and_says_it_cannot_be_produced(monkeypatch, make_export):
    from tests.testapp.models import Appezzamento

    from flexport import forms as flexport_forms
    from flexport.forms import ExportForm

    export = make_export(Appezzamento, [("None", "codice", "Codice")], file_type="xls")
    monkeypatch.setattr(flexport_forms, "is_available", lambda value: value == "xlsx")
    monkeypatch.setattr(formats, "is_available", lambda value: value == "xlsx")

    form = ExportForm(instance=export)
    offered = [value for value, label in form.fields["file_type"].choices]
    assert "xls" in offered
    assert form.fields["file_type"].help_text


# ###################################### LAZY IMPORTS ######################################


def test_importing_the_extractor_does_not_load_weasyprint():
    """
    Every process imports the extractor at boot, while only the pdf needs weasyprint.

    A fresh interpreter, because the rest of the suite has already loaded weasyprint.
    """
    code = "import sys, django; django.setup(); import flexport.utils_extractor; print('weasyprint' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "tests.settings"},
    )
    assert result.stdout.strip().splitlines()[-1] == "False"
