/*
 * The columns table of an export, made narrow enough to read.
 *
 * Three of the columns are needed once in a while and cost a lot of width, the
 * exclusion list most of all: a TextField renders as a ten row box and drags
 * every row of the table down with it. They are moved into a panel that opens
 * from the row, and their heading is hidden with them.
 *
 * The panel is built inside the row it belongs to, never outside: grappelli
 * renumbers the inputs of a row when another row is added or removed, and an
 * input parked elsewhere in the page would keep the index of its old position.
 *
 * The field name is written by the picker, so its column is hidden as well: a
 * configuration the picker cannot express is fixed in the database.
 */
(function () {
    "use strict";

    var GROUP = "#fieldexport_set-group";
    var IN_PANEL = ["all_fields_exclude", "permission", "style_field", "style_column"];
    var WRITTEN_BY_PICKER = ["field"];
    var ORDER_STEP = 10;

    // the labels come from the template, which is always translated: a
    // javascript catalogue would depend on how the host project publishes it
    function translate(text) {
        var labels = window.flexportLabels || {};
        if (labels[text]) { return labels[text]; }
        return (typeof window.gettext === "function") ? window.gettext(text) : text;
    }

    function group() {
        return document.querySelector(GROUP);
    }

    function rowsOf(scope) {
        return Array.from(scope.querySelectorAll(".grp-tr")).filter(function (row) {
            // the empty form is the template grappelli clones, not a row
            return row.querySelector(".grp-td") && !row.classList.contains("grp-empty-form");
        });
    }

    function cellsOf(row) {
        return Array.from(row.children).filter(function (node) {
            return node.classList && node.classList.contains("grp-td");
        });
    }

    function headings(scope) {
        return Array.from(scope.querySelectorAll(".grp-thead .grp-th"));
    }

    /*
     * The heading carries no class naming its field: grappelli builds it from
     * the translated label. Position is the only sound link between a heading
     * and its cells, so it is used only when both counts agree.
     */
    function headingLabels(scope) {
        var rows = rowsOf(scope);
        var heads = headings(scope);
        if (!rows.length) { return null; }
        var cells = cellsOf(rows[0]);
        if (!heads.length || heads.length !== cells.length) { return null; }
        var labels = {};
        cells.forEach(function (cell, index) {
            var name = fieldNameOf(cell);
            if (name) { labels[name] = {text: heads[index].textContent.trim(), node: heads[index]}; }
        });
        return labels;
    }

    function prefixOf(row) {
        var input = row.querySelector("[name$='-order']");
        return input && input.name ? input.name.replace(/-order$/, "") : "";
    }

    function inputByName(prefix, name) {
        return document.querySelector("[name='" + prefix + "-" + name + "']:not([type='hidden'])");
    }

    /*
     * The exclusion list is read by the extractor only where no field is
     * chosen, so with a field chosen it can do nothing at all. Its line leaves
     * the panel instead of sitting there inert.
     */
    function applyExclusionRule(row) {
        var prefix = prefixOf(row);
        if (!prefix) { return; }
        var exclude = inputByName(prefix, "all_fields_exclude");
        if (!exclude) { return; }
        var field = inputByName(prefix, "field");
        var line = exclude.closest(".flexport-detail-row") || exclude;
        var chosen = !!(field && field.value) && !carriesAnError(line);
        line.classList.toggle("flexport-hidden-column", chosen);
        line.style.display = chosen ? "none" : "";
    }

    var ERRORS = ".errorlist, .grp-errors, .grp-errorlist";

    function carriesAnError(node) {
        return !!node.querySelector(ERRORS);
    }

    function fieldNameOf(cell) {
        var classes = Array.from(cell.classList).filter(function (item) {
            return item !== "grp-td" && item.indexOf("grp-") !== 0;
        });
        return classes.length ? classes[0] : "";
    }

    function panelOf(row) {
        var tools = row.querySelector(".grp-tools-container") || cellsOf(row).slice(-1)[0];
        if (!tools) { return null; }
        // grappelli gives every row its own container: the panel is put inside
        // that same container, after the row, so it opens underneath at full
        // width and its inputs are still renumbered with the rest of the row
        var holder = row.parentNode;
        var panel = holder.querySelector(":scope > .flexport-row-detail");
        if (panel) { return panel; }

        panel = document.createElement("div");
        panel.className = "flexport-row-detail";

        var button = document.createElement("button");
        button.type = "button";
        button.className = "flexport-row-detail-handle";
        button.title = translate("Exclusions and styles of this column");
        // the visible text is one character: without this the button is read out
        // as "three dots"
        button.setAttribute("aria-label", button.title);
        button.setAttribute("aria-expanded", "false");
        button.textContent = "⋯";
        button.addEventListener("click", function (event) {
            event.stopPropagation();
            var open = panel.classList.toggle("flexport-open");
            button.setAttribute("aria-expanded", open ? "true" : "false");
            closeOthers(open ? panel : null);
        });

        tools.insertBefore(button, tools.firstChild);
        holder.appendChild(panel);
        return panel;
    }

    function closeOthers(keep) {
        document.querySelectorAll(".flexport-row-detail.flexport-open").forEach(function (panel) {
            if (panel !== keep) { panel.classList.remove("flexport-open"); }
        });
    }

    function moveIntoPanel(row, labels) {
        var panel = panelOf(row);
        if (!panel) { return; }
        cellsOf(row).forEach(function (cell) {
            var name = fieldNameOf(cell);
            if (IN_PANEL.indexOf(name) === -1) { return; }
            // a refused field keeps its message with it: the panel that holds
            // it has to open, or the message is never read
            if (carriesAnError(cell)) { panel.classList.add("flexport-open"); }
            var wrapper = document.createElement("div");
            wrapper.className = "flexport-detail-row";
            var label = document.createElement("span");
            label.className = "flexport-detail-label";
            label.textContent = (labels && labels[name] && labels[name].text) || name;
            wrapper.appendChild(label);
            wrapper.appendChild(cell);
            panel.appendChild(wrapper);
        });
    }

    function hideHeadings(labels) {
        if (!labels) { return; }
        IN_PANEL.concat(WRITTEN_BY_PICKER).forEach(function (name) {
            if (labels[name]) { labels[name].node.classList.add("flexport-hidden-column"); }
        });
    }

    /* the field name is written by the picker: its column has nothing to show */
    function hideWrittenCells(scope) {
        rowsOf(scope).forEach(function (row) {
            cellsOf(row).forEach(function (cell) {
                if (WRITTEN_BY_PICKER.indexOf(fieldNameOf(cell)) === -1) { return; }
                if (carriesAnError(cell)) { return; }
                cell.classList.add("flexport-hidden-column");
            });
        });
    }

    /* A new row starts with an empty order, and the field is required. */
    function fillOrder(row) {
        var input = row.querySelector("[name$='-order']");
        if (!input || input.value) { return; }
        var highest = 0;
        document.querySelectorAll(GROUP + " [name$='-order']").forEach(function (other) {
            var value = parseInt(other.value, 10);
            if (!isNaN(value) && value > highest) { highest = value; }
        });
        input.value = highest + ORDER_STEP;
    }

    /*
     * With a single sheet there is nothing to choose: the column goes away and
     * every row, new ones included, takes that sheet. Two sheets and it is back.
     */
    function onlySheet(scope) {
        var select = scope.querySelector("select[name$='-sheet']");
        if (!select) { return null; }
        var real = Array.from(select.options).filter(function (option) { return option.value; });
        return real.length === 1 ? real[0].value : null;
    }

    function applySingleSheet(scope, value, root) {
        if (!value) { return; }
        (root || scope).querySelectorAll("select[name$='-sheet']").forEach(function (select) {
            if (!select.value) { select.value = value; }
        });
    }

    // read once, before the first cell leaves its row: afterwards the counts no
    // longer agree and the panel would label its lines with raw field names
    var headings_once = null;

    function applySheetColumn(scope, labels) {
        var single = onlySheet(scope);
        scope.classList.toggle("flexport-single-sheet", !!single);
        if (labels && labels.sheet) {
            labels.sheet.node.classList.toggle("flexport-hidden-column", !!single);
        }
        rowsOf(scope).forEach(function (row) {
            cellsOf(row).forEach(function (cell) {
                if (fieldNameOf(cell) === "sheet") {
                    cell.classList.toggle("flexport-hidden-column", !!single);
                }
            });
        });
        applySingleSheet(scope, single);
        return single;
    }

    function setUp(scope) {
        var labels = headingLabels(scope);
        headings_once = labels;
        rowsOf(scope).forEach(function (row) {
            moveIntoPanel(row, labels);
            applyExclusionRule(row);
        });
        hideHeadings(labels);
        hideWrittenCells(scope);

        return applySheetColumn(scope, labels);
    }

    document.addEventListener("DOMContentLoaded", function () {
        var scope = group();
        if (!scope) { return; }
        scope.classList.add("flexport-compact");
        var single = setUp(scope);

        document.addEventListener("formset:added", function (event) {
            var row = event.target.closest ? event.target.closest(".grp-tr") : null;
            var added = row || (event.target.querySelector ? event.target.querySelector(".grp-tr") : null);
            if (!added || !scope.contains(added)) { return; }
            moveIntoPanel(added, headings_once);
            applyExclusionRule(added);
            hideWrittenCells(added.parentNode);
            fillOrder(added);
            applySingleSheet(scope, single, added.parentNode);
        });

        // adding a sheet gives the columns something to choose again
        document.addEventListener("formset:added", function (event) {
            var sheets = document.querySelector("#sheetexport_set-group");
            if (!sheets || !event.target || !sheets.contains(event.target)) { return; }
            single = applySheetColumn(scope, headings_once);
        });

        /* the picker announces its choice: the panel follows it */
        document.addEventListener("change", function (event) {
            var target = event.target;
            if (!target.name || !/-field$/.test(target.name)) { return; }
            var row = target.closest && target.closest(".grp-tr");
            if (row && scope.contains(row)) { applyExclusionRule(row); }
        });

        document.addEventListener("click", function (event) {
            if (!event.target.closest(".flexport-row-detail, .flexport-row-detail-handle")) {
                closeOthers(null);
            }
        });
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") { closeOthers(null); }
        });
    });
})();
