import io
import posixpath
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType
from django.core.validators import RegexValidator
from django.db import transaction
from django.template import Context, Template
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from flexport.fields import ColorLiteField
from flexport.styles import NUM_FORMATS, style_to_css, style_to_properties
from flexport.utils_extractor import extractor

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser, AnonymousUser
    from django.db.models import QuerySet
    from django.http import HttpResponse

try:
    from mpadjango.db.models import MpaModel as Model
except ImportError:
    from django.db.models import Model
try:
    from django.contrib.gis.db import models
except ImportError:
    from django.db import models


def autocomplete_search_fields():
    return (
        "app_label__icontains",
        "model__icontains",
    )


ContentType.autocomplete_search_fields = staticmethod(autocomplete_search_fields)

# A permission is read by has_perm, which only knows the app_label.codename form: a
# bare codename or a stray space would quietly refuse everybody but a superuser.
PERMISSION_VALIDATOR = RegexValidator(r"^\w+\.\w+\Z", _("Write the permission as app_label.codename."))


# ###################################### EXPORT #######################################
def template_upload_to(instance: "ExportTemplate", filename: str) -> str:
    """
    Folder of the PDF templates, read from FLEXPORT_PDF_TEMPLATES_PATH at upload time:
    as a plain string it ended up in the migrations, which then changed with each project setting.
    """
    return posixpath.join(settings.FLEXPORT_PDF_TEMPLATES_PATH, filename)


class ExportTemplate(Model):
    """
    Model for manage PDF templates
    """

    template = models.FileField(_("Template file"), upload_to=template_upload_to)
    name = models.CharField(_("Name"), max_length=50)

    class Meta:
        db_table = "flexport_templates"
        verbose_name = _("Export template")
        verbose_name_plural = _("Export templates")

    def __str__(self):
        return self.name


def get_apps_labels():
    return [(i, i) for i in ContentType.objects.values_list("app_label", flat=True).distinct()]


class Export(Model):
    """
    Main model for export data
    """

    EXPORT_TYPES = (
        ("xlsx", "Excel XLSX"),
        ("xls", "Excel XLS"),
        ("pdf", "PDF"),
        ("html", "HTML"),
        ("csv", "CSV"),
        ("zip", "Shapefile"),  # shapefile should be saved in zip file because are multiple files
        # for the following geographic format display name should be the fiona driver name (case sensitive)
        ("kml", "KML"),
        ("gml", "GML"),
        ("gpx", "GPX"),
        ("gpkg", "GPKG"),
        ("geojson", "GeoJSON"),
    )
    CSV_DELIMITERS = (
        (",", _("Comma")),
        (";", _("Semicolon")),
        ("\t", _("Tab")),
        ("|", _("Vertical bar")),
    )
    CSV_DECIMAL_SEPARATORS = (
        (".", _("Point")),
        (",", _("Comma")),
    )
    # fields
    description = models.TextField(_("Export description"), blank=True, null=True)
    action_name = models.CharField(_("Action name"), max_length=50)
    file_name = models.CharField(
        _("File name"),
        max_length=50,
        help_text=format_lazy(
            "{} {}", _("Model information can be used here. Example:"), '"{{ NOME }}_{% now "Y-m-d_H-i" %}"'
        ),
    )
    file_type = models.CharField(_("File type"), max_length=10, choices=EXPORT_TYPES, default="xlsx")
    template = models.ForeignKey(
        "ExportTemplate",
        verbose_name=_("Template"),
        blank=True,
        null=True,
        help_text=_("To set only if you want to export in PDF or HTML"),
        on_delete=models.CASCADE,
    )
    app_label = models.CharField(_("Reference application"), max_length=100)
    model = models.ForeignKey(
        ContentType,
        verbose_name=_("Reference model"),
        help_text=_("Main model for data export"),
        on_delete=models.CASCADE,
    )
    depth = models.IntegerField(
        _("Search depth across related models"), choices=[(i, i) for i in range(1, 11)], default=3
    )
    active = models.BooleanField(_("Active"), default=True, blank=True)
    freeze_header = models.BooleanField(_("Freeze the header row"), default=False, help_text=_("Excel only."))
    autofilter = models.BooleanField(_("Add the automatic filter"), default=False, help_text=_("Excel only."))
    # blank is allowed so that a form written before these fields still validates:
    # an empty value is written as the default
    csv_delimiter = models.CharField(
        _("CSV separator"), max_length=1, choices=CSV_DELIMITERS, default=",", blank=True, help_text=_("CSV only.")
    )
    csv_decimal_separator = models.CharField(
        _("CSV decimal separator"),
        max_length=1,
        choices=CSV_DECIMAL_SEPARATORS,
        default=".",
        blank=True,
        help_text=_("CSV only."),
    )
    csv_bom = models.BooleanField(
        _("Write the CSV with the UTF-8 BOM"),
        default=False,
        help_text=_("CSV only. Excel needs it to read accented letters correctly."),
    )
    csv_date_format = models.CharField(
        _("CSV date format"),
        max_length=50,
        blank=True,
        default="",
        help_text=format_lazy("{} {}", _("CSV only. Empty means year-month-day. Example:"), "%d/%m/%Y"),
    )
    csv_datetime_format = models.CharField(
        _("CSV date and time format"),
        max_length=50,
        blank=True,
        default="",
        help_text=format_lazy(
            "{} {}", _("CSV only. Empty means year-month-day hours:minutes:seconds. Example:"), "%d/%m/%Y %H:%M"
        ),
    )
    groups = models.ManyToManyField(Group, verbose_name=_("Enabled groups for this export"), blank=True)
    permission = models.CharField(
        _("Permission"),
        max_length=255,
        blank=True,
        default="",
        help_text=format_lazy(
            "{} {}",
            _("Only who holds this permission sees and runs the export, on top of the groups. Example:"),
            "app_label.view_model",
        ),
        validators=[PERMISSION_VALIDATOR],
    )
    exclude_models = models.ManyToManyField(
        ContentType, verbose_name=_("Exclude models"), blank=True, related_name="exclude_models"
    )

    # Deprecated: it always wrote the header, exactly like style_field, and the
    # data migration moved its value there. Kept so the column survives a
    # rollback, never shown and never read.
    style_model = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Model header style (no longer used)"),
        blank=True,
        null=True,
        related_name="style_model_main",
        editable=False,
        on_delete=models.CASCADE,
    )
    style_field = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Header style"),
        blank=True,
        null=True,
        related_name="style_field_main",
        help_text=_("Style of the header row. Each column can override it."),
        on_delete=models.CASCADE,
    )
    style_column = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Cell style"),
        blank=True,
        null=True,
        related_name="style_column_main",
        help_text=_("Style of the data cells, and their width. Each column can override it."),
        on_delete=models.CASCADE,
    )

    class Meta:
        db_table = "flexport_exports"
        verbose_name = _("Export model")
        verbose_name_plural = _("Export models")

    def __str__(self):
        return self.action_name

    def extractor(
        self,
        filepath: str | io.BytesIO | None = None,
        qs: "QuerySet | list | None" = None,
        internal_zip_filename: str | None = None,
        debug: bool = False,
        user: "AbstractBaseUser | AnonymousUser | None" = None,
    ) -> "io.BytesIO | HttpResponse | None":
        """Write the file of this export: the columns with a permission only for a ``user`` holding it."""
        return extractor(
            self, filepath=filepath, qs=qs, internal_zip_filename=internal_zip_filename, debug=debug, user=user
        )

    # what the short way of reading the change form leaves out
    ADVANCED_FIELDS = (
        "file_type",
        "description",
        "depth",
        "active",
        "permission",
        "csv_delimiter",
        "csv_decimal_separator",
        "csv_bom",
        "csv_date_format",
        "csv_datetime_format",
    )

    @property
    def has_advanced_settings(self) -> bool:
        """
        True when something the short way hides is not at its default.

        The page opens on the long way in that case: hiding a chosen format or a
        list of groups behind a switch would make the export look like something
        it is not.
        """
        if self.pk is None:
            return False
        for name in self.ADVANCED_FIELDS:
            default = self._meta.get_field(name).get_default()
            value = getattr(self, name)
            if (value or "") != (default or ""):
                return True
        if self.style_field_id or self.style_column_id or self.template_id:
            return True
        return self.exclude_models.exists() or self.groups.exists()

    def filename_context(self) -> dict:
        """
        What the file name is allowed to read: the fields of this export, and only
        those.

        The name is a template, so whatever the context holds can be walked. Handing
        over the instance handed over everything reachable from it, and the template
        language calls what it finds: a name such as
        ``{{ self.model.model_class.objects.first }}`` used to write a record of the
        database into the name of a downloaded file. The fields are enough for every
        name a project actually writes, and a relation is flattened to its text so
        the walk stops there.
        """
        values = {}
        for field in self._meta.fields:
            value = getattr(self, field.name, None)
            values[field.name] = "%s" % value if field.is_relation and value is not None else value
        # pk is not a field, and a name that carries the number of the export is a
        # normal thing to write: without this it would quietly render as nothing
        values["pk"] = self.pk
        return values

    def get_filename(self):
        values = self.filename_context()
        t = Template(self.file_name)
        c = Context({"self": values, **values})
        return t.render(c) + "." + self.file_type

    def is_enabled(self, request=None):
        if self.active is False:
            return False
        # the permission is asked of the user of the request: without one nobody holds it
        if self.permission and not (
            request is not None
            and getattr(request, "user", None) is not None
            and request.user.has_perm(self.permission)
        ):
            return False
        if not self.groups.exists():
            return True
        if request is not None:
            if hasattr(request, "user"):
                if request.user is not None:
                    if request.user.is_superuser:
                        return True
                    intersection = request.user.groups.all() & self.groups.all()
                    if intersection.exists():
                        return True
            return False
        else:
            return True

    def duplicate(self, action_name: str | None = None):
        """
        Clone the export with its sheets and its columns.

        The styles stay shared: they describe an appearance, not a configuration.
        """
        from django.db import transaction

        with transaction.atomic():
            sheets = list(self.sheetexport_set.all().order_by("order"))
            fields = list(self.fieldexport_set.all().order_by("order"))
            groups = list(self.groups.all())
            excluded = list(self.exclude_models.all())

            copy = Export.objects.get(pk=self.pk)
            copy.pk = None
            # a name already at the limit does not take a suffix: on PostgreSQL
            # the insert would fail outright
            limit = self._meta.get_field("action_name").max_length
            copy.action_name = (action_name or "%s (copy)" % self.action_name)[:limit]
            copy.save()
            copy.groups.set(groups)
            copy.exclude_models.set(excluded)

            sheet_map = {}
            for sheet in sheets:
                original_id = sheet.pk
                sheet.pk = None
                sheet.export = copy
                sheet.save()
                sheet_map[original_id] = sheet

            new_fields = []
            for field in fields:
                sheet = sheet_map.get(field.sheet_id)
                if sheet is None:
                    # the column points at a sheet of another export: copying it
                    # as it is would tie the copy to that one
                    continue
                field.pk = None
                field.export = copy
                field.sheet = sheet
                new_fields.append(field)
            FieldExport.objects.bulk_create(new_fields)
        return copy

    @property
    def sheets_tot(self):
        return self.sheetexport_set.count()

    @property
    def fields_tot(self):
        return self.fieldexport_set.count()


class SheetExport(Model):
    """
    Model for set export sheets
    """

    order = models.IntegerField(_("Sheet order"))
    export = models.ForeignKey("Export", verbose_name=_("Export"), on_delete=models.CASCADE)
    sheet_name = models.CharField(max_length=30, verbose_name=_("Sheet name"))

    class Meta:
        db_table = "flexport_sheets"
        verbose_name = _("Export sheet")
        verbose_name_plural = _("Export sheets")

    def __str__(self):
        return self.sheet_name


class FieldExport(Model):
    """
    Fields that are included in sheets with style features
    NOTE: possibility of recursion / duplication of lines per data 1TM
    """

    order = models.PositiveIntegerField(_("Column order"))
    export = models.ForeignKey("Export", verbose_name=_("Export"), on_delete=models.CASCADE)
    sheet = models.ForeignKey("SheetExport", verbose_name=_("Sheet"), on_delete=models.CASCADE)
    model = models.CharField(_("Path"), max_length=2000)
    field = models.CharField(_("Field"), max_length=2000, blank=True, null=True)
    field_header = models.CharField(_("Field header"), max_length=255, blank=True, null=True)
    # not a TextField: some databases store it as a LOB and refuse the DISTINCT of the extractor
    all_fields_exclude = models.CharField(
        _("Fields to leave out"),
        max_length=2000,
        blank=True,
        default="",
        help_text=_("Only used when no field is chosen: comma separated names to leave out."),
    )
    permission = models.CharField(
        _("Permission"),
        max_length=255,
        blank=True,
        default="",
        help_text=format_lazy(
            "{} {}",
            _("Who does not hold this permission gets the file without this column. Example:"),
            "app_label.view_model",
        ),
        validators=[PERMISSION_VALIDATOR],
    )
    # Deprecated, see the note on Export.style_model.
    style_model = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Model header style (no longer used)"),
        blank=True,
        null=True,
        related_name="style_model",
        editable=False,
        on_delete=models.CASCADE,
    )
    style_field = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Header style"),
        blank=True,
        null=True,
        related_name="style_field",
        on_delete=models.CASCADE,
    )
    style_column = models.ForeignKey(
        "StyleExport",
        verbose_name=_("Cell style"),
        blank=True,
        null=True,
        related_name="style_column",
        on_delete=models.CASCADE,
    )

    class Meta:
        db_table = "flexport_fields"
        verbose_name = _("Export field")
        verbose_name_plural = _("Export fields")
        ordering = ["sheet", "order"]

    def __str__(self):
        return "%s %s" % (self.model, (self.field or ""))

    @property
    def is_every_field(self) -> bool:
        """No attribute chosen means every concrete field of the target model."""
        return not self.field

    def excluded_field_names(self) -> list[str]:
        return [name.strip() for name in (self.all_fields_exclude or "").split(",") if name.strip()]

    def get_style_field(self):
        if self.style_field:
            return self.style_field
        if self.export.style_field:
            return self.export.style_field
        return None

    def get_style_column(self):
        if self.style_column:
            return self.style_column
        if self.export.style_column:
            return self.export.style_column
        return None


# ###################################### STYLES #######################################

CHARSET = (
    "ansi_latin",
    "sys_default",
    "symbol",
    "apple_roman",
    "ansi_jap_shift_jis",
    "ansi_kor_hangul",
    "ansi_kor_johab,ansi_chinese_gbk",
    "ansi_chinese_big5",
    "ansi_greek,ansi_turkish",
    "ansi_vietnamese",
    "ansi_hebrew,ansi_arabic",
    "ansi_baltic",
    "ansi_cyrillic",
    "ansi_thai",
    "ansi_latin_ii",
    "oem_latin_i",
)
CHARSET = [(i, i) for i in CHARSET]
COLOURS_DECOD = (
    ("00FFFF", "aqua"),
    ("000000", "black"),
    ("0000FF", "blue"),
    ("666699", "blue_gray"),
    ("00FF00", "bright_green"),
    ("993300", "brown"),
    ("FF8080", "coral"),
    #    ('','cyan_ega'),
    ("000080", "dark_blue"),
    #    ('','dark_blue_ega'),
    ("003300", "dark_green"),
    #    ('','dark_green_ega'),
    ("660066", "dark_purple"),
    ("800000", "dark_red"),
    #    ('','dark_red_ega'),
    #    ('','dark_teal'),
    ("808000", "dark_yellow"),
    #    ('','gold'),
    #    ('','gray_ega'),
    ("C0C0C0", "gray25"),
    ("969696", "gray40"),
    ("808080", "gray50"),
    ("333333", "gray80"),
    #    ('','grey_ega'),
    ("008000", "green"),
    ("CCCCFF", "ice_blue"),
    ("333399", "indigo"),
    ("FFFFCC", "ivory"),
    ("CC99FF", "lavender"),
    ("3366FF", "light_blue"),
    ("CCFFCC", "light_green"),
    ("FF9900", "light_orange"),
    ("CCFFFF", "light_turquoise"),
    ("FFFF99", "light_yellow"),
    ("99CC00", "lime"),
    #    ('','magenta_ega'),
    ("0066CC", "ocean_blue"),
    #    ('','olive_ega'),
    ("333300", "olive_green"),
    ("FF6600", "orange"),
    #    ('','pale_blue'),
    ("9999FF", "periwinkle"),
    ("FF00FF", "pink"),
    ("993366", "plum"),
    #    ('','purple_ega'),
    ("FF0000", "red"),
    ("FF99CC", "rose"),
    ("339966", "sea_green"),
    #    ('','silver_ega'),
    ("00CCFF", "sky_blue"),
    ("FFCC99", "tan"),
    ("008080", "teal"),
    #    ('','teal_ega'),
    ("00FFFF", "turquoise"),
    ("800080", "violet"),
    ("FFFFFF", "white"),
    ("FFFF00", "yellow"),
)

COLOURS = [(i[0], i[0]) for i in COLOURS_DECOD]
FONT_FAMILIES = (
    "Antiqua",
    "Arial",
    "Avqest",
    "Blackletter",
    "Calibri",
    "Comic Sans",
    "Courier",
    "Decorative",
    "Fraktur",
    "Frosty",
    "Garamond",
    "Georgia",
    "Helvetica",
    "Impact",
    "Minion",
    "Modern",
    "Monospace",
    "Palatino",
    "Roman",
    "Script",
    "Swiss",
    "Times New Roman",
    "Verdana",
    "cursive",
    "fantasy",
    "monospace",
    "sans-serif",
    "serif",
)
FONT_FAMILIES = [(i, i) for i in FONT_FAMILIES]
UNDERLINE = ("none", "single", "single_acc", "double", "double_acc")
UNDERLINE = [(i, i) for i in UNDERLINE]
HORIZONTAL = (
    "general",
    "left",
    "center|centre",
    "right",
    "filled",
    "justified",
    "center|centre_across_selection",
    "distributed",
)
HORIZONTAL = [(i, i) for i in HORIZONTAL]
VERTICAL = ("top", "center|centre", "bottom", "justified", "distributed")
VERTICAL = [(i, i) for i in VERTICAL]
BORDER_BASE = (
    "no_line",
    "thin",
    "medium",
    "dashed",
    "dotted",
    "thick",
    "double",
    "hair",
    "mediumDashed",
    "dashDot",
    "mediumDashDot",
    "dashDotDot",
    "mediumDashDotDot",
    "slantDashDot",
)
BORDER = [(i, i) for i in BORDER_BASE]
PATTERN = (
    "no_fill",
    "none",
    "solid",
    "solid_fill",
    "solid_pattern",
    "fine_dots",
    "alt_bars",
    "sparse_dots",
    "thick_horz_bands",
    "thick_vert_bands",
    "thick_backward_diag",
    "thick_forward_diag",
    "big_spots",
    "bricks",
    "thin_horz_bands",
    "thin_vert_bands",
    "thin_backward_diag",
    "thin_forward_diag",
    "squares",
    "diamonds",
)
PATTERN = [(i, i) for i in PATTERN]


class StyleExport(Model):
    """
    Model to manage cell styles
    """

    HEADER = "header"
    DEFAULT_FOR = (
        ("", _("Nothing: this style is only used where it is chosen")),
        (HEADER, _("Every header")),
        ("text", _("Every text column")),
        ("integer", _("Every whole number column")),
        ("decimal", _("Every decimal number column")),
        ("boolean", _("Every yes/no column")),
        ("date", _("Every date column")),
        ("datetime", _("Every date and time column")),
        ("time", _("Every time column")),
    )

    name = models.CharField(_("Style name"), max_length=255)
    default_for = models.CharField(
        _("Used by default for"),
        max_length=20,
        blank=True,
        default="",
        choices=DEFAULT_FOR,
        help_text=_(
            "Fills the gaps: a column with no style of its own and no style on its export takes this one. "
            "One style at most per entry, the previous one gives it up."
        ),
    )
    code = models.SlugField(
        _("Code"),
        max_length=50,
        blank=True,
        default="",
        help_text=_("Identifier of a style shipped with the package, empty for a style of your own."),
    )
    is_builtin = models.BooleanField(_("Shipped with the package"), default=False)
    css = models.TextField(
        verbose_name=_("Extra properties"),
        blank=True,
        default="",
        help_text=_("Advanced: xlsxwriter properties as a JSON object, merged over everything else."),
    )
    num_format = models.CharField(_("Number format"), max_length=64, blank=True, default="", choices=NUM_FORMATS)
    font_size = models.PositiveSmallIntegerField(_("Font size"), default=11)
    column_width = models.PositiveSmallIntegerField(_("Column width"), null=True, blank=True)

    # FONT
    bold = models.BooleanField(_("Bold"), blank=True, default=False)
    charset = models.CharField(_("Character set"), max_length=50, choices=CHARSET, default="sys_default")
    colour = ColorLiteField(_("Colour"), max_length=50, default="000000")
    font_family = models.CharField(_("Font name"), max_length=50, choices=FONT_FAMILIES, default="Arial")
    italic = models.BooleanField(_("Italic"), blank=True, default=False)
    outline = models.BooleanField(_("Outline"), blank=True, default=False)
    shadow = models.BooleanField(_("Shadow"), blank=True, default=False)
    underline = models.CharField(_("Underline"), max_length=50, choices=UNDERLINE, default="none")

    # ALIGNMENT
    direction = models.CharField(
        _("Direction"), max_length=50, choices=(("general", "general"), ("lr", "lr"), ("rl", "rl")), default="general"
    )
    horizontal = models.CharField(_("Horizontal align"), max_length=50, choices=HORIZONTAL, default="general")
    indent = models.IntegerField(_("Indent"), choices=[(i, str(i)) for i in range(0, 16)], default=0)
    rotation = models.IntegerField(_("Rotation"), choices=[(i, str(i)) for i in range(-90, 91)], default=0)
    shrink_to_fit = models.BooleanField(_("Shrink to fit"), blank=True, default=False)
    vertical = models.CharField(_("Vertical align"), max_length=50, choices=VERTICAL, default="bottom")
    wrap = models.BooleanField(_("Wrap text"), blank=True, default=False)

    # BORDERS
    left = models.CharField(_("Left"), max_length=50, choices=BORDER, default="none")
    right = models.CharField(_("Right"), max_length=50, choices=BORDER, default="none")
    top = models.CharField(_("Top"), max_length=50, choices=BORDER, default="none")
    bottom = models.CharField(_("Bottom"), max_length=50, choices=BORDER, default="none")
    diag = models.CharField(_("Diagonal"), max_length=50, choices=BORDER, default="none")
    left_colour = ColorLiteField(_("Left colour"), max_length=50, default="000000")
    right_colour = ColorLiteField(_("Right colour"), max_length=50, default="000000")
    top_colour = ColorLiteField(_("Top colour"), max_length=50, default="000000")
    bottom_colour = ColorLiteField(_("Bottom colour"), max_length=50, default="000000")
    diag_colour = ColorLiteField(_("Diagonal colour"), max_length=50, default="000000")
    need_diag_1 = models.BooleanField(_("Enable diagonal 1"), blank=True, default=False)
    need_diag_2 = models.BooleanField(_("Enable diagonal 2"), blank=True, default=False)

    # PATTERN
    back_colour = ColorLiteField(_("Background colour"), max_length=50, default="ffffff")
    fore_colour = ColorLiteField(_("Foreground colour"), max_length=50, default="ffffff")
    pattern = models.CharField(_("Pattern"), max_length=50, choices=PATTERN, default="none")

    class Meta:
        db_table = "flexport_styles"
        verbose_name = _("Export cell style")
        verbose_name_plural = _("Export cell styles")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """
        One style at most stands for each entry, so the previous one gives it up.

        Both writes go in one transaction: on their own, two saves crossing each
        other leave the entry with no style at all. A save that does not touch
        the field revokes nothing, or `save(update_fields=["name"])` would take
        the mark away from everybody.
        """
        touched = kwargs.get("update_fields")
        with transaction.atomic():
            super().save(*args, **kwargs)
            if self.default_for and (touched is None or "default_for" in touched):
                StyleExport.objects.filter(default_for=self.default_for).exclude(pk=self.pk).update(default_for="")

    @classmethod
    def defaults_by_kind(cls) -> dict[str, int]:
        """The style chosen for each kind of column, by its id."""
        return dict(cls.objects.exclude(default_for="").values_list("default_for", "id"))

    def to_xlsxwriter(self, debug: bool = False) -> dict:
        """The properties to hand to Workbook.add_format for this style."""
        return style_to_properties(self, debug=debug)

    @property
    def css_render(self) -> dict:
        """Kept for the projects that used it. Prefer to_xlsxwriter."""
        return self.to_xlsxwriter()

    @property
    def css_preview(self) -> str:
        """Inline CSS that mirrors the style, used by the admin preview."""
        return style_to_css(self)
