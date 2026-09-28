"""
Tests for the cell styles.

The styles never worked: the extractor handed the raw text column to
xlsxwriter, which wants a dictionary. Every shipped style is built and written
to a real workbook here, so a broken mapping fails in the suite and not in the
hands of whoever configured it.
"""

import io
import json

import pytest
import xlsxwriter
from tests.testapp.models import Appezzamento

from flexport.models import StyleExport
from flexport.styles import (
    DEFAULT_STYLES,
    XLSXWRITER_PROPERTIES,
    as_color,
    extra_properties,
    style_to_css,
    style_to_properties,
)

pytestmark = pytest.mark.django_db


def _write(properties):
    """Build a format, use it and close the workbook: closing is where it breaks."""
    buffer = io.BytesIO()
    workbook = xlsxwriter.Workbook(buffer)
    worksheet = workbook.add_worksheet("t")
    worksheet.write(0, 0, "x", workbook.add_format(properties))
    workbook.close()
    return buffer.getvalue()


# ###################################### COLOURS ######################################


@pytest.mark.parametrize("value,expected", [("FF0000", "#FF0000"), ("#ff0000", "#FF0000"), ("ffffff", "#FFFFFF")])
def test_a_hexadecimal_colour_is_kept(value, expected):
    assert as_color(value) == expected


@pytest.mark.parametrize("value", ["blue_gray", "", None, "12345", "zzzzzz", "red"])
def test_anything_that_is_not_hexadecimal_is_dropped(value):
    """xlsxwriter raises on a colour name, so it must never reach it."""
    assert as_color(value) is None


# ##################################### MAPPING #####################################


def test_a_default_style_produces_only_known_properties():
    style = StyleExport(**{key: value for key, value in DEFAULT_STYLES[0].items() if key != "code"})
    for key in style_to_properties(style):
        assert key in XLSXWRITER_PROPERTIES


@pytest.mark.parametrize("definition", DEFAULT_STYLES, ids=[item["code"] for item in DEFAULT_STYLES])
def test_every_shipped_style_survives_a_real_workbook(definition):
    style = StyleExport(**{key: value for key, value in definition.items() if key != "code"})
    content = _write(style_to_properties(style))
    assert content[:2] == b"PK"


def test_the_pattern_is_never_a_string():
    """A string pattern makes workbook.close() raise, which is how it used to break."""
    style = StyleExport(name="x", pattern="solid", back_colour="FF0000")
    assert isinstance(style_to_properties(style)["pattern"], int)


def test_the_underline_is_never_a_string():
    style = StyleExport(name="x", underline="single")
    assert style_to_properties(style)["underline"] == 1


def test_a_border_becomes_its_index():
    style = StyleExport(name="x", left="thin", left_colour="000000")
    properties = style_to_properties(style)
    assert properties["left"] == 1
    assert properties["left_color"] == "#000000"


def test_a_border_left_at_none_is_not_emitted():
    style = StyleExport(name="x")
    properties = style_to_properties(style)
    for side in ("left", "right", "top", "bottom"):
        assert side not in properties


def test_the_alignment_uses_the_xlsxwriter_vocabulary():
    style = StyleExport(name="x", horizontal="center|centre", vertical="center|centre")
    properties = style_to_properties(style)
    assert properties["align"] == "center"
    assert properties["valign"] == "vcenter"


def test_a_general_alignment_is_not_emitted():
    style = StyleExport(name="x", horizontal="general", vertical="bottom")
    properties = style_to_properties(style)
    assert "align" not in properties
    assert "valign" not in properties


def test_a_chosen_background_fills_even_without_a_pattern():
    """The pattern field is born as "none": a colour on its own used to do nothing."""
    plain = StyleExport(name="x", pattern="none", back_colour="FF0000")
    assert style_to_properties(plain)["fg_color"] == "#FF0000"
    with_pattern = StyleExport(name="x", pattern="solid", back_colour="FF0000")
    assert style_to_properties(with_pattern)["fg_color"] == "#FF0000"


def test_no_colour_means_no_fill():
    assert "fg_color" not in style_to_properties(StyleExport(name="x", pattern="none", back_colour=""))


def test_the_number_format_is_carried_over():
    style = StyleExport(name="x", num_format="#,##0.00")
    assert style_to_properties(style)["num_format"] == "#,##0.00"


def test_the_diagonal_needs_a_flag():
    style = StyleExport(name="x", need_diag_1=True, diag="thin", diag_colour="000000")
    properties = style_to_properties(style)
    assert properties["diag_type"] == 1
    assert properties["diag_border"] == 1


# ################################ EXTRA PROPERTIES ################################


def test_valid_extra_properties_are_merged():
    assert extra_properties(json.dumps({"bold": True, "font_size": 20})) == {"bold": True, "font_size": 20}


def test_an_unknown_extra_property_is_dropped():
    """Otherwise Format would raise AttributeError on set_<key>."""
    assert extra_properties(json.dumps({"pippo": 1})) == {}


@pytest.mark.parametrize("raw", ["", None, "not json", "[1, 2]", "42"])
def test_broken_extra_properties_are_ignored(raw):
    assert extra_properties(raw) == {}


def test_the_extra_properties_win_over_the_columns():
    style = StyleExport(name="x", bold=False, css=json.dumps({"bold": True}))
    assert style_to_properties(style)["bold"] is True


def test_a_legacy_text_in_the_extra_column_no_longer_breaks_the_export():
    style = StyleExport(name="x", css="qualcosa di vecchio")
    assert _write(style_to_properties(style))[:2] == b"PK"


# ####################################### PREVIEW #######################################


def test_the_preview_reflects_the_style():
    style = StyleExport(name="x", bold=True, colour="FFFFFF", back_colour="0F6D5C", pattern="solid")
    css = style_to_css(style)
    assert "color:#FFFFFF" in css
    assert "background-color:#0F6D5C" in css
    assert "font-weight:bold" in css


def test_the_preview_shows_the_background_the_file_will_have():
    style = StyleExport(name="x", back_colour="0F6D5C", pattern="none")
    assert "background-color:#0F6D5C" in style_to_css(style)
    assert "background-color" not in style_to_css(StyleExport(name="x", back_colour="", pattern="none"))


# ################################## APPLIED TO A FILE ##################################


@pytest.fixture
def style():
    return StyleExport.objects.create(
        name="Header", bold=True, colour="FFFFFF", back_colour="0F6D5C", pattern="solid", column_width=30
    )


def test_a_styled_export_is_produced(make_export, appezzamento, style):
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    export.style_model = style
    export.save()
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert buffer.getvalue()[:2] == b"PK"


def test_a_style_on_a_single_column_is_produced(make_export, appezzamento, style):
    from flexport.models import FieldExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE"), ("None", "tipo", "TIPO")])
    row = FieldExport.objects.get(export=export, field="tipo")
    row.style_column = style
    row.save()
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert buffer.getvalue()[:2] == b"PK"


def test_a_style_field_no_longer_raises(make_export, appezzamento, style):
    """It was persisted but left out of the registry, so using it gave KeyError."""
    from flexport.models import FieldExport

    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    row = FieldExport.objects.get(export=export)
    row.style_field = style
    row.save()
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert buffer.getvalue()[:2] == b"PK"


def test_a_broken_style_does_not_sink_the_export(make_export, appezzamento):
    broken = StyleExport.objects.create(name="Rotto", css=json.dumps({"font_size": "enorme"}))
    export = make_export(Appezzamento, [("None", "codice", "CODICE")])
    export.style_model = broken
    export.save()
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert buffer.getvalue()[:2] == b"PK"


def test_the_sheet_options_are_accepted(make_export, appezzamento):
    export = make_export(Appezzamento, [("None", "codice", "CODICE"), ("None", "tipo", "TIPO")])
    export.freeze_header = True
    export.autofilter = True
    export.save()
    buffer = io.BytesIO()
    export.extractor(filepath=buffer)
    assert buffer.getvalue()[:2] == b"PK"


# ##################################### THE COMMAND #####################################


def test_the_command_installs_the_shipped_styles():
    from django.core.management import call_command

    call_command("flexport_init_styles", verbosity=0)
    assert StyleExport.objects.filter(is_builtin=True).count() == len(DEFAULT_STYLES)
    assert StyleExport.objects.filter(code="header").exists()


def test_the_command_can_be_run_twice():
    from django.core.management import call_command

    call_command("flexport_init_styles", verbosity=0)
    call_command("flexport_init_styles", verbosity=0)
    assert StyleExport.objects.filter(is_builtin=True).count() == len(DEFAULT_STYLES)


def test_the_dry_run_writes_nothing():
    from django.core.management import call_command

    call_command("flexport_init_styles", "--dry-run", verbosity=0)
    assert StyleExport.objects.count() == 0


def test_the_command_leaves_a_style_of_yours_alone():
    from django.core.management import call_command

    mine = StyleExport.objects.create(name="Header", bold=False)
    call_command("flexport_init_styles", verbosity=0)
    mine.refresh_from_db()
    assert mine.bold is False
    assert mine.is_builtin is False


def test_overwrite_refreshes_the_shipped_ones():
    from django.core.management import call_command

    call_command("flexport_init_styles", verbosity=0)
    style = StyleExport.objects.get(code="header")
    style.bold = False
    style.save()
    call_command("flexport_init_styles", "--overwrite", verbosity=0)
    style.refresh_from_db()
    assert style.bold is True


def test_a_styled_column_reaches_the_date_cells_too(make_export, appezzamento):
    """
    pandas writes every date with a number format of its own, and a format on
    the cell beats the one the column carries. The date cells are written again
    so that a styled column looks the same whatever it holds.
    """
    import openpyxl

    style = StyleExport.objects.create(name="Cells", colour="FF0000", back_colour="FFFF00", num_format="")
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "codice", "field_header": "CODICE", "style_column": style},
            {"model": "None", "field": "data_impianto", "field_header": "DATA", "style_column": style},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    text_cell, date_cell = sheet["A2"], sheet["B2"]
    assert text_cell.font.color.rgb.endswith("FF0000")
    assert date_cell.font.color.rgb.endswith("FF0000")
    assert date_cell.fill.fgColor.rgb.endswith("FFFF00")
    # the date is still a date, not a serial number
    assert date_cell.number_format.lower() == "yyyy-mm-dd"
    assert date_cell.value.year == 1998


def test_a_solid_fill_carries_the_chosen_colour_and_not_the_foreground_one():
    """
    xlsxwriter swaps the two colours of a solid fill, so the foreground white
    the model carries by default used to land where the reader looks and every
    coloured cell came out white.
    """
    style = StyleExport(name="x", back_colour="FFFF00", fore_colour="FFFFFF", pattern="solid")
    properties = style_to_properties(style)
    assert properties["fg_color"] == "#FFFF00"
    assert "bg_color" not in properties


def test_each_generated_column_can_carry_its_own_style(make_export, appezzamento):
    """
    A property that expands into several columns used to hand the same style to
    all of them, whatever they held. The <name>_styles convention names one per
    key, exactly like <name>_keys names the headers.
    """
    import openpyxl

    StyleExport.objects.create(name="Date cells", colour="FF0000")
    StyleExport.objects.create(name="Text cells", colour="0000FF")
    fallback = StyleExport.objects.create(name="Fallback", colour="00FF00")
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "codice", "field_header": "CODICE", "style_column": fallback},
            {"model": "None", "field": "trattamenti", "field_header": "", "style_column": fallback},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    headers = [cell.value for cell in sheet[1]]
    assert headers == ["CODICE", "Data", "Prodotto"]
    row = {header: sheet.cell(row=2, column=position) for position, header in enumerate(headers, start=1)}
    assert row["Data"].font.color.rgb.endswith("FF0000")
    assert row["Prodotto"].font.color.rgb.endswith("0000FF")
    # the column with no name of its own keeps the style configured on the row
    assert row["CODICE"].font.color.rgb.endswith("00FF00")


def test_a_named_style_that_is_not_installed_is_skipped(make_export, appezzamento):
    """A model may name a style this project never installed: the export goes on."""
    import openpyxl

    fallback = StyleExport.objects.create(name="Fallback", colour="00FF00")
    export = make_export(
        Appezzamento,
        [{"model": "None", "field": "trattamenti", "field_header": "", "style_column": fallback}],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]
    assert [cell.value for cell in sheet[1]] == ["Data", "Prodotto"]


# ################################ DEFAULT PER KIND ################################


def test_only_one_style_stands_for_each_kind():
    first = StyleExport.objects.create(name="First date", default_for="date")
    second = StyleExport.objects.create(name="Second date", default_for="date")
    first.refresh_from_db()
    assert first.default_for == ""
    assert second.default_for == "date"


def test_a_style_standing_for_nothing_leaves_the_others_alone():
    dates = StyleExport.objects.create(name="Dates", default_for="date")
    StyleExport.objects.create(name="Plain", default_for="")
    dates.refresh_from_db()
    assert dates.default_for == "date"


def test_the_defaults_are_read_in_one_map():
    dates = StyleExport.objects.create(name="Dates", default_for="date")
    header = StyleExport.objects.create(name="Heads", default_for="header")
    StyleExport.objects.create(name="Plain")
    assert StyleExport.defaults_by_kind() == {"date": dates.id, "header": header.id}


def test_a_default_style_fills_the_columns_nobody_configured(make_export, appezzamento):
    """A brand new export has no style at all, and used to come out raw."""
    import openpyxl

    StyleExport.objects.create(name="Dates", colour="FF0000", default_for="date")
    StyleExport.objects.create(name="Heads", back_colour="FFFF00", pattern="solid", default_for="header")
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "codice", "field_header": "CODICE"},
            {"model": "None", "field": "data_impianto", "field_header": "DATA"},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    assert sheet["A1"].fill.fgColor.rgb.endswith("FFFF00")
    assert sheet["B2"].font.color.rgb.endswith("FF0000")
    # a text column has no style standing for it and stays untouched
    text_colour = sheet["A2"].font.color
    assert text_colour is None or not str(text_colour.rgb).endswith("FF0000")


def test_the_style_of_the_export_wins_over_the_default_of_the_kind(make_export, appezzamento):
    import openpyxl

    StyleExport.objects.create(name="Dates", colour="FF0000", default_for="date")
    chosen = StyleExport.objects.create(name="Chosen", colour="0000FF")
    export = make_export(
        Appezzamento,
        [{"model": "None", "field": "data_impianto", "field_header": "DATA"}],
        style_column=chosen,
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]
    assert sheet["A2"].font.color.rgb.endswith("0000FF")


def test_the_style_of_the_row_wins_over_every_default(make_export, appezzamento):
    import openpyxl

    StyleExport.objects.create(name="Dates", colour="FF0000", default_for="date")
    export_style = StyleExport.objects.create(name="Export", colour="00FF00")
    row_style = StyleExport.objects.create(name="Row", colour="0000FF")
    export = make_export(
        Appezzamento,
        [{"model": "None", "field": "data_impianto", "field_header": "DATA", "style_column": row_style}],
        style_column=export_style,
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]
    assert sheet["A2"].font.color.rgb.endswith("0000FF")


def test_the_command_can_let_the_shipped_styles_stand_for_a_kind():
    from django.core.management import call_command

    call_command("flexport_init_styles")
    call_command("flexport_init_styles", "--set-defaults")
    marked = dict(StyleExport.objects.exclude(default_for="").values_list("code", "default_for"))
    assert marked["date"] == "date"
    assert marked["decimal2"] == "decimal"
    assert marked["header"] == "header"
    # money says what a number means, so it stands for nothing
    assert "currency_eur" not in marked


def test_the_command_leaves_a_kind_somebody_already_chose(make_export):
    from django.core.management import call_command

    mine = StyleExport.objects.create(name="My dates", default_for="date")
    call_command("flexport_init_styles", "--set-defaults")
    mine.refresh_from_db()
    assert mine.default_for == "date"
    assert StyleExport.objects.filter(code="date", default_for="date").exists() is False


def test_a_style_that_cannot_be_built_leaves_the_export_standing(make_export, appezzamento):
    """
    A style whose properties xlsxwriter refuses must not sink the file: the
    column comes out unstyled and everything else is written as configured.
    """
    import openpyxl

    broken = StyleExport.objects.create(name="Rotto", css='{"font_size": "not a number"}', default_for="text")
    good = StyleExport.objects.create(name="Buono", colour="FF0000")
    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "codice", "field_header": "CODICE"},
            {"model": "None", "field": "tipo", "field_header": "TIPO", "style_column": good},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    assert sheet["A2"].value == "AP-2025"
    assert str(sheet["B2"].font.color.rgb).endswith("FF0000")
    assert broken.pk and good.pk


def test_the_kind_of_a_column_is_read_off_its_data(make_export, appezzamento):
    """
    bool is a subclass of int and datetime one of date: the order of the checks
    decides which default style a column takes. Proved end to end, in the file.
    """
    import openpyxl

    StyleExport.objects.create(name="Booleani", colour="00FF00", default_for="boolean")
    StyleExport.objects.create(name="Interi", colour="0000FF", default_for="integer")
    StyleExport.objects.create(name="Date", colour="FF00FF", default_for="date")
    StyleExport.objects.create(name="Momenti", colour="00FFFF", default_for="datetime")

    export = make_export(
        Appezzamento,
        [
            {"model": "None", "field": "attivo", "field_header": "ATTIVO"},
            {"model": "None", "field": "id", "field_header": "ID"},
            {"model": "None", "field": "data_impianto", "field_header": "DATA"},
        ],
    )
    buffer = io.BytesIO()
    export.extractor(filepath=buffer, qs=Appezzamento.objects.filter(pk=appezzamento.pk))
    buffer.seek(0)
    sheet = openpyxl.load_workbook(buffer)["Dati"]

    assert str(sheet["A2"].font.color.rgb).endswith("00FF00"), "il booleano ha preso lo stile degli interi"
    assert str(sheet["B2"].font.color.rgb).endswith("0000FF")
    assert str(sheet["C2"].font.color.rgb).endswith("FF00FF"), "la data ha preso lo stile dei momenti"
