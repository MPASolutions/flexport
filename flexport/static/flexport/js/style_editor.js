/*
 * Live preview of a cell style.
 *
 * The preview table rendered by the admin is repainted at every change, so the
 * result is visible without saving and without downloading a spreadsheet.
 */
(function () {
    "use strict";

    var $ = (window.django && window.django.jQuery) || window.jQuery;
    if (!$) { return; }

    function hash(value) {
        if (!value) { return ""; }
        return value.charAt(0) === "#" ? value : "#" + value;
    }

    function repaint() {
        var cells = $(".flexport-sheet-preview th");
        if (!cells.length) { return; }

        var css = {
            "color": hash($("#id_colour").val()) || "#000000",
            "font-family": $("#id_font_family").val() || "Arial",
            "font-size": ($("#id_font_size").val() || 11) + "px",
            "font-weight": $("#id_bold").is(":checked") ? "bold" : "normal",
            "font-style": $("#id_italic").is(":checked") ? "italic" : "normal",
            "text-decoration": ($("#id_underline").val() || "none") === "none" ? "none" : "underline",
            "white-space": $("#id_wrap").is(":checked") ? "normal" : "nowrap"
        };

        var pattern = $("#id_pattern").val();
        css["background-color"] = (pattern === "none" || pattern === "no_fill")
            ? "transparent"
            : (hash($("#id_back_colour").val()) || "transparent");

        var align = $("#id_horizontal").val();
        var alignments = {left: "left", right: "right", "center|centre": "center"};
        css["text-align"] = alignments[align] || "left";

        var borders = {left: "border-left", right: "border-right", top: "border-top", bottom: "border-bottom"};
        Object.keys(borders).forEach(function (side) {
            var style = $("#id_" + side).val();
            var colour = hash($("#id_" + side + "_colour").val()) || "#000000";
            css[borders[side]] = (!style || style === "none" || style === "no_line")
                ? "1px solid #ccc"
                : "2px solid " + colour;
        });

        cells.css(css);

        var width = $("#id_column_width").val();
        $(".flexport-sheet-preview").css("width", width ? (width * 8) + "px" : "auto");
    }

    $(function () {
        if (!$(".flexport-sheet-preview").length) { return; }
        $("#styleexport_form").on("change input", "input, select", repaint);
        repaint();
    });
})();
