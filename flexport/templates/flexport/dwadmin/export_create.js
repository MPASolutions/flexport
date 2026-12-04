{% extends "django_webix/generic/create.js" %}

{% block extrajs_post %}
{{ block.super }}

{% include "flexport/dwadmin/include/inline_rows_calls.js" %}

{% include "flexport/dwadmin/include/file_type_fields.js" %}
{% endblock %}
