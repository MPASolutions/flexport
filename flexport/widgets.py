from django import forms
from django.conf import settings
from django.forms.widgets import Select
from django.utils.safestring import mark_safe


class ColorPickerLiteWidget(Select):

    @property
    def media(self):
        return forms.Media(js=["flexport/colorpicker_lite/colorpicker.js"])
        return forms.Media(css=["flexport/colorpicker_lite/colorpicker.css"])
    
    def __init__(self, language=None, attrs=None):
        self.language = language or settings.LANGUAGE_CODE[:2]
        # TODO - make optional, mi servivano 8
        self.count = 8 # num of columns
        super(ColorPickerLiteWidget, self).__init__(attrs=attrs)

    def render(self, name, value, attrs=None):
        rendered = super(ColorPickerLiteWidget, self).render(name, value, attrs)
        return rendered + mark_safe('''<script type="text/javascript">
            $(document).ready(function(){  
                $('#id_%s').colorpicker({  
                    size: 20,  
                    count: %s,
                    hide: true  
                });  
            });  
            </script>''' % (name, self.count))
