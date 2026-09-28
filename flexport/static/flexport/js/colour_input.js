/*
 * Colour field: keeps the swatch in step with the text, and opens the native
 * picker on demand.
 *
 * The picker element is created when the swatch is clicked and attached to the
 * body, outside the form. Grappelli rewrites the type of every HTML5 input it
 * finds inside a form when the page loads, so an element born later and outside
 * any form is the only one that keeps working.
 */
(function () {
    "use strict";

    var HEX = /^#?[0-9a-fA-F]{6}$/;

    function normalise(value) {
        var text = String(value || "").trim();
        if (!HEX.test(text)) { return null; }
        return text.charAt(0) === "#" ? text.toLowerCase() : "#" + text.toLowerCase();
    }

    function paint(box) {
        var text = box.querySelector("input");
        var swatch = box.querySelector(".flexport-colour-swatch");
        if (!text || !swatch) { return; }
        var colour = normalise(text.value);
        swatch.style.background = colour || "transparent";
        swatch.classList.toggle("flexport-colour-unset", !colour);
    }

    function openPicker(box) {
        var text = box.querySelector("input");
        if (!text) { return; }
        var picker = document.createElement("input");
        picker.type = "color";
        picker.value = normalise(text.value) || "#000000";
        picker.className = "flexport-colour-picker";
        document.body.appendChild(picker);
        // a value written by script fires nothing, and the live preview of the
        // style listens for the field to say that it changed
        function write() {
            text.value = picker.value.toUpperCase();
            text.dispatchEvent(new Event("input", {bubbles: true}));
            paint(box);
        }
        picker.addEventListener("input", write);
        picker.addEventListener("change", function () {
            write();
            picker.remove();
        });
        picker.addEventListener("blur", function () { picker.remove(); });
        picker.click();
    }

    function bind(box) {
        if (box.dataset.flexportColourBound) { return; }
        box.dataset.flexportColourBound = "1";
        var text = box.querySelector("input");
        var swatch = box.querySelector(".flexport-colour-swatch");
        if (text) {
            text.addEventListener("input", function () { paint(box); });
            text.addEventListener("change", function () { paint(box); });
        }
        if (swatch) {
            swatch.addEventListener("click", function () { openPicker(box); });
        }
        paint(box);
    }

    function bindAll(scope) {
        (scope || document).querySelectorAll(".flexport-colour").forEach(bind);
    }

    document.addEventListener("DOMContentLoaded", function () {
        bindAll(document);
        document.addEventListener("formset:added", function (event) {
            bindAll(event.target);
        });
    });
})();
