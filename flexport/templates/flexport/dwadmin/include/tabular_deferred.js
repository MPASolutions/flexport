{% extends "django_webix/include/edit_inline/tabular.js" %}

{# A form builds its inlines before form_utils.js declares the variables these calls #}
{# write into: a function is hoisted with its body, a var is not, so the call lands on #}
{# undefined and everything after it, the toolbar included, never runs. The block stays #}
{# empty here and the calls are made again from include/inline_rows_calls.js. #}
{% block inline_rows_behaviour %}{% endblock %}
