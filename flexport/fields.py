from django.db import models

try:
    from admintools.widgets import ColorPickerLiteWidget
except ImportError:
    ColorPickerLiteWidget = None

class ColorLiteField(models.CharField):
    def __init__(self, *args, **kwargs):
        kwargs['max_length'] = 10
        super(ColorLiteField, self).__init__(*args, **kwargs)

    def formfield(self, **kwargs):
        if ColorPickerLiteWidget:
           kwargs['widget'] = ColorPickerLiteWidget
        return super(ColorLiteField, self).formfield(**kwargs)
