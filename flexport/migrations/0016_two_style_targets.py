"""
Two style targets instead of three.

style_model and style_field always wrote the same thing, the header cell, with
style_field winning. The value of style_model is moved onto style_field wherever
style_field is empty, so nothing changes in the files that are produced. The
column is kept and made uneditable rather than dropped: a rollback finds its
data where it left it.
"""

from django.db import migrations, models
import django.db.models.deletion


def carry_the_model_style_over(apps, schema_editor):
    Export = apps.get_model("flexport", "Export")
    FieldExport = apps.get_model("flexport", "FieldExport")
    for model in (Export, FieldExport):
        model.objects.filter(style_field__isnull=True, style_model__isnull=False).update(
            style_field=models.F("style_model")
        )


def put_the_model_style_back(apps, schema_editor):
    """Undo of the data move: the header style becomes the model one again."""
    Export = apps.get_model("flexport", "Export")
    FieldExport = apps.get_model("flexport", "FieldExport")
    for model in (Export, FieldExport):
        model.objects.filter(style_model__isnull=False).update(style_field=None)


class Migration(migrations.Migration):

    dependencies = [
        ("flexport", "0015_free_colours"),
    ]

    operations = [
        migrations.RunPython(carry_the_model_style_over, put_the_model_style_back),
        migrations.AlterField(
            model_name="export",
            name="style_model",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_model_main",
                to="flexport.styleexport",
                verbose_name="Model header style (no longer used)",
            ),
        ),
        migrations.AlterField(
            model_name="export",
            name="style_field",
            field=models.ForeignKey(
                blank=True,
                help_text="Style of the header row. Each column can override it.",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_field_main",
                to="flexport.styleexport",
                verbose_name="Header style",
            ),
        ),
        migrations.AlterField(
            model_name="export",
            name="style_column",
            field=models.ForeignKey(
                blank=True,
                help_text="Style of the data cells, and their width. Each column can override it.",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_column_main",
                to="flexport.styleexport",
                verbose_name="Cell style",
            ),
        ),
        migrations.AlterField(
            model_name="fieldexport",
            name="style_model",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_model",
                to="flexport.styleexport",
                verbose_name="Model header style (no longer used)",
            ),
        ),
        migrations.AlterField(
            model_name="fieldexport",
            name="style_field",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_field",
                to="flexport.styleexport",
                verbose_name="Header style",
            ),
        ),
        migrations.AlterField(
            model_name="fieldexport",
            name="style_column",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="style_column",
                to="flexport.styleexport",
                verbose_name="Cell style",
            ),
        ),
    ]
