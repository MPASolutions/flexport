import types
from copy import copy

from django.contrib.contenttypes.models import ContentType


def get_related_models(Model, exclude_models):
    """
    Creating a list of attributes that allow you to reach another model from the input model
    """
    related_models = []
    # direct fields
    for field in Model._meta.get_fields():
        if "get_internal_type" in dir(field) and field.get_internal_type() in [
            "ForeignKey",
            "OneToOneField",
            "ManyToManyField",
        ]:
            if ContentType.objects.get_for_model(field.related_model) not in exclude_models:
                _value = field.related_model, field.name
                related_models.append(_value)
    return related_models


def get_related_models_recursive(FirstModel, depth, exclude_models):  # do not cycle on the initial model
    """
    Create arrays to reach all models related to the main one,
    also traversing other models
    """
    # create the starting base array
    array_links = [[(FirstModel, None)]] + [
        [(FirstModel, None), item] for item in get_related_models(FirstModel, exclude_models)
    ]
    # loop over the base and continue to add fingers until I reach patterns that are not in the array and
    # have no connections to other patterns outside the array
    pointer = 0
    while pointer < len(array_links):
        # take the latest model reached
        LastModel, field = array_links[pointer][len(array_links[pointer]) - 1]
        # extract all links to other models
        for item in get_related_models(LastModel, exclude_models):
            # if the other models are not in the array I append them creating a new array
            item_model, item_field = item
            if (
                item_model not in [model for (model, field) in array_links[pointer]]
                and len(array_links[pointer]) < depth
            ):
                app_array_links = array_links[pointer][:]  # have to copy it otherwise use the pointer
                app_array_links.append(item)
                array_links.append(app_array_links)
        pointer += 1
    return array_links


def get_model_elements(Model, verbose=False):
    """
    Extracts all attributes of a model that directly contain values: fields and properties
    (so it does not return links to other models or functions)
    """
    if Model is None:
        return []
    else:
        if verbose:
            fields = [
                field.verbose_name
                for field in Model._meta.get_fields()
                if "get_internal_type" in dir(field)
                and field.get_internal_type() not in ["ForeignKey", "OneToOneField", "ManyToManyField"]
                and not hasattr(field, "upload_to")
            ]  # INFO: link and uploaded files excluded
        else:
            fields = [
                field.name
                for field in Model._meta.get_fields()
                if "get_internal_type" in dir(field)
                and field.get_internal_type() not in ["ForeignKey", "OneToOneField", "ManyToManyField"]
                and not hasattr(field, "upload_to")
            ]  # INFO: link excluded
        # INFO: the properties are very particular and it is better to use a try catch -> even if it is not the best
        properties = []
        for prop in dir(Model):
            if prop not in [i.name for i in Model._meta.get_fields()]:
                if type(getattr(Model, prop)) == property or (
                    type(getattr(Model, prop)) == types.FunctionType
                    and prop.startswith("get_")
                    and prop.endswith("_display")
                ):
                    properties.append(prop)
        # virtual fields
        virtualfields = []
        if hasattr(Model, "_mpameta"):
            if hasattr(Model._mpameta, "virtual_fields"):
                if verbose:
                    virtualfields = [field.verbose_name for field in Model._mpameta.virtual_fields]
                else:
                    virtualfields = [field.name for field in Model._mpameta.virtual_fields]
                virtualfields.sort()
        fields.sort()
        properties.sort()
        return fields + properties + virtualfields


def get_model_elements_values(Model, istance):
    """
    Extracts all attribute values of a model that directly contain the values: fields and properties
    """
    OUTPUT = []
    for attr in get_model_elements(Model):
        if istance is not None:
            item = getattr(istance, attr)
            try:
                choices = istance._meta.get_field(attr)[0].choices
                if choices and item is not None:
                    item = dict(choices)[item]
            except Exception:  # there is properties problem
                pass
        else:
            item = ""
        OUTPUT += [item]
    return OUTPUT


def get_all_available_elements(Model, depth, exclude_models):
    """
    Merges the list of models linked to the input model with all the available attributes of the resulting models.
    """
    # I take the direct attributes of the entry model fields + properties
    fields = [[(Model, field)] for field in get_model_elements(Model)]
    # get model list
    related = get_related_models_recursive(Model, depth, exclude_models)
    pointer = 0
    while pointer < len(related):
        app_array_links = copy(related[pointer])
        rel_model, rel_field = app_array_links[len(app_array_links) - 1]  # take the last
        for field in get_model_elements(rel_model):  # look for the related attributes
            app_array_links = copy(related[pointer])
            app_array_links += [(None, field)]
        related[pointer] = app_array_links
        pointer += 1
    return fields + related


def print_all_available_elements(Model, depth):
    """
    Utility for displaying the output of the info extraction module
    to all models related to the main one
    """
    for array in get_all_available_elements(Model, depth, exclude_models=[]):
        out = Model._meta.model_name
        for model, field in array:
            out += "." + field
        print(out)
