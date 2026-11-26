"""
The flexport models under django-dal, as they run in the projects.

Where base is installed the models are MpaModel and their default manager is a
DAL manager: ExportForm builds the querysets of its relations at import time,
outside any request, and that must work with the context params a project
declares.
"""

import pytest

pytest.importorskip("mpadjango", reason="the flexport models are DAL models only where base is installed")

from django_dal.managers import DALManager  # noqa: E402
from django_dal.params import cxpr  # noqa: E402

from flexport.forms import ExportForm  # noqa: E402
from flexport.models import ExportTemplate  # noqa: E402


def test_the_models_use_the_dal_manager():
    assert isinstance(ExportTemplate._default_manager, DALManager)


@pytest.mark.django_db
def test_the_export_form_reads_its_relations_without_a_user():
    template = ExportTemplate.objects.create(name="Base", template="base.html")

    assert cxpr.user is None
    assert list(ExportForm().fields["template"].queryset) == [template]
