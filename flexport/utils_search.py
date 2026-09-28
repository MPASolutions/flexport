"""
Field discovery for the configuration screens.

The historical helpers in ``utils_configure`` enumerate every path of the model
graph up to the configured depth, which costs seconds and produces thousands of
entries. Here the graph is walked lazily instead: a breadth first visit that is
pruned by a search term and bounded by two independent budgets.

Nothing in this module writes to the database and nothing depends on the host
project, so it can be exercised on plain model classes.
"""

import functools
import types
import unicodedata
from collections import Counter

from django.db.models.fields.files import FileField
from django.utils.text import capfirst
from django.utils.translation import gettext as _

ROOT_PATH = "None"

# leaf kinds
KIND_CONCRETE = "concrete"
KIND_PROPERTY = "property"
KIND_VIRTUAL = "virtual"
KIND_DISPLAY = "display"

RELATION_TYPES = ("ForeignKey", "OneToOneField", "ManyToManyField")


# ###################################### HELPERS ######################################


def normalize(text) -> str:
    """Lowercase and strip the accents, so a search on "varieta" finds "Varietà"."""
    if text is None:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _verbose(field, fallback: str) -> str:
    verbose = getattr(field, "verbose_name", None)
    if not verbose:
        return fallback.replace("_", " ").strip()
    return capfirst(str(verbose).strip())


def _keys_of(model: type, name: str):
    """
    Read the ``<name>_keys`` convention that turns one attribute into several
    columns. The class attribute is preferred, an instance is only built as a
    fallback and never allowed to raise.
    """
    keys = getattr(model, name + "_keys", None)
    if isinstance(keys, (list, tuple)):
        return list(keys)
    try:
        keys = getattr(model(), name + "_keys", None)
    except Exception:
        return None
    return list(keys) if isinstance(keys, (list, tuple)) else None


# ####################################### LEAVES #######################################


@functools.lru_cache(maxsize=512)
def get_model_leaves(model: type) -> tuple[dict, ...]:
    """
    Every attribute of a model that carries a value: concrete fields, properties,
    ``get_FOO_display`` helpers and mpadjango virtual fields.

    Model classes never change at runtime, so the result is cached for good.
    """
    if model is None:
        return ()

    leaves = []
    field_names = set()

    for field in model._meta.get_fields():
        if not hasattr(field, "get_internal_type"):
            continue
        if field.get_internal_type() in RELATION_TYPES:
            continue
        if isinstance(field, FileField) or hasattr(field, "upload_to"):
            continue
        field_names.add(field.name)
        leaves.append(
            {
                "name": field.name,
                "label": _verbose(field, field.name),
                "kind": KIND_CONCRETE,
                "keys": None,
                "columns": 1,
            }
        )

    for name in dir(model):
        if name in field_names or name.startswith("_"):
            continue
        try:
            attribute = getattr(model, name)
        except Exception:  # a descriptor may refuse class level access
            continue
        is_property = isinstance(attribute, property)
        is_display = (
            isinstance(attribute, types.FunctionType) and name.startswith("get_") and name.endswith("_display")
        )
        if not (is_property or is_display):
            continue
        keys = _keys_of(model, name)
        leaves.append(
            {
                "name": name,
                "label": capfirst(name.replace("_", " ").strip()),
                "kind": KIND_PROPERTY if is_property else KIND_DISPLAY,
                "keys": keys,
                "columns": len(keys) if keys else 1,
            }
        )

    virtual_meta = getattr(model, "_mpameta", None)
    for field in getattr(virtual_meta, "virtual_fields", []) or []:
        keys = _keys_of(model, field.name)
        leaves.append(
            {
                "name": field.name,
                "label": _verbose(field, field.name),
                "kind": KIND_VIRTUAL,
                "keys": keys,
                "columns": len(keys) if keys else 1,
            }
        )

    leaves.sort(key=lambda leaf: (leaf["kind"] != KIND_CONCRETE, normalize(leaf["label"])))
    return tuple(leaves)


@functools.lru_cache(maxsize=512)
def count_concrete_fields(model: type) -> int:
    """How many columns an "every field" row produces on this model."""
    return 0 if model is None else len(model._meta.fields)


# ###################################### RELATIONS ######################################


@functools.lru_cache(maxsize=512)
def get_model_relations(model: type) -> tuple[dict, ...]:
    """
    Every relation that can be walked from this model.

    ``name`` is the segment accepted by ``Options.get_field``, which for a reverse
    relation is the related query name and not the accessor. The extractor calls
    ``get_field`` on each segment, so anything else would not resolve.
    """
    if model is None:
        return ()

    relations = []
    for field in model._meta.get_fields():
        if not hasattr(field, "get_internal_type"):
            continue
        if field.get_internal_type() not in RELATION_TYPES:
            continue
        related = field.related_model
        if related is None:
            continue
        is_reverse = hasattr(field, "get_accessor_name")
        if is_reverse:
            label = capfirst(str(related._meta.verbose_name_plural).strip())
        else:
            label = _verbose(field, field.name)
        relations.append(
            {
                "name": field.name,
                "label": label,
                "model": related,
                "reverse": is_reverse,
                "model_label": "%s.%s" % (related._meta.app_label, related._meta.model_name),
            }
        )

    # two relations of the same model can carry the same verbose name, and then
    # two rows of the menu read exactly alike: the segment tells them apart
    seen = Counter(relation["label"] for relation in relations)
    for relation in relations:
        if seen[relation["label"]] > 1:
            relation["label"] = "%s (%s)" % (relation["label"], relation["name"])

    relations.sort(key=lambda relation: normalize(relation["label"]))
    return tuple(relations)


# ####################################### SEARCH #######################################


def _leaf_result(path: str, path_label: str, depth: int, leaf: dict) -> dict:
    return {
        "type": "leaf",
        "model": path,
        "field": leaf["name"],
        "path_label": path_label,
        "field_label": leaf["label"],
        "field_kind": leaf["kind"],
        "multi_column": bool(leaf["keys"]),
        "keys": leaf["keys"],
        "columns": leaf["columns"],
        "depth": depth,
        "suggested_header": "" if leaf["keys"] else leaf["label"],
        "label": "%s / %s" % (path_label, leaf["label"]) if path_label else leaf["label"],
    }


def _relation_result(path: str, path_label: str, depth: int, model: type) -> dict:
    columns = count_concrete_fields(model)
    return {
        "type": "relation",
        "model": path,
        "field": "",
        "path_label": path_label,
        "field_label": "",
        "field_kind": None,
        "multi_column": columns > 1,
        "keys": None,
        "columns": columns,
        "depth": depth,
        "suggested_header": "",
        "label": "%s / %s" % (path_label, _("every field")),
    }


def search_fields(
    base_model: type,
    term: str = "",
    depth: int = 3,
    exclude_labels: frozenset = frozenset(),
    limit: int = 50,
    node_budget: int = 2000,
    max_repeat: int = 2,
    include_relations: bool = True,
    include_leaves: bool = True,
) -> dict:
    """
    Walk the model graph looking for ``term`` and return at most ``limit`` hits.

    Shallow paths come first, so the closest useful match is always on top. The
    visit stops on two independent budgets and says so instead of pretending the
    answer is complete.

    ``max_repeat`` allows a segment to appear more than once on a path, which is
    what makes a self referencing chain such as prev_year.prev_year reachable.
    """
    if base_model is None:
        return {"count": 0, "truncated": False, "budget_exhausted": False, "results": []}

    needle = normalize(term).strip()
    results = []
    visited_nodes = 0
    budget_exhausted = False
    truncated = False

    # queue entries: (path, path_label, model, depth, segment counter)
    queue = [(ROOT_PATH, capfirst(str(base_model._meta.verbose_name).strip()), base_model, 0, {})]

    while queue:
        path, path_label, model, node_depth, counter = queue.pop(0)
        visited_nodes += 1
        if visited_nodes > node_budget:
            budget_exhausted = True
            break

        # a term that matches the path itself surfaces everything under it, so
        # searching for a relation name lists its fields
        path_matches = bool(needle) and needle in normalize(path_label)

        # "every field of this model" comes first, before the fields of the very
        # same model: put after them it was cut off by the limit and never seen,
        # and it was missing altogether on the model the search starts from.
        if include_relations and (not needle or path_matches):
            if len(results) >= limit:
                truncated = True
            else:
                results.append(_relation_result(path, path_label, node_depth, model))

        if include_leaves:
            for leaf in get_model_leaves(model):
                if needle and not path_matches and needle not in normalize(leaf["label"] + " " + leaf["name"]):
                    continue
                if len(results) >= limit:
                    truncated = True
                    break
                results.append(_leaf_result(path, path_label, node_depth, leaf))

        if truncated:
            break

        if node_depth >= depth - 1:
            continue

        for relation in get_model_relations(model):
            if relation["model_label"] in exclude_labels:
                continue
            if counter.get(relation["name"], 0) >= max_repeat:
                continue
            child_counter = dict(counter)
            child_counter[relation["name"]] = child_counter.get(relation["name"], 0) + 1
            queue.append(
                (
                    "%s.%s" % (path, relation["name"]),
                    "%s / %s" % (path_label, relation["label"]),
                    relation["model"],
                    node_depth + 1,
                    child_counter,
                )
            )

    return {
        "count": len(results),
        "truncated": truncated or len(results) >= limit,
        "budget_exhausted": budget_exhausted,
        "results": results[:limit],
    }


def resolve_path(base_model: type, path: str, field: str = "") -> dict:
    """
    Describe one configured (path, field) pair: readable label, number of columns
    it produces and, when it cannot be resolved, the reason.
    """
    model = base_model
    labels = []
    if base_model is not None:
        labels.append(capfirst(str(base_model._meta.verbose_name).strip()))

    for segment in (path or ROOT_PATH).split("."):
        if segment in ("", ROOT_PATH):
            continue
        try:
            related = model._meta.get_field(segment)
        except Exception:
            return {
                "model": path,
                "field": field,
                "ok": False,
                "error": _("unknown relation: %(name)s") % {"name": segment},
                "label": path,
                "columns": 0,
            }
        model = related.related_model
        labels.append(
            _verbose(related, segment)
            if not hasattr(related, "get_accessor_name")
            else capfirst(str(model._meta.verbose_name_plural).strip())
        )

    if not field:
        return {
            "model": path,
            "field": "",
            "ok": True,
            "error": None,
            "label": "%s / %s" % (" / ".join(labels), _("every field")),
            "columns": count_concrete_fields(model),
            "multi_column": True,
        }

    for leaf in get_model_leaves(model):
        if leaf["name"] == field:
            return {
                "model": path,
                "field": field,
                "ok": True,
                "error": None,
                "label": "%s / %s" % (" / ".join(labels), leaf["label"]),
                # the header the extractor would write on its own, so the screen
                # can show it in place instead of making it up
                "field_label": leaf["label"],
                # what the search puts in the identifier of an option: without it
                # the value already saved would not match the option that carries it
                "field_kind": leaf["kind"],
                "columns": leaf["columns"],
                "multi_column": bool(leaf["keys"]),
                "keys": leaf["keys"],
            }

    return {
        "model": path,
        "field": field,
        "ok": False,
        "error": _("unknown attribute: %(name)s") % {"name": field},
        "label": "%s / %s" % (" / ".join(labels), field),
        "columns": 0,
    }


def model_at_path(base_model: type, path: str):
    """Follow a dotted path and return (model, labels) or (None, error)."""
    model = base_model
    labels = []
    if base_model is not None:
        labels.append(capfirst(str(base_model._meta.verbose_name).strip()))
    for segment in (path or ROOT_PATH).split("."):
        if segment in ("", ROOT_PATH):
            continue
        try:
            related = model._meta.get_field(segment)
        except Exception:
            return None, _("unknown relation: %(name)s") % {"name": segment}
        if related.related_model is None:
            return None, "not a relation: %s" % segment
        if hasattr(related, "get_accessor_name"):
            labels.append(capfirst(str(related.related_model._meta.verbose_name_plural).strip()))
        else:
            labels.append(_verbose(related, segment))
        model = related.related_model
    return model, " / ".join(labels)


def search_from_path(base_model: type, path: str = ROOT_PATH, term: str = "", **kwargs) -> dict:
    """
    Same as ``search_fields`` but rooted on an already chosen path.

    The paths that come back are absolute, so they can be stored as they are.
    """
    model, labels = model_at_path(base_model, path)
    if model is None:
        return {"count": 0, "truncated": False, "budget_exhausted": False, "results": [], "error": labels}

    response = search_fields(model, term=term, **kwargs)
    prefix = (path or ROOT_PATH).rstrip(".")
    for result in response["results"]:
        result["model"] = prefix + result["model"][len(ROOT_PATH) :]
        # the readable path is rebuilt from the absolute one, always in step with it

        _model, label = model_at_path(base_model, result["model"])
        result["path_label"] = label if _model is not None else result["model"]
        result["label"] = (
            "%s / %s" % (result["path_label"], result["field_label"]) if result["field"] else result["path_label"]
        )
    response["path"] = prefix
    response["path_label"] = labels
    return response
