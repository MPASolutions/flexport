"""
The configuration forms, as Webix renders them.

They ask exactly what the Django admin forms ask and refuse exactly what those
refuse: every rule comes from ``flexport.utils``, which is the only place either
screen reads them from. What lives here is the part that belongs to a framework,
namely which Webix view a field becomes and where it sits on the page.

Importing this module needs django-webix. Nothing imports it on its own: a project
without django-webix never names it, and never pays for it.
"""

from collections import OrderedDict

from django import forms
from django.urls import reverse
from django.utils.html import escape
from django.utils.translation import gettext_lazy as _
from django_webix.forms import WebixColorInput, WebixModelForm, collapsible_group
from django_webix.forms.formsets import BaseWebixInlineFormSet

from flexport.formats import available_choices, is_available
from flexport.models import Export, FieldExport, SheetExport, StyleExport
from flexport.utils import (
    CSV_FIELDS,
    PAIR_SEPARATOR,
    can_manage_flexport,
    column_note,
    count_valid_sheet_forms,
    csv_settings_for,
    header_refused_for_every_field,
    is_valid_sheet_name,
    join_column_pair,
    model_change_warning,
    next_field_order,
    resolve_sheet_for_column,
    split_column_pair,
    template_required_for,
)
from flexport.utils_search import ROOT_PATH, resolve_path

# The relation fields of a column whose options are the same on every row of the
# page, so the formset reads them once and hands the same list to all the rows.
SHARED_CHOICE_FIELDS = ("sheet", "style_field", "style_column")

# The panel of a row lays its fields side by side, so each one gets a label column
# of its own: the full width of a page label, repeated, is what pushes them apart.
PANEL_LABEL_WIDTH = 150
PANEL_ROW_HEIGHT = 34

# Room for the icon that stands next to the path a row holds.
COLUMN_NOTE_WIDTH = 28
# The colours the icon is drawn in: the ordinary one and the one a broken path gets.
COLUMN_NOTE_COLOUR = "#94a1b3"
COLUMN_NOTE_ALARM = "#c0392b"
# Which icon says what: a broken path, a choice that writes several columns, and an
# attribute that is not a field of the model.
COLUMN_NOTE_ICON_ALARM = "fas fa-triangle-exclamation"
COLUMN_NOTE_ICON_MULTI = "fas fa-table-columns"
COLUMN_NOTE_ICON_KIND = "fas fa-circle-info"

# The colour columns of a style, all rendered by the Webix picker.
COLOUR_FIELDS = (
    "colour",
    "back_colour",
    "fore_colour",
    "left_colour",
    "right_colour",
    "top_colour",
    "bottom_colour",
    "diag_colour",
)


class ExportWebixForm(WebixModelForm):
    """The export itself. The application is not asked: it comes with the model."""

    confirm_model_change = forms.BooleanField(
        label=_("Change the model anyway"),
        required=False,
        help_text=_("The columns already configured are kept, and the ones that no longer resolve are reported."),
    )

    class Meta:
        model = Export
        localized_fields = "__all__"
        widgets = {"app_label": forms.HiddenInput()}
        fields = [
            "action_name",
            "active",
            "app_label",
            "csv_bom",
            "csv_date_format",
            "csv_datetime_format",
            "csv_decimal_separator",
            "csv_delimiter",
            "depth",
            "description",
            "exclude_models",
            "file_name",
            "file_type",
            "groups",
            "model",
            "permission",
            "style_column",
            "style_field",
            "template",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["app_label"].required = False
        # A format whose library is missing is not offered, and the one already
        # saved stays on the list even when its library is gone: dropping it would
        # clear the configuration of that export the first time somebody looks.
        current = self.instance.file_type if self.instance is not None else None
        field = self.fields["file_type"]
        field.choices = available_choices(list(field.choices), keep=current)
        if current and not is_available(current):
            field.help_text = _("The library this format needs is missing here: the export cannot be produced.")

    def clean(self):
        cl_data = self.cleaned_data
        if template_required_for(cl_data.get("file_type")) and cl_data.get("template") is None:
            raise forms.ValidationError(_("You must set the template when you choose one of HTML or PDF export types"))

        # The application is the one of the model: asking it twice only made room
        # for the two to disagree.
        content_type = cl_data.get("model")
        if content_type is not None:
            cl_data["app_label"] = content_type.app_label

        warning = model_change_warning(
            self.instance,
            has_changed="model" in self.changed_data,
            confirmed=bool(cl_data.get("confirm_model_change")),
        )
        if warning is not None:
            raise forms.ValidationError({"model": warning})
        return cl_data

    # The longest label is the depth of the search, and it still fits: narrower
    # than this and it would wrap.
    label_width = 260

    def get_fieldsets(self, **kwargs) -> list:
        # These two are reset by __init__, so a class attribute would be lost in
        # silence: they have to be set here, before get_elements reads them.
        # Only what django-webix can actually search belongs here: it looks the
        # term up through autocomplete_search_fields and, on a model that does not
        # declare it, answers objects.none(). Groups, styles and templates count in
        # the tens at most, so they stay plain dropdowns carrying their own options.
        self.autocomplete_fields = ["model", "exclude_models"]

        fs = self.get_elements
        confirm = self.add_prefix("confirm_model_change")
        # The box only makes sense once the model on screen differs from the saved
        # one, and the script that watches the model field is what reveals it.
        fs[confirm].update({"hidden": True})
        # A textarea inside a rows layout grows to fill whatever room is left, and the
        # description is a one-line note: 40px is all it gets.
        fs[self.add_prefix("description")].update({"height": 40})

        # The document template is read by two file types and by no other, so it
        # stays out of sight until one of them is chosen. The script watching the
        # file type is what brings it back.
        if not template_required_for(self.instance.file_type if self.instance is not None else None):
            fs[self.add_prefix("template")].update({"hidden": True})
        # The same holds for the settings only a csv reads: the script watching the
        # file type brings them back, and their values stay as they are meanwhile.
        if not csv_settings_for(self.instance.file_type if self.instance is not None else None):
            for name in CSV_FIELDS:
                fs[self.add_prefix(name)].update({"hidden": True})

        def row(name):
            return {"cols": [fs[self.add_prefix(name)]]}

        essential = [
            row("action_name"),
            row("file_name"),
            row("model"),
            {"cols": [fs[confirm]]},
            row("app_label"),
        ]
        advanced = [
            row("file_type"),
            row("template"),
            row("depth"),
            row("active"),
            row("description"),
            row("exclude_models"),
            row("groups"),
            row("permission"),
            row("style_field"),
            row("style_column"),
        ]
        advanced += [row(name) for name in CSV_FIELDS]
        return [
            {"rows": essential},
            collapsible_group(
                _("Advanced settings"),
                advanced,
                collapsed=not self.opens_on_every_setting(),
                group_id=self.add_prefix("advanced-group"),
            ),
        ]

    def opens_on_every_setting(self) -> bool:
        """
        Whether the page opens with everything in sight.

        Hiding a chosen format or a list of groups behind a closed header would
        make the export look like something it is not, and a rejected form has to
        show what it refused even when that field is one of the hidden ones.
        """
        if self.is_bound:
            return True
        if self.instance is None:
            return True
        # A new export holds the defaults of the model and has nothing to show yet,
        # and has_advanced_settings answers False for it: the page opens short, the
        # same way the Django screen does.
        return bool(self.instance.has_advanced_settings)


class SheetExportWebixForm(WebixModelForm):
    class Meta:
        model = SheetExport
        localized_fields = "__all__"
        fields = ["order", "sheet_name"]

    @property
    def get_elements(self) -> OrderedDict:
        fs = super().get_elements
        explain_row_buttons(
            self,
            fs,
            drag=_("Drag to change the order of the sheets"),
            panel=_("Advanced settings of this sheet"),
            remove=_("Remove this sheet"),
        )
        return fs

    def clean_sheet_name(self):
        data = self.cleaned_data["sheet_name"]
        if not is_valid_sheet_name(data):
            raise forms.ValidationError(
                _("Sheet names are at most 31 characters long and cannot contain [ ] : \\ ? / * or quotes.")
            )
        return data


class SheetExportWebixFormSet(BaseWebixInlineFormSet):
    """
    An export without a single sheet would produce an empty file.

    Built on the webix base and not on the Django one: the inline is rendered from
    what that base carries, so a plain BaseInlineFormSet here would leave the row
    without its container, its permissions and its management form.
    """

    def clean(self):
        if count_valid_sheet_forms(self.forms) < 1:
            raise forms.ValidationError(_("At least one sheet is required."))


def column_note_icon(text: str, broken: bool, several: bool) -> str:
    """The icon a row shows next to its path, as html. Nothing to say, nothing drawn."""
    if not text:
        return ""
    if broken:
        icon, colour = COLUMN_NOTE_ICON_ALARM, COLUMN_NOTE_ALARM
    elif several:
        icon, colour = COLUMN_NOTE_ICON_MULTI, COLUMN_NOTE_COLOUR
    else:
        icon, colour = COLUMN_NOTE_ICON_KIND, COLUMN_NOTE_COLOUR
    return '<span class="webix_icon %s" style="color:%s;" title="%s"></span>' % (icon, colour, escape(text))


def explain_row_buttons(form, elements: OrderedDict, drag: str, panel: str, remove: str) -> None:
    """
    Say what the controls of a row do, since none of them carries a label.

    A handle, a button of three dots and a bin are icons and nothing else: what
    they do is guesswork until the pointer rests on them.
    """
    handle_id = form.row_handle_id()
    if handle_id in elements:
        # A template is html, so the title goes inside it: there is no label to hang
        # a webix tooltip on. Escaped and held in double quotes, because an apostrophe
        # in the text would otherwise close the attribute halfway through the sentence.
        elements[handle_id]["template"] = '<span title="%s" class="webix_icon fas fa-grip-vertical"></span>' % escape(
            drag
        )
    toggle_id = form.row_panel_toggle_id()
    if toggle_id in elements:
        elements[toggle_id]["tooltip"] = panel
    for name, element in elements.items():
        if name.endswith("-DELETE-icon"):
            element["tooltip"] = remove


class FieldExportWebixForm(WebixModelForm):
    """
    One column of an export.

    The sheet and the order are not asked of anybody: while the export has one
    sheet the first has a single answer, and the second is set by dragging the row.
    Refusing a row because one of them is empty puts "this field is required" under
    a field nobody can see, so both are filled in here instead.
    """

    class Meta:
        model = FieldExport
        localized_fields = "__all__"
        fields = [
            "sheet",
            "order",
            "model",
            "field",
            "field_header",
            "all_fields_exclude",
            "permission",
            "style_field",
            "style_column",
        ]

    def __init__(self, *args, export=None, shared_choices=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.export = export or getattr(self.instance, "export", None)
        self._resolved = None
        self.fields["sheet"].required = False
        self.fields["order"].required = False
        # While the export has one sheet there is nothing to choose, and a column
        # can only ever belong to a sheet of its own export.
        if self.export is not None and self.export.pk is not None:
            self.fields["sheet"].queryset = SheetExport.objects.filter(export=self.export).order_by("order")
        self._use_shared_choices(shared_choices)

    def _use_shared_choices(self, shared_choices: dict | None) -> None:
        """
        Take the options of the three relation fields from lists the formset read once.

        Every row of the page offers the same sheets and the same styles, and left
        alone a ModelChoiceField reads its own queryset for each row while
        get_elements counts it to decide whether the field deserves a search box.
        On an export of ninety columns that is a few hundred queries returning the
        same rows over and over. The queryset stays where it is, so validation and
        the value of a bound field are unchanged: only the options come from here.
        """
        # naming the fields keeps get_elements from counting their rows, which is
        # the other half of the queries and would happen even with the options ready
        self.autocomplete_fields_exclude = list(getattr(self, "autocomplete_fields_exclude", []))
        for name in SHARED_CHOICE_FIELDS:
            if name in self.fields and name not in self.autocomplete_fields_exclude:
                self.autocomplete_fields_exclude.append(name)
        if not shared_choices:
            return
        for name, choices in shared_choices.items():
            if name in self.fields:
                self.fields[name].choices = choices

    def clean(self):
        cl_data = super().clean()
        # The picker holds one value and a column is two, so the choice arrives
        # joined and is taken apart here. Doing it anywhere else would let a column
        # be saved with no attribute, which means "export every field of the model":
        # a wrong configuration that looks exactly like a deliberate one.
        chosen = cl_data.get("model")
        if chosen and PAIR_SEPARATOR in chosen:
            path, field = split_column_pair(chosen)
            cl_data["model"] = self.instance.model = path
            cl_data["field"] = self.instance.field = field
        # asked after the split, because until then the attribute of the column
        # still travels inside the joined value and would read as empty
        refused = header_refused_for_every_field(cl_data.get("field"), cl_data.get("field_header"))
        if refused is not None:
            self.add_error("field_header", refused)
        if cl_data.get("sheet") is None:
            sheet, error = resolve_sheet_for_column(self.export, None)
            if sheet is not None:
                cl_data["sheet"] = self.instance.sheet = sheet
            elif error is not None:
                self.add_error("sheet", error)
        if cl_data.get("order") is None:
            cl_data["order"] = self.instance.order = next_field_order(self.export)
        return cl_data

    @property
    def get_elements(self) -> OrderedDict:
        """
        What the row shows, and by the same token what its heading row shows.

        These two are hidden here and not in ``get_fieldsets`` because the headings
        are built from a fresh read of this property: an element hidden further down
        the line stays a heading with no cell under it, and every heading after it
        sits over the wrong column.
        """
        fs = super().get_elements
        # While the export has one sheet there is nothing to choose, and a column
        # that shows a picker with a single entry asks a question with one answer.
        # The Django screen hides that cell for the same reason. Hidden is not
        # absent: the value still travels, and the clean fills it in anyway.
        sheet_name = self.add_prefix("sheet")
        if sheet_name in fs and len(self.fields["sheet"].choices) <= 2:
            fs[sheet_name]["hidden"] = True
        # The path carries both halves of a column and the clean splits them again,
        # so the attribute on its own is a cell nobody is meant to answer.
        field_name = self.add_prefix("field")
        if field_name in fs:
            fs[field_name]["hidden"] = True
        # What the choice on this row costs, said on the row itself: how many columns
        # it writes, or why it does not resolve any more. Declared here and not in the
        # template because the headings of a tabular inline are built from these very
        # elements, and one added on the side would shift them all by a column.
        path_name = self.add_prefix("model")
        if path_name in fs:
            with_note = OrderedDict()
            for name, element in fs.items():
                with_note[name] = element
                if name == path_name:
                    with_note[self.column_note_id()] = self.column_note_element()
            fs = with_note
        # The panel is one line across the width of the row, not a form of its own:
        # three fields each carrying the label column of a full page leave the labels
        # of the row above and the controls below out of step with one another. The
        # inline decides which fields end up here, and in_panel is how it says so.
        for element in fs.values():
            if not element.get("in_panel"):
                continue
            element["labelWidth"] = PANEL_LABEL_WIDTH
            if element.get("view") == "textarea":
                # A comma separated list is one line of text: left to itself a
                # textarea grows to whatever room the panel has.
                element["height"] = PANEL_ROW_HEIGHT
        explain_row_buttons(
            self,
            fs,
            drag=_("Drag to change the order of the columns"),
            panel=_("Advanced settings of this column"),
            remove=_("Remove this column"),
        )
        return fs

    def column_note_id(self) -> str:
        """Where the row says what its choice costs."""
        return self.add_prefix("column-note")

    def column_note_element(self) -> dict:
        """
        The cell that carries the icon, empty when the row has nothing to say.

        An icon and not a sentence: the row is already full, and what there is to
        say is one line that only matters while the pointer rests on it.
        """
        resolved = self.resolved_path()
        return {
            "view": "template",
            "borderless": True,
            "width": COLUMN_NOTE_WIDTH,
            # Without an explicit empty heading the tabular header prints the id.
            "header": "",
            "id": self.column_note_id(),
            "template": column_note_icon(
                column_note(
                    resolved.get("columns"),
                    resolved.get("field_kind"),
                    resolved.get("error"),
                    resolved.get("keys"),
                ),
                broken=resolved.get("ok") is False,
                several=(resolved.get("columns") or 1) > 1,
            ),
        }

    def resolved_path(self) -> dict:
        """
        What the saved path resolves to on the model of the export, worked out once.

        Both the option of the combo and the heading placeholder ask for it, and
        get_elements is a property that rebuilds on every read: without a place to
        keep the answer the same walk would be repeated for every read of every row.
        """
        if self._resolved is None:
            path = self.instance.model if self.instance is not None else None
            model = self.export.model.model_class() if self.export is not None else None
            if not path or model is None:
                self._resolved = {}
            else:
                self._resolved = resolve_path(model, path or ROOT_PATH, self.instance.field or "") or {}
        return self._resolved

    def path_option(self) -> list[dict[str, str]]:
        """
        The saved path with the label it resolves to, handed over before any
        request goes out.

        A combo fed from a url shows nothing until somebody searches, so the value
        already configured would read as empty on a page that never asked anything.
        A path that resolves nowhere keeps being shown as it is: blanking it would
        hide the very thing that has to be fixed.
        """
        path = self.instance.model if self.instance is not None else None
        if not path:
            return []
        field = self.instance.field or ""
        label = "%s / %s" % (path, field) if field else path
        resolved = self.resolved_path()
        # the identifier has to be the one the search would hand back for this
        # very attribute, kind included, or the combo would list its own value twice
        kind = resolved.get("field_kind")
        if resolved:
            label = resolved.get("label") or label
            if not resolved.get("ok"):
                label = "%s (%s)" % (label, resolved.get("error") or _("does not resolve"))
        # Same shape the search hands back, or the combo would not recognise its
        # own value and would show the row as if nothing had ever been chosen.
        return [{"id": join_column_pair(path, field, kind), "value": "%s" % label}]

    def get_fieldsets(self, **kwargs) -> list:
        # Styles are counted in the tens, and searching one needs a model that says
        # how: a dropdown with its options already in it costs less and works.
        self.autocomplete_fields = []

        fs = self.get_elements
        path_name = self.add_prefix("model")
        current = self.path_option()
        if self.export is not None and self.export.pk is not None:
            fs[path_name].update(
                {
                    "view": "combo",
                    "placeholder": "%s" % _("search a field"),
                    "value": current[0]["id"] if current else "",
                    "suggest": {
                        "view": "suggest",
                        "keyPressTimeout": 400,
                        "body": {
                            "data": current,
                            "dataFeed": reverse("flexport_webix_field_search", kwargs={"id_extract": self.export.pk}),
                        },
                    },
                }
            )
        # An empty heading is not an empty column: the extractor falls back on the
        # readable name of the field. That name is shown as the placeholder, so the
        # heading that would be written is on screen without being written anywhere.
        header_name = self.add_prefix("field_header")
        if header_name in fs:
            resolved = self.resolved_path()
            # A column that stands for every field of a model writes its own headings,
            # so there is no single name to propose there.
            suggested = "" if resolved.get("multi_column") else (resolved.get("field_label") or "")
            if suggested:
                fs[header_name].update({"placeholder": "%s" % suggested})
        # get_elements is a property that rebuilds on every read, so the edits above
        # live only in this dict: handing it over is what makes them reach the page.
        kwargs["fs"] = fs
        return super().get_fieldsets(**kwargs)


class StyleExportWebixForm(WebixModelForm):
    """A style, with its colours picked instead of typed."""

    class Meta:
        model = StyleExport
        localized_fields = "__all__"
        exclude = ["is_builtin"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in COLOUR_FIELDS:
            if name in self.fields:
                self.fields[name].widget = WebixColorInput()

    def get_fieldsets(self, **kwargs) -> list:
        self.autocomplete_fields = []
        fs = self.get_elements

        def group(*names):
            return [{"cols": [fs[self.add_prefix(name)] for name in names if self.add_prefix(name) in fs]}]

        essential = (
            group("name", "default_for")
            + group("font_family", "font_size")
            + group("colour", "bold")
            + group("italic", "underline")
            + group("back_colour", "pattern")
            + group("horizontal", "vertical")
            + group("wrap", "shrink_to_fit")
            + group("num_format", "column_width")
        )
        borders = (
            group("left", "left_colour")
            + group("right", "right_colour")
            + group("top", "top_colour")
            + group("bottom", "bottom_colour")
        )
        advanced = (
            group("code")
            + group("indent", "rotation")
            + group("direction", "charset")
            + group("outline", "shadow")
            + group("fore_colour")
            + group("diag", "diag_colour")
            + group("need_diag_1", "need_diag_2")
            + group("css")
        )
        return [
            {"rows": essential},
            collapsible_group(_("Borders"), borders, group_id=self.add_prefix("borders-group")),
            collapsible_group(_("Advanced"), advanced, group_id=self.add_prefix("advanced-group")),
        ]


def user_can_manage(request) -> bool:
    """Shortcut for the admins, which all answer the same question."""
    return can_manage_flexport(getattr(request, "user", None))
