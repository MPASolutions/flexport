from django.contrib.auth import get_user_model
from django_dal.params import ContextParam, ContextParams


class TestContextParams(ContextParams):
    """Only the user: outside a request it stays None and django-dal neither filters nor checks permissions."""

    params = [
        ContextParam("user", get_user_model(), "Django User object"),
    ]
