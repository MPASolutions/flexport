from django.db import models

class ColorLiteField(models.CharField):
    def __init__(self, *args, **kwargs):
        kwargs['max_length'] = 10
        super(ColorLiteField, self).__init__(*args, **kwargs)

    def formfield(self, **kwargs):
        kwargs['widget'] = ColorPickerLiteWidget
        return super(ColorLiteField, self).formfield(**kwargs)
