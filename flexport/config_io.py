"""
Read and write the configuration of an export as a self contained document.

A Django fixture carries primary keys and is therefore tied to the database it
came from. Everything here refers to things by their natural name instead, so a
configuration can travel between projects: a content type by application and
model, a style by name, a sheet by its own name, a group by name.
"""

import json
from typing import TYPE_CHECKING

from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from flexport.models import Export

FORMAT_VERSION = 1

EXPORT_FIELDS = (
    "action_name",
    "file_name",
    "file_type",
    "description",
    "depth",
    "active",
    "permission",
    "freeze_header",
    "autofilter",
    "csv_delimiter",
    "csv_decimal_separator",
    "csv_bom",
    "csv_date_format",
    "csv_datetime_format",
)

FIELD_FIELDS = ("order", "model", "field", "field_header", "all_fields_exclude", "permission")


def _style_name(style):
    return style.name if style else None


def dump_export(export) -> dict:
    """Describe one export, its sheets and its columns."""
    from flexport import __version__

    sheets = list(export.sheetexport_set.all().order_by("order"))
    by_id = {sheet.pk: sheet.sheet_name for sheet in sheets}

    return {
        "flexport_format": FORMAT_VERSION,
        "flexport_version": __version__,
        "export": {
            **{name: getattr(export, name) for name in EXPORT_FIELDS},
            "model": [export.model.app_label, export.model.model],
            "template": export.template.name if export.template else None,
            "groups": sorted(group.name for group in export.groups.all()),
            "exclude_models": sorted(
                [content_type.app_label, content_type.model] for content_type in export.exclude_models.all()
            ),
            "styles": {
                "field": _style_name(export.style_field),
                "column": _style_name(export.style_column),
            },
        },
        "sheets": [{"order": sheet.order, "sheet_name": sheet.sheet_name} for sheet in sheets],
        "fields": [
            {
                **{name: getattr(field, name) for name in FIELD_FIELDS},
                "sheet": by_id.get(field.sheet_id),
                "styles": {
                    "field": _style_name(field.style_field),
                    "column": _style_name(field.style_column),
                },
            }
            for field in export.fieldexport_set.all().order_by("sheet__order", "order")
        ],
    }


def _header_style_name(styles) -> str:
    """
    The header style of a document, old ones included.

    Documents written before the two targets carried a separate "model" entry
    that wrote the very same header. It is read as a fallback and never written
    again.
    """
    styles = _named(styles)
    return styles.get("field") or styles.get("model") or ""


def documents_of(payload) -> list[dict]:
    """
    The documents a file carries.

    Downloading the configuration of two or more exports writes a list, so the file
    this very package produces is not always a single document. Anything else is
    not a configuration at all, and saying so here is what keeps a picked file from
    reaching the readers below in a shape they never expected.
    """
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list) and payload and all(isinstance(item, dict) for item in payload):
        return list(payload)
    raise ValueError(_("The file does not carry a configuration."))


def _entries(value) -> list[dict]:
    """The rows of a list of objects, with everything else left out."""
    if not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, dict)]


def _named(value) -> dict:
    """A sub object of the document, or an empty one when it is anything else."""
    return value if isinstance(value, dict) else {}


def parse_uploaded_document(raw: bytes) -> list[dict]:
    """
    Turn the bytes of an uploaded file into the documents it carries.

    Everything that can go wrong here becomes the same answer: bytes that are
    not valid UTF-8, text that is not valid JSON, JSON nested deep enough to
    exhaust the interpreter's own recursion limit (``RecursionError`` is not
    a subclass of either of the other two, and json.loads has no depth limit
    of its own), or valid JSON that is not a configuration at all. A
    ``ValueError`` is what every screen that reads a file already turns into
    a message for whoever picked it, so that is what leaves here.
    """
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError(_("The file is not a valid document.")) from error
    return documents_of(payload)


def _row_errors(model_cls, values: dict, field_names: tuple[str, ...], required: bool = True) -> list[str]:
    """
    What is wrong with one row before it ever reaches the database.

    Everything caught here would otherwise surface downstream as an exception
    with nothing to say to whoever picked the file: a required column left
    empty (``IntegrityError``), a whole number carrying a dict or a list
    (``TypeError`` instead of the ``ValueError`` a bad numeric string would
    raise), or text past the column's own length. The length is read from
    the field itself, not assumed: PostgreSQL enforces it and raises
    ``DataError``, SQLite does not enforce it at all, so trusting either
    database to say so would leave the check invisible in the test suite.
    """
    errors = []
    for name in field_names:
        field = model_cls._meta.get_field(name)
        value = values.get(name)
        if value is None:
            if required and not field.has_default() and not field.null:
                errors.append(_("Missing required field: %(name)s") % {"name": field.verbose_name})
            continue
        if isinstance(field, models.IntegerField) and isinstance(value, (dict, list)):
            errors.append(_("%(name)s must be a number.") % {"name": field.verbose_name})
        elif isinstance(value, str) and field.max_length and len(value) > field.max_length:
            errors.append(
                _("%(name)s is too long: %(length)d characters, %(max)d allowed.")
                % {"name": field.verbose_name, "length": len(value), "max": field.max_length}
            )
        elif isinstance(value, str) and value:
            # the rules of the field itself, the shape of a permission for one: a
            # document does not pass through the forms that would apply them
            try:
                field.run_validators(value)
            except ValidationError as error:
                errors.append("%s: %s" % (field.verbose_name, " ".join(error.messages)))
    return errors


def _prepared_values(model_cls, source: dict, field_names: tuple[str, ...]) -> dict:
    """
    The values a document supplies for one row, minus the ones left out.

    A value that is missing or written as null is dropped when the field has
    a default of its own, so the database applies that default exactly as it
    would for a row nobody described that field for. Passing it through as an
    explicit ``None`` instead would silently discard the default and fail the
    column's own NOT NULL constraint. A field with no default is left as is:
    ``_row_errors`` is what turns a missing one of those into a report entry
    before it can reach the database at all.
    """
    values = {}
    for name in field_names:
        value = source.get(name)
        field = model_cls._meta.get_field(name)
        if value is None and field.has_default():
            continue
        values[name] = value
    return values


def inspect_document(document) -> dict:
    """
    Say what would happen without writing anything: what is missing in this
    project and what would be created.

    Nothing here trusts the shape of what it reads: every value comes from a file
    somebody picked in a browser, so a wrong type is an answer to give and not an
    exception to raise.
    """
    from flexport.models import Export, ExportTemplate, FieldExport, SheetExport, StyleExport

    report = {"errors": [], "warnings": [], "sheets": 0, "fields": 0}

    if not isinstance(document, dict) or document.get("flexport_format") != FORMAT_VERSION:
        report["errors"].append(_("Unknown document format."))
        return report

    payload = _named(document.get("export"))
    report["sheets"] = len(_entries(document.get("sheets")))
    report["fields"] = len(_entries(document.get("fields")))

    model = payload.get("model")
    if not isinstance(model, (list, tuple)) or len(model) < 2:
        report["errors"].append(_("The document does not say which model this export reads."))
        return report
    app_label, model_name = ("%s" % model[0], "%s" % model[1])
    if not ContentType.objects.filter(app_label=app_label, model=model_name).exists():
        report["errors"].append(
            _("The model %(model)s does not exist here.") % {"model": "%s.%s" % (app_label, model_name)}
        )

    report["errors"] += _row_errors(Export, payload, EXPORT_FIELDS)
    for entry in _entries(document.get("fields")):
        report["errors"] += _row_errors(FieldExport, entry, FIELD_FIELDS)
    for entry in _entries(document.get("sheets")):
        if entry.get("sheet_name"):
            # a missing order falls back to 1 when the row is written, so only
            # the type and the length of what is actually there matter here
            report["errors"] += _row_errors(SheetExport, entry, ("order", "sheet_name"), required=False)

    for name in filter(None, _named(payload.get("styles")).values()):
        if not StyleExport.objects.filter(name=name).exists():
            report["warnings"].append(_("Style not found, it will be left empty: %(name)s") % {"name": name})

    groups = payload.get("groups")
    for group in groups if isinstance(groups, list) else []:
        if not Group.objects.filter(name=group).exists():
            report["warnings"].append(_("Group not found, it will be left out: %(name)s") % {"name": group})

    template = payload.get("template")
    if template and not ExportTemplate.objects.filter(name=template).exists():
        report["warnings"].append(_("Template not found, it will be left empty: %(name)s") % {"name": template})

    return report


@transaction.atomic
def load_export(document: dict, replace: bool = False, skip_existing: bool = False) -> tuple["Export", dict]:
    """
    Build the export described by the document.

    Anything missing here is left empty and reported by ``inspect_document``: an
    import never fails because a style has a different name in this project.

    With ``skip_existing`` an export with the same name on the same model is left
    exactly as it is, and returned with ``report["skipped"]`` set: a project that
    ships its exports as initial data loads them at every deploy, and the ones
    already there may have been changed by whoever uses them.
    """
    from flexport.models import Export, ExportTemplate, FieldExport, SheetExport, StyleExport

    if replace and skip_existing:
        raise ValueError(_("Replace and skip existing exclude each other."))

    report = inspect_document(document)
    if report["errors"]:
        raise ValueError(" ".join(str(error) for error in report["errors"]))
    report["skipped"] = False

    payload = document["export"]
    app_label, model_name = payload["model"][:2]
    content_type = ContentType.objects.get(app_label=app_label, model=model_name)

    if skip_existing:
        existing = Export.objects.filter(action_name=payload["action_name"], model=content_type).order_by("pk").first()
        if existing is not None:
            report["skipped"] = True
            report["warnings"].append(
                _("The export %(name)s already exists on this model and was left untouched.")
                % {"name": payload["action_name"]}
            )
            return existing, report

    def style(name):
        return StyleExport.objects.filter(name=name).first() if name else None

    values = _prepared_values(Export, payload, EXPORT_FIELDS)
    values["model"] = content_type
    values["app_label"] = app_label
    values["template"] = ExportTemplate.objects.filter(name=payload.get("template")).first()
    values["style_field"] = style(_header_style_name(payload.get("styles")))
    values["style_column"] = style(_named(payload.get("styles")).get("column"))

    existing, existing_qs = None, None
    if replace:
        # order_by makes the pick deterministic (the oldest one) instead of
        # whatever order the database happens to return with none asked for
        existing_qs = Export.objects.filter(action_name=values["action_name"], model=content_type).order_by("pk")
        existing = existing_qs.first()
    if existing:
        duplicate_count = existing_qs.count()
        if duplicate_count > 1:
            # nothing here prevents two exports from sharing a name on the same
            # model, so the pick above is a guess: say so instead of staying quiet
            report["warnings"].append(
                _(
                    "%(count)d exports are named %(name)s on this model: the oldest one was replaced, "
                    "the other %(rest)d were left untouched."
                )
                % {"count": duplicate_count, "name": values["action_name"], "rest": duplicate_count - 1}
            )
        existing.fieldexport_set.all().delete()
        existing.sheetexport_set.all().delete()
        for key, value in values.items():
            setattr(existing, key, value)
        existing.save()
        export = existing
    else:
        export = Export.objects.create(**values)

    groups = payload.get("groups")
    export.groups.set(Group.objects.filter(name__in=groups if isinstance(groups, list) else []))
    excluded = [
        ContentType.objects.filter(app_label="%s" % item[0], model="%s" % item[1]).first()
        for item in payload.get("exclude_models") or []
        if isinstance(item, (list, tuple)) and len(item) >= 2
    ]
    export.exclude_models.set([item for item in excluded if item])

    sheets = {}
    for entry in _entries(document.get("sheets")):
        name = entry.get("sheet_name")
        if not name:
            continue
        sheets[name] = SheetExport.objects.create(export=export, order=entry.get("order") or 1, sheet_name=name)
    if not sheets:
        sheets["Sheet1"] = SheetExport.objects.create(export=export, order=1, sheet_name="Sheet1")

    default_sheet = list(sheets.values())[0]
    rows = []
    for entry in _entries(document.get("fields")):
        styles = _named(entry.get("styles"))
        rows.append(
            FieldExport(
                export=export,
                sheet=sheets.get(entry.get("sheet"), default_sheet),
                style_field=style(_header_style_name(styles)),
                style_column=style(styles.get("column")),
                **_prepared_values(FieldExport, entry, FIELD_FIELDS),
            )
        )
    FieldExport.objects.bulk_create(rows)
    return export, report


def inspect_documents(documents: list[dict]) -> dict:
    """The reports of every document of a file, read as one."""
    merged = {"errors": [], "warnings": [], "sheets": 0, "fields": 0}
    for document in documents:
        report = inspect_document(document)
        merged["errors"] += report["errors"]
        merged["warnings"] += report["warnings"]
        merged["sheets"] += report["sheets"]
        merged["fields"] += report["fields"]
    return merged


@transaction.atomic
def load_documents(documents: list[dict], replace: bool = False, skip_existing: bool = False) -> tuple[list, dict]:
    """
    Build every export a file describes.

    One transaction for the whole file: a document refused halfway would otherwise
    leave the ones before it written, and nobody knows which those were. The sheets
    and the columns count what was written; ``skipped`` counts the exports left as
    they were by ``skip_existing``.
    """
    exports = []
    merged = {"errors": [], "warnings": [], "sheets": 0, "fields": 0, "skipped": 0}
    for document in documents:
        export, report = load_export(document, replace=replace, skip_existing=skip_existing)
        exports.append(export)
        merged["warnings"] += report["warnings"]
        if report["skipped"]:
            merged["skipped"] += 1
            continue
        merged["sheets"] += report["sheets"]
        merged["fields"] += report["fields"]
    return exports, merged
