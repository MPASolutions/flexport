{# The fields that only some file types read follow the file type: the document template for #}
{# the formats that render one, the csv settings for the csv. The values are never cleared: #}
{# a type chosen by mistake and put back would otherwise take them with it. #}
(function () {
    var chosen = $$("id_file_type");
    if (chosen === undefined) {
        return;
    }
    var rules = [
        {formats: {{ flexport_template_formats|default:"[]"|safe }}, fields: ["id_template"]},
        {formats: {{ flexport_csv_formats|default:"[]"|safe }}, fields: {{ flexport_csv_fields|default:"[]"|safe }}}
    ];

    function review() {
        var current = "" + (chosen.getValue() || "");
        for (var i = 0; i < rules.length; i++) {
            var wanted = rules[i].formats.indexOf(current) !== -1;
            for (var j = 0; j < rules[i].fields.length; j++) {
                var field = $$(rules[i].fields[j]);
                if (field === undefined) {
                    continue;
                }
                if (wanted) {
                    field.show();
                } else {
                    field.hide();
                }
            }
        }
    }

    chosen.attachEvent("onChange", review);
    review();
})();
