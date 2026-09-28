/*
 * Field picker for the export configuration inline.
 *
 * The admin never exposes a global jQuery, so everything runs inside
 * django.jQuery. The stored value lives in the hidden input and is never
 * replaced: the dropdown only writes into it.
 */
(function () {
    "use strict";

    var $ = (window.django && window.django.jQuery) || window.jQuery;
    if (!$ || !$.fn || !$.fn.select2) { return; }

    var SEPARATOR = "|";

    // the labels come from the template, which is always translated: a
    // javascript catalogue would depend on how the host project publishes it
    function translate(text) {
        var labels = window.flexportLabels || {};
        if (labels[text]) { return labels[text]; }
        return (typeof window.gettext === "function") ? window.gettext(text) : text;
    }

    function pairValue(model, field) {
        return (model || "") + SEPARATOR + (field || "");
    }

    function splitPair(value) {
        var parts = String(value || "").split(SEPARATOR);
        return {model: parts[0] || "", field: parts[1] || ""};
    }

    function rowOf(element) {
        var row = element.closest("tr, .grp-tr, .form-row, .grp-row");
        return row.length ? row : element.parent().parent();
    }

    function fieldInputOf(picker) {
        return rowOf(picker).find("[name$='-field']").not("[type='hidden']").first();
    }

    function csrfToken() {
        var input = document.querySelector("input[name='csrfmiddlewaretoken']");
        return input ? input.value : "";
    }

    function optionLabel(result) {
        var label = $("<span>").addClass("flexport-option");
        label.append($("<span>").addClass("flexport-option-path").text(result.path_label || ""));
        label.append(document.createTextNode(" / "));
        label.append($("<b>").text(result.field ? (result.field_label || result.field) : translate("every field")));
        var badge = $("<span>").addClass("flexport-badge");
        if (result.columns > 1) {
            badge.addClass("flexport-badge-multi").text(result.columns + " " + translate("columns"));
        } else if (result.field_kind) {
            badge.text(result.field_kind);
        }
        if (badge.text()) { label.append(badge); }
        return label;
    }

    function showNote(picker, result) {
        var note = picker.find(".flexport-picker-note");
        if (!result) {
            note.text("").removeClass("flexport-note-error");
            return;
        }
        if (result.ok === false) {
            note.text(result.error || "").addClass("flexport-note-error");
            return;
        }
        note.removeClass("flexport-note-error");
        if (result.columns > 1) {
            note.text(result.columns + " " + translate("columns") + (result.keys ? ": " + result.keys.join(", ") : ""));
        } else {
            note.text("");
        }
    }

    function applyHeaderRule(picker, result) {
        var headerInput = rowOf(picker).find("[name$='-field_header']");
        if (!headerInput.length) { return; }
        if (result && result.multi_column) {
            headerInput.val("").prop("readonly", true).attr("placeholder", translate("set by the model"));
        } else {
            headerInput.prop("readonly", false).removeAttr("placeholder");
        }
    }

    /*
     * An empty header is not an empty column: the extractor falls back on the
     * readable name of the field. That name is shown as the placeholder, in the
     * grey the browser gives it, so the header that would be written is on
     * screen without being written anywhere.
     */
    function showDefaultHeader(picker, result) {
        var headerInput = rowOf(picker).find("[name$='-field_header']");
        if (!headerInput.length || !result || result.multi_column) { return; }
        var suggested = result.field_label || "";
        if (suggested) {
            headerInput.attr("placeholder", suggested);
        } else {
            headerInput.removeAttr("placeholder");
        }
    }

    function bind(picker) {
        if (picker.data("flexportBound")) { return; }
        picker.data("flexportBound", true);

        var hidden = picker.find("input[type='hidden']");
        var select = picker.find(".flexport-picker-select");
        var searchUrl = picker.data("flexport-search-url");
        if (!searchUrl || !select.length) { return; }

        // the stored value is shown straight away, before any request goes out
        var currentModel = hidden.val() || "";
        var currentField = fieldInputOf(picker).val() || "";
        select.append(
            $("<option>")
                .attr("value", pairValue(currentModel, currentField))
                .prop("selected", true)
                .text(currentModel + (currentField ? " / " + currentField : ""))
        );

        select.select2({
            width: "100%",
            allowClear: false,
            placeholder: translate("search a field"),
            minimumInputLength: 0,
            ajax: {
                url: searchUrl,
                dataType: "json",
                delay: 250,
                data: function (params) {
                    return {q: params.term || "", limit: 30};
                },
                processResults: function (data) {
                    return {
                        results: (data.results || []).map(function (result) {
                            return {
                                id: pairValue(result.model, result.field),
                                text: result.label || result.model,
                                flexport: result
                            };
                        })
                    };
                },
                cache: true
            },
            templateResult: function (item) {
                return item.flexport ? optionLabel(item.flexport) : item.text;
            }
        });

        select.on("select2:select", function (event) {
            var chosen = splitPair(event.params.data.id);
            var result = event.params.data.flexport || {};
            hidden.val(chosen.model);
            var fieldInput = fieldInputOf(picker);
            fieldInput.val(chosen.field);
            // a native event, so that listeners outside jQuery hear it too
            if (fieldInput.length) {
                fieldInput[0].dispatchEvent(new Event("change", {bubbles: true}));
            }
            applyHeaderRule(picker, result);
            showDefaultHeader(picker, result);
            showNote(picker, result);
            picker.removeClass("flexport-unresolved");
        });
    }

    function bindAll(scope) {
        $(scope || document).find(".flexport-picker").each(function () {
            var picker = $(this);
            var name = picker.find("input[type='hidden']").attr("name") || "";
            if (name.indexOf("__prefix__") === -1) { bind(picker); }
        });
    }

    function resolveLabels(scope) {
        var pickers = $(scope || document).find(".flexport-picker");
        if (!pickers.length) { return; }
        var url = pickers.first().data("flexport-resolve-url");
        if (!url) { return; }

        var pairs = [];
        var targets = [];
        pickers.each(function () {
            var picker = $(this);
            var hidden = picker.find("input[type='hidden']");
            var name = hidden.attr("name") || "";
            if (!hidden.length || name.indexOf("__prefix__") !== -1) { return; }
            pairs.push({model: hidden.val() || "", field: fieldInputOf(picker).val() || ""});
            targets.push(picker);
        });
        if (!pairs.length) { return; }

        // one call for the whole page, instead of one per row
        $.ajax({
            url: url,
            type: "POST",
            dataType: "json",
            contentType: "application/json",
            headers: {"X-CSRFToken": csrfToken()},
            data: JSON.stringify({pairs: pairs}),
            global: false
        }).done(function (data) {
            (data.results || []).forEach(function (result, index) {
                var picker = targets[index];
                if (!picker) { return; }
                var option = picker.find(".flexport-picker-select option").first();
                var label = result.label || option.text();
                option.text(label);
                // select2 does not repaint the selection when the option text
                // changes, so the rendered label is written directly
                picker.find(".select2-selection__rendered").text(label).attr("title", label);
                if (result.ok === false) { picker.addClass("flexport-unresolved"); }
                showNote(picker, result);
                applyHeaderRule(picker, result);
                showDefaultHeader(picker, result);
            });
        });
    }

    $(function () {
        bindAll(document);
        resolveLabels(document);
        // both django.contrib.admin and grappelli emit this when a row is added
        document.addEventListener("formset:added", function (event) {
            bindAll(event.target);
        });
    });
})();
