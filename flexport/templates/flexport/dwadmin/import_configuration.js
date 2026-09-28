{% load i18n %}
{# Reading a configuration document. An uploader and a multipart post, because an action posts its #}
{# parameters as one json string and a file picked in the browser never survives that road. #}
{# No template literals: this response is minified on its way out, and jsmin does not know the backtick. #}

webix.ui([], $$('{{ webix_container_id }}'));

$$("{{ webix_container_id }}").addView({
    type: 'clean',
    rows: [
        {
            view: "toolbar",
            cols: [
                {view: "label", label: "{{_("Import a configuration")|escapejs}}"},
                {},
                {
                    view: "button", type: "icon", icon: "fas fa-arrow-left", autowidth: true,
                    label: "{{_("Back to the list")|escapejs}}",
                    click: function () {
                        load_js('{{ url_list|escapejs }}');
                    }
                }
            ]
        },
        {
            view: "form",
            id: "flexport_import_form",
            elements: [
                {
                    view: "uploader",
                    id: "flexport_import_uploader",
                    name: "document",
                    autosend: false,
                    multiple: false,
                    accept: "application/json",
                    label: "{{_("Choose the document")|escapejs}}",
                    link: "flexport_import_files"
                },
                {view: "list", id: "flexport_import_files", type: "uploader", autoheight: true, borderless: true},
                {
                    view: "checkbox",
                    id: "flexport_import_replace",
                    labelRight: "{{_("Reuse the export with the same name instead of adding one")|escapejs}}",
                    labelWidth: 0
                },
                {
                    cols: [
                        {
                            view: "button", value: "{{_("Try without writing")|escapejs}}",
                            click: function () {
                                flexport_import_send(true);
                            }
                        },
                        {
                            view: "button", css: "webix_primary", value: "{{_("Import")|escapejs}}",
                            click: function () {
                                flexport_import_send(false);
                            }
                        }
                    ]
                }
            ]
        },
        {
            view: "template",
            id: "flexport_import_report",
            autoheight: true,
            borderless: true,
            template: ""
        },
        {}
    ]
});

/** The file the uploader is holding, or nothing when nobody chose one. */
function flexport_import_file() {
    var files = $$("flexport_import_uploader").files.data;
    var chosen = null;
    files.each(function (item) {
        if (item !== undefined && item.file !== undefined) {
            chosen = item.file;
        }
    });
    return chosen;
}

/**
 * Send the document, either to be described or to be read for real.
 *
 * A dry run writes nothing and answers with what it would have changed, which is
 * the only way to see an import before living with it.
 */
function flexport_import_send(dry_run) {
    var file = flexport_import_file();
    if (file === null) {
        webix.message({type: "error", text: "{{_("Choose a file first.")|escapejs}}"});
        return;
    }
    var payload = new FormData();
    payload.append("document", file, file.name);
    payload.append("csrfmiddlewaretoken", getCookie('csrftoken'));
    if (dry_run) {
        payload.append("dry_run", "1");
    }
    if ($$("flexport_import_replace").getValue()) {
        payload.append("replace", "1");
    }

    $.ajax({
        url: '{{ url_import|escapejs }}',
        type: 'POST',
        data: payload,
        processData: false,
        contentType: false,
        success: function (data) {
            flexport_import_done(data);
        },
        error: function (xhr) {
            var errors = (xhr.responseJSON || {}).errors || ["{{_("The document could not be read.")|escapejs}}"];
            $$("flexport_import_report").setHTML(flexport_import_list("{{_("Refused")|escapejs}}", errors));
        }
    });
}

/** What came back: a description of the changes, or the export that is now ready. */
function flexport_import_done(data) {
    if (data.redirect_url !== undefined) {
        if (data.warnings !== undefined && data.warnings.length > 0) {
            webix.message({type: "debug", text: flexport_import_escaped(data.warnings).join("<br>"), expire: 8000});
        }
        webix.message({text: webix.template.escape(data.message)});
        load_js(data.redirect_url);
        return;
    }
    var report = data.report || {};
    var html = "";
    if ((report.errors || []).length > 0) {
        html += flexport_import_list("{{_("Refused")|escapejs}}", report.errors);
    }
    if ((report.warnings || []).length > 0) {
        html += flexport_import_list("{{_("Warnings")|escapejs}}", report.warnings);
    }
    html += "<p>" + "{{_("Sheets")|escapejs}}: " + (report.sheets || 0) +
        " &middot; " + "{{_("Columns")|escapejs}}: " + (report.fields || 0) + "</p>";
    $$("flexport_import_report").setHTML(html);
}

/**
 * The same messages, safe to write as html.
 *
 * Every one of them carries a name read out of the uploaded document, and both
 * webix.message and setHTML write their argument as html.
 */
function flexport_import_escaped(messages) {
    var escaped = [];
    for (var i = 0; i < messages.length; i++) {
        escaped.push(webix.template.escape(messages[i]));
    }
    return escaped;
}

/** A titled list of messages, escaped: these come from a file somebody handed over. */
function flexport_import_list(title, messages) {
    var html = "<p><strong>" + title + "</strong></p><ul>";
    var escaped = flexport_import_escaped(messages);
    for (var i = 0; i < escaped.length; i++) {
        html += "<li>" + escaped[i] + "</li>";
    }
    return html + "</ul>";
}
