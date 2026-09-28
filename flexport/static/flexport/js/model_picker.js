/*
 * The model an export starts from, searched instead of enumerated.
 *
 * A project has hundreds of content types, and the plain dropdown wrote every
 * one of them into the page. The application is not asked any more: it is the
 * one of the chosen model, and the form writes it on the export.
 *
 * Changing the model is not a small edit: every column of the export is a path
 * that starts from it. The note under the box says so as soon as the choice
 * differs from the one that was saved.
 */
(function ($) {
    "use strict";
    if (!$) { return; }

    function translate(text) {
        var labels = window.flexportLabels || {};
        if (labels[text]) { return labels[text]; }
        return (typeof window.gettext === "function") ? window.gettext(text) : text;
    }

    function optionLabel(result) {
        var label = $("<span>").addClass("flexport-option");
        label.append($("<span>").addClass("flexport-option-path").text(result.app_label || ""));
        label.append(document.createTextNode(" / "));
        label.append($("<b>").text(result.label || result.model || ""));
        if (result.missing) {
            label.append($("<span>").addClass("flexport-badge").text(translate("no longer in the code")));
        }
        return label;
    }

    /* the box that lets the change through is only asked for when it is needed */
    function confirmRow() {
        var input = document.getElementById("id_confirm_model_change");
        return input && input.closest ? input.closest(".grp-row, .form-row") : null;
    }

    function warn(box, select, saved) {
        var note = box.find(".flexport-model-note");
        if (!note.length) {
            note = $("<div>").addClass("flexport-model-note");
            box.append(note);
        }
        var changed = !!saved && String(select.val() || "") !== String(saved);
        note.text(changed ? translate("Every column of this export is a path that starts from the model: changing it leaves those columns pointing nowhere.") : "");
        note.toggleClass("flexport-note-error", changed);

        var row = confirmRow();
        if (row) {
            row.classList.toggle("flexport-hidden-row", !changed);
            row.style.display = changed ? "" : "none";
        }
    }

    function bind(box) {
        if (box.data("flexportBound")) { return; }
        box.data("flexportBound", true);

        var select = box.find(".flexport-model-select");
        var searchUrl = box.data("flexport-search-url");
        if (!searchUrl || !select.length) { return; }
        var saved = box.attr("data-flexport-saved") || "";

        select.select2({
            width: "100%",
            allowClear: false,
            placeholder: translate("search a model"),
            minimumInputLength: 0,
            templateResult: optionLabel,
            ajax: {
                url: searchUrl,
                dataType: "json",
                delay: 200,
                data: function (params) {
                    return {q: params.term || ""};
                },
                processResults: function (data) {
                    return {
                        results: ((data && data.results) || []).map(function (item) {
                            return {
                                id: item.id,
                                text: item.app_label + " / " + (item.label || item.model),
                                app_label: item.app_label,
                                model: item.model,
                                label: item.label,
                                missing: item.missing
                            };
                        })
                    };
                }
            }
        });

        select.on("change", function () { warn(box, select, saved); });
        warn(box, select, saved);
    }

    $(function () {
        $(".flexport-model-picker").each(function () { bind($(this)); });
    });
})(window.django && window.django.jQuery ? window.django.jQuery : window.jQuery);
