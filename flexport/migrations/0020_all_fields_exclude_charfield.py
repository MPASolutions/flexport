from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('flexport', '0019_alter_exporttemplate_template'),
    ]

    operations = [
        migrations.AlterField(
            model_name='fieldexport',
            name='all_fields_exclude',
            field=models.CharField(blank=True, default='', help_text='Only used when no field is chosen: comma separated names to leave out.', max_length=2000, verbose_name='Fields to leave out'),
        ),
    ]
