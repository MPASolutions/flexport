{# What a tabular row can do beyond holding fields: be dragged into place, hide part of #}
{# itself behind a button, and be paged. Same calls tabular.js would make, asked for here #}
{# because by now django_webix/include/form_utils.js has declared what they write into. #}
{% if inlines %}
var flexport_row_behaviour = [
{% for inline in inlines %}
    {
        cell: "{{ inline.get_container_id|escapejs }}",
        layout: "{{ inline.prefix|escapejs }}-form",
        label: "{{ inline.prefix|escapejs }}-pager-label",
        sortable: "{{ inline.sortable_field|default_if_none:""|escapejs }}",
        {# Registered now, searched when a save is refused: while the page is being built #}
        {# nothing has been validated yet, so there is no row to bring into view. #}
        registers: {% if inline.panel_fields or inline.rows_per_page %}true{% else %}false{% endif %},
        per_page: {{ inline.rows_per_page|default:0 }}
    }{% if not forloop.last %},{% endif %}
{% endfor %}
];

function flexport_wire_rows(entry) {
    if ($$(entry.layout) === undefined) {
        return;
    }
    if (entry.sortable) {
        dw_make_sortable(entry.layout, entry.sortable, 10);
    }
    if (entry.registers) {
        dw_register_inline_rows(entry.layout, entry.per_page, entry.label);
    }
    if (entry.per_page) {
        dw_paginate_inline(entry.layout, entry.per_page, entry.label);
    }
}

(function () {
    flexport_row_behaviour.forEach(flexport_wire_rows);

    {# An inline sitting in a tab is drawn when its tab is first shown, and the nodes the #}
    {# drag was bound to are not the ones that end up on screen: the handles would look #}
    {# right and lift nothing. Binding again once the tab is open is what makes them work. #}
    var tabbar = $$("{{ form.webix_id|escapejs }}-inlines-tabbar");
    if (tabbar === undefined) {
        return;
    }
    var wired = {};
    tabbar.attachEvent("onChange", function (shown) {
        var cell = "" + (shown || "");
        if (wired[cell]) {
            return;
        }
        flexport_row_behaviour.forEach(function (entry) {
            if (entry.cell === cell) {
                wired[cell] = true;
                flexport_wire_rows(entry);
            }
        });
    });
})();
{% endif %}
