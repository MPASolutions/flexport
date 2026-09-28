"""
Translation of the stored style into properties xlsxwriter actually accepts,
plus the set of styles the package ships with.

The stored columns come from xlwt, whose vocabulary xlsxwriter does not share.
Some of the differences are silent (``align="center|centre"`` is accepted and
ignored), others are fatal (a string ``pattern`` makes ``workbook.close()``
raise). Everything here is a pure mapping: no Django, no database.
"""

from django.utils.translation import gettext_lazy as _

# Only these keys are allowed through, so a stray one cannot reach
# ``Format.set_<key>`` and raise AttributeError at extraction time.
XLSXWRITER_PROPERTIES = frozenset(
    {
        "align",
        "bg_color",
        "bold",
        "border",
        "border_color",
        "bottom",
        "bottom_color",
        "diag_border",
        "diag_color",
        "diag_type",
        "fg_color",
        "font_color",
        "font_name",
        "font_outline",
        "font_script",
        "font_shadow",
        "font_size",
        "font_strikeout",
        "hidden",
        "indent",
        "italic",
        "left",
        "left_color",
        "locked",
        "num_format",
        "pattern",
        "reading_order",
        "right",
        "right_color",
        "rotation",
        "shrink",
        "text_justlast",
        "text_wrap",
        "top",
        "top_color",
        "underline",
        "valign",
    }
)

# stored name -> xlsxwriter border index
BORDER_STYLES = {
    "none": 0,
    "no_line": 0,
    "thin": 1,
    "medium": 2,
    "dashed": 3,
    "dotted": 4,
    "thick": 5,
    "double": 6,
    "hair": 7,
    "mediumDashed": 8,
    "dashDot": 9,
    "mediumDashDot": 10,
    "dashDotDot": 11,
    "mediumDashDotDot": 12,
    "slantDashDot": 13,
}

# The stored vocabulary is xlwt's and does not line up with the eighteen
# xlsxwriter fills. Only the distinction that matters is kept: no fill or a
# solid one. A string here would make workbook.close() raise.
PATTERN_STYLES = {
    "no_fill": 0,
    "none": 0,
}

UNDERLINE_STYLES = {
    "none": 0,
    "single": 1,
    "double": 2,
    "single_acc": 33,
    "double_acc": 34,
}

HORIZONTAL_ALIGN = {
    "general": None,
    "left": "left",
    "center|centre": "center",
    "right": "right",
    "filled": "fill",
    "justified": "justify",
    "center|centre_across_selection": "center_across",
    "distributed": "distributed",
}

VERTICAL_ALIGN = {
    "top": "top",
    "center|centre": "vcenter",
    "bottom": None,
    "justified": "vjustify",
    "distributed": "vdistributed",
}

READING_ORDER = {
    "general": None,
    "lr": 1,
    "rl": 2,
}

# common Excel number formats, offered as a plain choice instead of a format code
NUM_FORMATS = (
    ("", _("None")),
    ("0", _("Integer")),
    ("#,##0", _("Integer with thousands separator")),
    ("#,##0.00", _("Two decimals")),
    ("#,##0.0000", _("Four decimals")),
    ("0.00%", _("Percentage")),
    ('#,##0.00 "EUR"', _("Euro")),
    ("dd/mm/yyyy", _("Date")),
    ("dd/mm/yyyy hh:mm", _("Date and time")),
    ("hh:mm", _("Time")),
    ("@", _("Text")),
)


def as_color(value: str) -> str | None:
    """
    Excel colours are hexadecimal. A name such as blue_gray raises in xlsxwriter,
    so anything that is not six hexadecimal digits is dropped.
    """
    if not value:
        return None
    cleaned = str(value).strip().lstrip("#")
    if len(cleaned) != 6:
        return None
    try:
        int(cleaned, 16)
    except ValueError:
        return None
    return "#" + cleaned.upper()


def fill_pattern(style) -> int:
    """
    The fill pattern of a style, solid when a colour was chosen without one.

    The pattern field is born as "none", so a colour picked on its own used to
    do nothing at all: no fill in the file and none in the preview either. A
    chosen colour is taken as the wish to see it.
    """
    pattern = PATTERN_STYLES.get(style.pattern, 1)
    if pattern:
        return pattern
    return 1 if as_color(style.back_colour) else 0


def style_to_properties(style, debug: bool = False) -> dict:
    """Build the xlsxwriter properties of one StyleExport row."""
    properties = {}

    def put(key, value):
        if value is not None and value is not False:
            properties[key] = value

    # font
    put("bold", bool(style.bold))
    put("italic", bool(style.italic))
    put("font_outline", bool(style.outline))
    put("font_shadow", bool(style.shadow))
    put("font_name", style.font_family or None)
    put("font_color", as_color(style.colour))
    put("font_size", getattr(style, "font_size", None) or None)
    put("underline", UNDERLINE_STYLES.get(style.underline, 0) or None)

    # alignment
    put("align", HORIZONTAL_ALIGN.get(style.horizontal))
    put("valign", VERTICAL_ALIGN.get(style.vertical))
    put("indent", style.indent or None)
    put("rotation", style.rotation or None)
    put("shrink", bool(style.shrink_to_fit))
    put("text_wrap", bool(style.wrap))
    put("reading_order", READING_ORDER.get(style.direction))

    # borders
    for side in ("left", "right", "top", "bottom"):
        border = BORDER_STYLES.get(getattr(style, side), 0)
        if border:
            properties[side] = border
            put("%s_color" % side, as_color(getattr(style, "%s_colour" % side)))

    diagonal = (1 if style.need_diag_1 else 0) + (2 if style.need_diag_2 else 0)
    if diagonal:
        properties["diag_type"] = diagonal
        put("diag_border", BORDER_STYLES.get(style.diag, 0) or None)
        put("diag_color", as_color(style.diag_colour))

    # fill: a chosen background means a solid fill, whatever the pattern says
    background = as_color(style.back_colour)
    pattern = fill_pattern(style)
    if pattern and background:
        properties["pattern"] = pattern
        properties["fg_color"] = background
        # A solid fill has one colour, and xlsxwriter swaps the two when both
        # are given: the foreground white that the model carries by default used
        # to land where the reader looks, turning every coloured cell white. The
        # second colour belongs to the striped and dotted patterns only.
        if pattern > 1:
            put("bg_color", as_color(style.fore_colour))

    # number format
    put("num_format", getattr(style, "num_format", "") or None)

    # free properties, merged last so they can override anything above
    extra = extra_properties(getattr(style, "css", ""), debug=debug)
    properties.update(extra)
    return properties


# what xlsxwriter expects of the properties that are not text: bool is a
# subclass of int, so a boolean passes where a number is wanted and no harm
# comes of it
PROPERTY_TYPES = {
    "font_size": (int, float),
    "bold": (bool, int),
    "italic": (bool, int),
    "underline": (bool, int),
    "font_outline": (bool, int),
    "font_shadow": (bool, int),
    "font_strikeout": (bool, int),
    "font_script": (int,),
    "shrink": (bool, int),
    "text_wrap": (bool, int),
    "text_justlast": (bool, int),
    "indent": (int,),
    "rotation": (int,),
    "border": (int,),
    "bottom": (int,),
    "top": (int,),
    "left": (int,),
    "right": (int,),
    "diag_type": (int,),
    "diag_border": (int,),
    "pattern": (int,),
    "locked": (bool, int),
    "hidden": (bool, int),
    "reading_order": (int,),
}


def extra_properties(raw, debug: bool = False) -> dict:
    """
    Read the free properties stored as JSON, keeping only the known keys.

    Historical rows hold anything at all in this column, and it used to be handed
    straight to ``add_format``, which is why a configured style broke the export.
    """
    import json

    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        if debug:
            print("flexport: the extra style properties are not valid JSON, ignored")
        return {}
    if not isinstance(parsed, dict):
        return {}
    kept = {}
    for key, value in parsed.items():
        if key not in XLSXWRITER_PROPERTIES:
            continue
        wanted = PROPERTY_TYPES.get(key)
        if wanted is not None and not isinstance(value, wanted):
            # xlsxwriter takes the value as it is and writes it: a size that is
            # not a number produces a file no reader can open again
            if debug:
                print("flexport: extra property %s ignored, %r is not a %s" % (key, value, wanted))
            continue
        kept[key] = value
    return kept


def style_to_css(style) -> str:
    """An inline CSS declaration that mirrors the style, for the admin preview."""
    rules = []
    colour = as_color(style.colour)
    if colour:
        rules.append("color:%s" % colour)
    background = as_color(style.back_colour)
    if fill_pattern(style) and background:
        rules.append("background-color:%s" % background)
    if style.bold:
        rules.append("font-weight:bold")
    if style.italic:
        rules.append("font-style:italic")
    if UNDERLINE_STYLES.get(style.underline, 0):
        rules.append("text-decoration:underline")
    if style.font_family:
        rules.append("font-family:%s" % style.font_family)
    size = getattr(style, "font_size", None)
    if size:
        rules.append("font-size:%spx" % size)
    align = HORIZONTAL_ALIGN.get(style.horizontal)
    if align in ("left", "center", "right"):
        rules.append("text-align:%s" % align)
    return ";".join(rules)


# ################################## DEFAULT STYLES ##################################

# Shipped with the package and installed by the flexport_init_styles command.
# Colours are stored the way the column expects them: six hexadecimal digits.
DEFAULT_STYLES = (
    {
        "code": "header",
        "name": "Header",
        "bold": True,
        "colour": "FFFFFF",
        "back_colour": "0F6D5C",
        "pattern": "solid",
        "horizontal": "center|centre",
        "vertical": "center|centre",
        "wrap": True,
        "font_size": 11,
    },
    {
        "code": "header_light",
        "name": "Header light",
        "bold": True,
        "colour": "000000",
        "back_colour": "D9E7E3",
        "pattern": "solid",
        "horizontal": "center|centre",
        "wrap": True,
    },
    {"code": "text", "name": "Text", "horizontal": "left"},
    {"code": "text_wrapped", "name": "Wrapped text", "horizontal": "left", "wrap": True, "column_width": 40},
    {"code": "integer", "name": "Integer", "horizontal": "right", "num_format": "#,##0"},
    {"code": "decimal2", "name": "Two decimals", "horizontal": "right", "num_format": "#,##0.00"},
    {"code": "percentage", "name": "Percentage", "horizontal": "right", "num_format": "0.00%"},
    {"code": "currency_eur", "name": "Euro", "horizontal": "right", "num_format": '#,##0.00 "EUR"'},
    {"code": "date", "name": "Date", "horizontal": "center|centre", "num_format": "dd/mm/yyyy"},
    {"code": "datetime", "name": "Date and time", "horizontal": "center|centre", "num_format": "dd/mm/yyyy hh:mm"},
    {
        "code": "highlight",
        "name": "Highlight",
        "bold": True,
        "back_colour": "FFF3C4",
        "pattern": "solid",
    },
    {
        "code": "total",
        "name": "Total",
        "bold": True,
        "horizontal": "right",
        "num_format": "#,##0.00",
        "top": "thin",
        "back_colour": "F0F0F0",
        "pattern": "solid",
    },
)
