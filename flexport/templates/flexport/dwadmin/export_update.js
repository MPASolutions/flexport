{% extends "django_webix/generic/update.js" %}
{% load i18n %}

{% block extrajs_post %}
{{ block.super }}

{% include "flexport/dwadmin/include/inline_rows_calls.js" %}

{# The preview opens in a tab of its own: it is a bare page of the rows this export would write, #}
{# and leaving the form behind would lose whatever is being configured right now. It sits next to #}
{# the reload, which is the other thing on the page that leads away from what is on screen. #}
{% if flexport_url_preview %}
(function () {
    var nav = $$('main_toolbar_navigation');
    if (nav === undefined) {
        return;
    }
    var children = nav.getChildViews();
    var position = children.length;
    for (var i = 0; i < children.length; i++) {
        var label = children[i].config !== undefined ? "" + (children[i].config.label || "") : "";
        if (label.indexOf("fa-undo") !== -1) {
            position = i;
            break;
        }
    }
    nav.addView({
        view: "tootipButton",
        type: "base",
        align: "left",
        autowidth: true,
        label: '<span class="webix_icon fas fa-table"></span> {{_("Preview")|escapejs}}',
        click: function () {
            window.open('{{ flexport_url_preview|escapejs }}', '_blank');
        }
    }, position);
})();
{% endif %}

{# The document template is read by these file types and by no other, so it is asked for #}
{# where it is read. The value is never cleared: a type chosen by mistake and put back #}
{# would otherwise take the template with it. #}
(function () {
    var chosen = $$("id_file_type");
    var template = $$("id_template");
    if (chosen === undefined || template === undefined) {
        return;
    }
    var reads_a_template = {{ flexport_template_formats|safe }};

    function review() {
        if (reads_a_template.indexOf("" + (chosen.getValue() || "")) !== -1) {
            template.show();
        } else {
            template.hide();
        }
    }

    chosen.attachEvent("onChange", review);
    review();
})();

{# Every column is a path that starts from the model, so another model leaves them pointing nowhere. #}
{# The box that allows it stays out of sight until the choice on screen differs from the saved one. #}
(function () {
    var model_field = $$("id_model");
    var confirm_field = $$("id_confirm_model_change");
    if (model_field === undefined || confirm_field === undefined) {
        return;
    }
    var saved = "{{ flexport_saved_model|escapejs }}";

    function review() {
        var current = "" + (model_field.getValue() || "");
        if (current !== "" && current !== saved) {
            confirm_field.show();
        } else {
            confirm_field.setValue(0);
            confirm_field.hide();
        }
    }

    model_field.attachEvent("onChange", review);
    review();
})();

{# An empty heading is not an empty column: the extractor falls back on the readable name of #}
{# the field. The server shows that name as the placeholder of a saved row, and this keeps it #}
{# true while somebody is choosing, on rows that were only just added as well. #}
var flexport_note = {{ flexport_column_note|safe }};

{# The icon a row shows next to its path. Same three cases the server draws it from, #}
{# with the wording and the colours handed over rather than written again here. #}
function flexport_column_icon(item) {
    if (item === null || item === undefined) {
        return "";
    }
    var text = "";
    var icon = flexport_note.icon_kind;
    var colour = flexport_note.colour;
    if (item.error) {
        text = "" + item.error;
        icon = flexport_note.icon_alarm;
        colour = flexport_note.alarm;
    } else if ((item.columns || 1) > 1) {
        text = flexport_note.columns.replace("%(count)d", item.columns);
        icon = flexport_note.icon_multi;
    } else if (item.kind && item.kind !== flexport_note.concrete) {
        text = "" + item.kind;
    }
    if (!text) {
        return "";
    }
    return '<span class="webix_icon ' + icon + '" style="color:' + colour + ';" title="' +
        text.split('"').join("&quot;") + '"></span>';
}

function flexport_follow_field_choice(selector) {
    var chooser = $$("id_" + selector + "-model");
    var heading = $$("id_" + selector + "-field_header");
    if (chooser === undefined || heading === undefined) {
        return;
    }
    var separator = "{{ flexport_pair_separator|escapejs }}";

    chooser.attachEvent("onChange", function () {
        var chosen = "" + (chooser.getValue() || "");
        var halves = chosen.split(separator);
        var attribute = halves.length > 1 ? halves[1] : "";
        var shown = chooser.getText !== undefined ? "" + (chooser.getText() || "") : "";
        var pieces = shown.split(" / ");
        {# No attribute means every field of the model, and there the heading is refused outright. #}
        heading.define("placeholder", attribute ? pieces[pieces.length - 1] : "");
        heading.refresh();

        {# What the search said about this very choice is already in the list of the #}
        {# suggest, so the row can say it without asking the server a second time. #}
        var note = $$(selector + "-column-note");
        if (note === undefined || note.setHTML === undefined) {
            return;
        }
        var popup = chooser.getPopup !== undefined ? chooser.getPopup() : null;
        var list = popup !== null && popup.getList !== undefined ? popup.getList() : null;
        var item = list !== null && list.exists(chosen) ? list.getItem(chosen) : null;
        note.setHTML(flexport_column_icon(item));
    });
}

{% for inline in inlines %}
{# Called once per row, the ones added later included: the name is the one tabular.js looks for. #}
function trigger_{{ inline.prefix|safe }}(selector) {
    flexport_follow_field_choice(selector);
}
{% endfor %}
{% endblock %}
