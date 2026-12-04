"""The rules both configuration screens have to obey.

There are two ways to configure an export: the Django admin and, where
django-webix is installed, the Webix one. They render nothing in common, but the
rules they enforce are the same, and a rule written inside one form is a rule the
other screen does not have.

So the rules live here, as plain functions over the models. What stays in the
forms is the part that belongs to a framework: which exception to raise, where to
attach the message, how to report it to the user.
"""

from typing import TYPE_CHECKING, Any

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _, ngettext

from flexport.utils_search import KIND_CONCRETE, ROOT_PATH, resolve_path

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser, AnonymousUser

    from flexport.models import Export, SheetExport

# An uploaded configuration is read whole into memory, and
# DATA_UPLOAD_MAX_MEMORY_SIZE looks at the post and not at the files attached to
# it. A real configuration is a handful of kilobytes; this is two orders of
# magnitude above the largest one seen, and still small enough to read.
MAX_CONFIGURATION_BYTES = 2 * 1024 * 1024

# Spreadsheet rules, checked without pulling in a writer library.
INVALID_SHEET_CHARS = set("[]:\\?/*\x00")
MAX_SHEET_NAME_LENGTH = 31

# The formats that render a document out of a template instead of a grid.
TEMPLATE_FORMATS = ("pdf", "html")

# The settings only a csv reads, asked for where they are read and nowhere else.
CSV_FORMATS = ("csv",)
CSV_FIELDS = ("csv_delimiter", "csv_decimal_separator", "csv_bom", "csv_date_format", "csv_datetime_format")

# Columns are numbered with gaps, so one can be slipped between two others.
ORDER_STEP = 10


def is_valid_sheet_name(name: str) -> bool:
    """Spreadsheet sheet name rules, checked without pulling in a writer library."""
    if not name or len(name) > MAX_SHEET_NAME_LENGTH:
        return False
    if name.startswith("'") or name.endswith("'"):
        return False
    return not (set(name) & INVALID_SHEET_CHARS)


def template_required_for(file_type: str | None) -> bool:
    """These formats render a template, and without one there is nothing to write."""
    return file_type in TEMPLATE_FORMATS


def csv_settings_for(file_type: str | None) -> bool:
    """Whether the format reads the csv settings: for any other they stay at their defaults."""
    return file_type in CSV_FORMATS


def unknown_permissions(export: "Export") -> list[str]:
    """
    The permissions named on the export and on its columns that this project does not have.

    The form only checks the app_label.codename shape. A codename written wrong
    passes it and then refuses everybody but a superuser, who usually is the one
    configuring: without a warning the export looks fine to the only person who
    would notice.
    """
    names = {export.permission} | set(export.fieldexport_set.values_list("permission", flat=True))
    unknown = []
    for name in sorted(filter(None, names)):
        app_label, dot, codename = name.partition(".")
        if not dot or not Permission.objects.filter(content_type__app_label=app_label, codename=codename).exists():
            unknown.append(name)
    return unknown


def unknown_permissions_message(export: "Export") -> str | None:
    """The warning about unknown_permissions, None when there is nothing to say."""
    unknown = unknown_permissions(export)
    if not unknown:
        return None
    return _("These permissions do not exist, so only a superuser holds them: %(names)s") % {
        "names": ", ".join(unknown)
    }


def next_field_order(export: "Export | None") -> int:
    """The order of the column that comes after the last one."""
    if export is None or export.pk is None:
        return ORDER_STEP
    highest = export.fieldexport_set.order_by("-order").values_list("order", flat=True).first()
    return (highest or 0) + ORDER_STEP


def resolve_sheet_for_column(
    export: "Export | None", chosen: "SheetExport | None"
) -> tuple["SheetExport | None", str | None]:
    """
    Which sheet a column belongs to, when nobody was asked.

    While an export has one sheet the question has one answer, and asking it puts
    a required field in front of a choice that does not exist. With more than one
    sheet the answer has to come from somebody.

    Returns the sheet and, when it cannot be decided, the message to show.
    """
    if chosen is not None:
        return chosen, None
    if export is None or export.pk is None:
        return None, None
    sheets = list(export.sheetexport_set.order_by("order")[:2])
    if len(sheets) == 1:
        return sheets[0], None
    if sheets:
        return None, _("Choose the sheet this column belongs to.")
    # No sheet at all is a different problem, and count_valid_sheet_forms reports it.
    return None, None


def count_valid_sheet_forms(forms: list) -> int:
    """
    How many sheets the page is really carrying.

    An export without a single sheet would produce an empty file. Django raises
    AttributeError instead of exposing cleaned_data on an invalid subform, so an
    invalid sheet counts as no sheet.
    """
    count = 0
    for form in forms:
        try:
            if form.cleaned_data:
                count += 1
        except AttributeError:
            pass
    return count


def model_change_warning(export: "Export | None", has_changed: bool, confirmed: bool) -> str | None:
    """
    Why changing the model of a configured export is not a small edit.

    Every column is a path that starts from the model, so another model leaves
    those columns pointing nowhere. It stays allowed, once it is said out loud.

    Returns the message to show, or None when there is nothing to warn about.
    """
    if export is None or export.pk is None or not has_changed or confirmed:
        return None
    columns = export.fieldexport_set.count()
    if not columns:
        return None
    return _(
        "This export has %(count)d columns, and each of them is a path that starts from the model. "
        "Tick the box below to change it anyway."
    ) % {"count": columns}


def count_broken_columns(export: "Export", model: type | None) -> int:
    """How many columns no longer resolve on the model the export now points at."""
    if model is None:
        return 0
    broken = 0
    for field in export.fieldexport_set.all():
        if not resolve_path(model, field.model or ROOT_PATH, field.field or "").get("ok"):
            broken += 1
    return broken


def header_refused_for_every_field(field: str | None, header: str | None) -> str | None:
    """
    Why a heading written on an "every field" column is refused.

    Such a column writes one heading per attribute of the model, taken from the
    model itself, and the one typed here is never read. The Django screen disables
    the input and says so; a rule on the server says it in both screens, and says
    it also to whoever posts the form without ever seeing either.
    """
    if field:
        return None
    if not (header or "").strip():
        return None
    return _("A column that exports every field takes its headings from the model: leave this empty.")


def count_unreachable_columns(export: "Export", new_depth: int, previous_depth: int | None) -> int:
    """
    How many columns the picker will no longer find after a shallower search.

    A shallower search breaks nothing: the extractor never reads the depth, it
    walks the paths it is given. What changes is that those columns can no longer
    be reached through the picker.
    """
    if previous_depth is None or new_depth >= previous_depth:
        return 0
    return sum(
        1 for path in export.fieldexport_set.values_list("model", flat=True) if len(path.split(".")) - 1 > new_depth
    )


def search_content_types(term: str = "") -> list[dict[str, Any]]:
    """
    Every model of the project, searched by application, table name and readable name.

    The readable name lives in the code and not in the database, so the filter
    runs in python. A project has a few hundred content types at most, and one
    query over all of them costs less than the thousands of options a plain
    dropdown used to write into the page.

    Everything that matches comes back. Trimming to a page is left to the caller,
    which also has to say how many matched in total.
    """
    term = (term or "").strip().lower()
    results = []
    for content_type in ContentType.objects.all().order_by("app_label", "model"):
        model = content_type.model_class()
        label = str(model._meta.verbose_name) if model is not None else content_type.model
        haystack = "%s %s %s" % (content_type.app_label, content_type.model, label)
        if term and term not in haystack.lower():
            continue
        results.append(
            {
                "id": content_type.pk,
                "app_label": content_type.app_label,
                "model": content_type.model,
                "label": label,
                "missing": model is None,
            }
        )
    return results


def can_manage_flexport(user: "AbstractBaseUser | AnonymousUser | None") -> bool:
    """
    Who is allowed to configure an export.

    Configuring one means choosing any model of the project and reading it, so the
    default here is the narrow one. A project that wants to hand the screens to
    somebody else writes can_manage_flexport on its own user model, and this
    honours it: flexport cannot know what that model looks like.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    own = getattr(user, "can_manage_flexport", None)
    if callable(own):
        return bool(own())
    return bool(user.is_superuser)


# A column is two values, the path and the attribute on it, and a suggest carries
# one. They travel joined by this, and the form splits them again on the way in.
# Neither a dotted path nor a python attribute can contain it.
PAIR_SEPARATOR = "::"


def join_column_pair(path: str, field: str | None, kind: str | None = None) -> str:
    """
    The halves of a column as one value, for a control that holds one.

    The kind of the attribute is appended when there is one, and it is there only
    to tell two choices apart: a concrete field and a virtual one can carry the
    same name on the same model, and then the path and the attribute do not say
    which of the two was picked. FieldExport has nowhere to store it, so it is
    dropped again on the way in.
    """
    value = "%s%s%s" % (path or ROOT_PATH, PAIR_SEPARATOR, field or "")
    if kind:
        value = "%s%s%s" % (value, PAIR_SEPARATOR, kind)
    return value


def split_column_pair(value: str | None) -> tuple[str, str]:
    """
    The path and the attribute, back from the single value a control handed over.

    A value without the separator is a bare path, which is what "every field of
    this model" looks like and what older configurations hold. Whatever follows
    the attribute told the choices apart and is not part of the column.
    """
    if not value:
        return ROOT_PATH, ""
    path, separator, rest = value.partition(PAIR_SEPARATOR)
    if not separator:
        return value, ""
    return path or ROOT_PATH, rest.partition(PAIR_SEPARATOR)[0]


def as_webix_options(results: list[dict[str, Any]], id_key: str = "pair") -> list[dict[str, Any]]:
    """
    Search results in the shape a Webix suggest reads.

    The search endpoints answer with a wrapper and with the keys the picker of the
    Django admin needs. A suggest wants a bare list of id and value, and reads
    nothing else, so the translation happens once here instead of in every script.

    By default the id carries both halves of a column, plus the kind of attribute.
    Reading only the path would hand back the same id for every attribute of a
    model, and a column saved with no attribute exports all of them: a wrong choice
    that looks like a right one. Path and attribute alone are not unique either,
    because a concrete field and a virtual one can share a name.
    """
    options = []
    for result in results:
        if id_key == "pair":
            identifier = join_column_pair(result.get("model"), result.get("field"), result.get("field_kind"))
        else:
            identifier = result.get(id_key)
        if identifier is None:
            continue
        option = {"id": "%s" % identifier, "value": result.get("label") or "%s" % identifier}
        # What the choice costs, carried alongside the label: how many columns it
        # writes, what kind of attribute it is, and why it does not resolve. A
        # suggest reads none of these and ignores them, while the screen that wants
        # to say so on the row would otherwise have to ask the server a second time.
        option["columns"] = result.get("columns") or 1
        option["kind"] = result.get("field_kind") or ""
        if result.get("ok") is False:
            option["error"] = "%s" % (result.get("error") or "")
        options.append(option)
    return options


def column_note(columns: int | None, kind: str | None, error: str | None, keys: list | None = None) -> str:
    """
    What a row has to say about the choice it holds, and nothing when it has nothing.

    Three things are worth a word: a path that no longer resolves, a choice that
    writes more than one column, and an attribute that is not a field of the model.
    Everything else is the ordinary case and stays silent.
    """
    if error:
        return "%s" % error
    if (columns or 1) > 1:
        said = ngettext("%(count)d column", "%(count)d columns", columns) % {"count": columns}
        return "%s: %s" % (said, ", ".join("%s" % key for key in keys)) if keys else said
    if kind and kind != KIND_CONCRETE:
        return "%s" % kind
    return ""


def configuration_size_error(size: int | None) -> str | None:
    """Why a picked file is not going to be read. None when there is no reason."""
    if size is None or size <= MAX_CONFIGURATION_BYTES:
        return None
    return _("The file is too large: a configuration is at most %(max)d kB.") % {
        "max": MAX_CONFIGURATION_BYTES // 1024
    }


def import_done_message(names: list[str]) -> str:
    """What was read, said once for a document and once for a file full of them."""
    if len(names) == 1:
        return _("Export %(name)s ready.") % {"name": names[0]}
    return ngettext("%(count)d export read.", "%(count)d exports read.", len(names)) % {"count": len(names)}
