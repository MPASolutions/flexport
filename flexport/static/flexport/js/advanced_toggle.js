/*
 * Two ways of reading the same page.
 *
 * Most exports need a name, a model, the sheets and the columns. The rest is
 * chosen once and then never touched again, and it fills the screen in the
 * meantime. The page opens on the short way, and the whole of it is one click
 * away.
 *
 * Nothing is remembered: the switch starts off on every visit. Nothing is
 * written or cleared either, so saving from the short way leaves every hidden
 * value exactly as it was.
 */
(function () {
    "use strict";

    var FIELDS = ["file_type", "description", "depth", "exclude_models"];
    var GROUP = ".flexport-advanced-group";
    var HIDDEN = "flexport-lite-hidden";
    // the document template is only read for these two, and it is required there
    var TEMPLATE_FORMATS = ["pdf", "html"];
    // the block of the settings only a csv reads
    var CSV_GROUP = ".flexport-csv-group";
    var CSV_FORMATS = ["csv"];

    /*
     * The knob is a flex child of the rail and not a box placed at an offset:
     * an offset has to agree with the width of the rail to stay inside it, and
     * one rule from elsewhere touching either of the two puts the knob out in
     * the open. Held by the rail it can only be at one end or at the other.
     */
    var STYLE = [
        ".flexport-mode-switch{display:inline-flex;align-items:center;gap:8px;margin-left:16px;",
        "vertical-align:middle;font-size:11px;font-weight:normal;text-transform:none;letter-spacing:0;",
        "line-height:1;cursor:pointer;white-space:nowrap}",
        ".flexport-mode-switch .flexport-switch-input{position:absolute;width:1px;height:1px;opacity:0;margin:0}",
        ".flexport-mode-switch .flexport-switch-track{display:inline-flex;align-items:center;",
        "justify-content:flex-start;box-sizing:border-box;width:34px;height:18px;padding:2px;",
        "border-radius:9px;background:#bcbcbc;transition:background 120ms linear}",
        ".flexport-mode-switch .flexport-switch-knob{display:block;box-sizing:border-box;width:14px;",
        "height:14px;border-radius:50%;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,0.3)}",
        ".flexport-mode-switch.flexport-switch-on .flexport-switch-track{background:#0f6d5c;",
        "justify-content:flex-end}",
        ".flexport-mode-switch .flexport-switch-label{color:#666}",
        ".flexport-preview-link{display:inline-block;margin-left:14px;vertical-align:middle;font-size:11px;",
        "font-weight:normal;text-transform:none;letter-spacing:0;line-height:1;padding:4px 10px;",
        "border:1px solid #bcbcbc;border-radius:3px;color:#444;text-decoration:none;background:#fff}",
        ".flexport-preview-link:hover{border-color:#0f6d5c;color:#0f6d5c;background:#e6f2ef}",
        ".flexport-mode-switch .flexport-switch-input:focus-visible+.flexport-switch-track{",
        "outline:2px solid #0f6d5c;outline-offset:2px}"
    ].join("");

    function dressUp() {
        if (document.getElementById("flexport-switch-style")) { return; }
        var sheet = document.createElement("style");
        sheet.id = "flexport-switch-style";
        sheet.textContent = STYLE;
        document.head.appendChild(sheet);
    }

    // the labels come from the template, which is always translated
    function translate(text) {
        var labels = window.flexportLabels || {};
        if (labels[text]) { return labels[text]; }
        return (typeof window.gettext === "function") ? window.gettext(text) : text;
    }

    function rowOf(name) {
        var input = document.querySelector("[name='" + name + "']") || document.getElementById("id_" + name);
        var row = input && input.closest ? input.closest(".grp-row, .form-row") : null;
        return row || document.querySelector(".field-" + name);
    }

    function targets() {
        var found = [];
        FIELDS.forEach(function (name) {
            var row = rowOf(name);
            if (row) { found.push(row); }
        });
        document.querySelectorAll(GROUP).forEach(function (node) { found.push(node); });
        return found;
    }

    /*
     * The class says what happened, the inline display makes it happen: a
     * stylesheet still sitting in a browser cache would leave the class inert,
     * and the switch would look broken for no reason.
     */
    var ERRORS = ".errorlist, .grp-errors, .grp-errorlist";

    function carriesAnError(node) {
        return !!node.querySelector(ERRORS);
    }

    function show(node, visible) {
        // a field that was refused keeps its message inside itself: hiding it
        // would leave the page saying "correct the errors below" with nothing
        // below to correct
        var forced = !visible && carriesAnError(node);
        node.classList.toggle(HIDDEN, !visible && !forced);
        node.style.display = visible || forced ? "" : "none";
    }

    function apply(nodes, advanced) {
        nodes.forEach(function (node) { show(node, advanced); });
    }

    /*
     * The document template is asked for where it is read, and nowhere else. It
     * follows the file type and not the switch: hiding it in the short way
     * would hide the one field the export cannot be saved without.
     */
    function applyTemplateRule() {
        var row = rowOf("template");
        var chosen = document.querySelector("[name='file_type']");
        if (!row || !chosen) { return; }
        show(row, TEMPLATE_FORMATS.indexOf(String(chosen.value || "")) !== -1);
    }

    /*
     * The csv settings follow the file type in the same way. Their values are
     * kept while hidden, so a type chosen by mistake and put back loses nothing.
     */
    function applyCsvRule() {
        var chosen = document.querySelector("[name='file_type']");
        if (!chosen) { return; }
        var wanted = CSV_FORMATS.indexOf(String(chosen.value || "")) !== -1;
        document.querySelectorAll(CSV_GROUP).forEach(function (node) { show(node, wanted); });
    }

    function build(nodes) {
        dressUp();
        var label = document.createElement("label");
        label.className = "flexport-mode-switch";

        var box = document.createElement("input");
        box.type = "checkbox";
        box.className = "flexport-switch-input";
        box.checked = false;
        box.setAttribute("role", "switch");
        box.setAttribute("aria-checked", "false");

        var track = document.createElement("span");
        track.className = "flexport-switch-track";
        var knob = document.createElement("span");
        knob.className = "flexport-switch-knob";
        track.appendChild(knob);

        var text = document.createElement("span");
        text.className = "flexport-switch-label";
        text.textContent = translate("Show every setting");

        box.addEventListener("change", function () {
            apply(nodes, box.checked);
            label.classList.toggle("flexport-switch-on", box.checked);
            box.setAttribute("aria-checked", box.checked ? "true" : "false");
        });

        label.appendChild(box);
        label.appendChild(track);
        label.appendChild(text);
        return label;
    }

    /*
     * The switch belongs to the whole page and not to the first block, so it
     * sits next to the title of the screen, above every block it governs.
     */
    function place(toggle) {
        var title = document.querySelector("#grp-content-title h1, #content h1, .grp-content-title h1");
        if (title) {
            title.appendChild(toggle);
            return true;
        }
        var form = document.getElementById("export_form");
        var first = form && form.querySelector("fieldset, .grp-module");
        if (first && first.parentNode) {
            first.parentNode.insertBefore(toggle, first);
            return true;
        }
        return false;
    }

    /* the first rows the export would write, on a page of their own */
    function previewLink() {
        if (!window.flexportPreviewUrl) { return null; }
        var link = document.createElement("a");
        link.className = "flexport-preview-link";
        link.href = window.flexportPreviewUrl;
        link.target = "_blank";
        link.rel = "noopener";
        link.textContent = translate("Preview");
        return link;
    }

    document.addEventListener("DOMContentLoaded", function () {
        if (!document.getElementById("export_form")) { return; }
        var nodes = targets();
        if (!nodes.length) { return; }

        // an export that carries a chosen format, its own groups or a style of
        // its own opens whole, and so does one that came back refused or one
        // that does not exist yet: the short way would hide what matters most
        var refused = !!document.querySelector("#export_form " + ERRORS);
        var adding = !window.flexportPreviewUrl;
        var whole = !!window.flexportAdvanced || refused || adding;
        var toggle = build(nodes);
        if (place(toggle)) {
            if (whole) {
                toggle.querySelector(".flexport-switch-input").checked = true;
                toggle.classList.add("flexport-switch-on");
            }
            apply(nodes, whole);
            var link = previewLink();
            if (link) { toggle.parentNode.insertBefore(link, toggle.nextSibling); }
        }

        applyTemplateRule();
        applyCsvRule();
        var chosen = document.querySelector("[name='file_type']");
        if (chosen) {
            chosen.addEventListener("change", applyTemplateRule);
            chosen.addEventListener("change", applyCsvRule);
        }
    });
})();
