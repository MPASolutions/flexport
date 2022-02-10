# -*- coding: utf-8 -*-

# django core import
from django.contrib import admin
from django.contrib.contenttypes.models import ContentType
from functools import wraps

# custom import
from flexport.models import Export
from flexport.views import create_extraction


def export_actions_for_model(model, request):
    model_ct = ContentType.objects.get(model=model._meta.model_name, app_label=model._meta.app_label)
    actions = []

    def action_builder(EXP):
        action = lambda modeladmin, request, qs: create_extraction(request, EXP.id, qs)
        action.__name__ = 'EXP_action_%s' % EXP.id  # verificare se è corretto
        action.short_description = EXP.action_name
        return action

    for _EXP in Export.objects.filter(model=model_ct, active=True):
        if _EXP.is_enabled(request):
            actions.append(action_builder(_EXP))

    return actions


def patch_admin_site_actions():
    def wrapper(m, func):
        @wraps(func)
        def wrapped(request, *args, **kwargs):
            actions = func(request, *args, **kwargs)
            for action in export_actions_for_model(m, request):
                actions.update({action.__name__: (action, action.__name__, action.short_description)})
            return actions

        wrapped._already_wrapped = True
        return wrapped

    # admin.autodiscover() #make sure that all admin models are registered

    for m, a in admin.site._registry.items():
        if not getattr(a.get_actions, '_already_wrapped', False):  # do not wrap the same function twice
            a.get_actions = wrapper(m, a.get_actions)
