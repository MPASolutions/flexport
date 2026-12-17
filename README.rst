========
flexport
========

.. image:: https://readthedocs.org/projects/flexport/badge/?version=latest
    :target: https://flexport.readthedocs.io/en/latest/
    :alt: Documentation

.. image:: https://img.shields.io/badge/license-GPLv3-blue.svg
    :target: https://github.com/MPASolutions/flexport/blob/main/LICENSE
    :alt: License: GPLv3

Configurable data export for Django projects. An export is a row in the
database, not a piece of code: you choose a model, a few sheets and a list of
columns, and the package walks the relations, flattens what it finds and writes
a file. Excel, CSV, PDF, HTML and the usual geographic formats come out of the
same configuration.

The required dependencies are Django, pandas, weasyprint and XlsxWriter.
Everything else is optional and only needed by the format that uses it.

The full documentation is at https://flexport.readthedocs.io.

Installation
============

Install the package; the geographic formats come with an extra::

    pip install flexport
    pip install "flexport[geo]"    # zip (shapefile), kml, gml, gpx, gpkg, geojson

Add ``flexport`` to ``INSTALLED_APPS``, set ``FLEXPORT_PDF_TEMPLATES_PATH`` and
include its urls::

    INSTALLED_APPS = [
        # ...
        "flexport",
    ]

    # Required: where the uploaded document templates are stored.
    # Without it Django refuses to start.
    FLEXPORT_PDF_TEMPLATES_PATH = BASE_DIR / "flexport_templates"

    urlpatterns = [
        path("", include("flexport.urls")),
    ]

Then run ``manage.py migrate``. The configuration screens live in the Django
admin.

The path contract
=================

Every column of an export is a pair: a **path** to a model and a **field** on
it.

* the path of the model the export starts from is the literal string ``None``,
  which is also exported as ``ROOT_PATH``;
* deeper paths are the relation names joined by a dot, starting from the root:
  ``None.fornitore.cantina``;
* both directions are walked. A foreign key is followed by its own name, and a
  reverse relation by its related query name, which is the accessor without the
  ``_set`` suffix. A model that points at itself is walked like any other
  relation;
* an empty field means **every concrete field** of the model the path names.

The two halves of a column fail differently. A **relation** that is not there
any more stops the extraction, because the walk cannot go on; an **attribute**
that is not there produces an empty column and nothing else. The picker reports
both before they are saved, and the admin says how many columns no longer
resolve after a change of model. The usual reason is a renamed relation or a
model that left the code.

Every field mode
================

A row with no field exports every concrete field of its model, in the order the
model declares them. ``all_fields_exclude`` takes a comma separated list of
names to leave out, matched against both ``name`` and ``attname``, and it is
read in this mode only.

Multi column properties
=======================

A property that returns a dictionary produces one column per key. Two
conventions on the model govern them:

``<name>_keys``
    a list that fixes which keys become columns and in which order. Without it
    the columns are the union of every key met while reading the records, in
    order of first appearance, and a record that says nothing about a key
    leaves that cell empty.

``<name>_styles``
    a dictionary from key to the name of a ``StyleExport``. It gives each
    generated column its own style. A name that no project installed is skipped
    in silence.

A property that returns a list does not produce columns: it multiplies the
rows, once per element.

Styles
======

A style is a row of ``StyleExport`` whose fields map onto the properties
``xlsxwriter`` accepts. The mapping lives in ``flexport/styles.py``, together
with the shipped styles and the number formats offered by the admin.

Two targets, three steps
------------------------

A style can be attached to two different places:

``style_field``
    the style of the **header** cell;

``style_column``
    the style of the **body** cells, and the width of the column.

Both live on the export, as its default, and on every single column, as its
exception. The cascade of a body cell is:

1. the style named by ``<name>_styles`` for that key;
2. the style of the column;
3. the style of the export;
4. the style that stands for the **kind of data** in that column.

The header cascade is the same without the first step, and its last step is the
style marked ``header``.

Default per kind
----------------

``StyleExport.default_for`` marks one style as the default for a kind of
column: ``header``, ``text``, ``integer``, ``decimal``, ``boolean``, ``date``,
``datetime`` or ``time``. One style at most stands for each entry, and marking
a second one takes the mark away from the first.

The kind is read off the data and not off the Django field, so it holds for
properties and for generated columns too. The first value that says something
decides, and the order of the checks matters: ``bool`` is a subclass of ``int``
and ``datetime`` one of ``date``.

Defaults only fill gaps. An export or a column that already carries a style is
left alone. An export that carried none begins to come out formatted.

Shipped styles
--------------

``manage.py flexport_init_styles`` installs the styles the package ships with,
leaving alone anything already there. ``--overwrite`` refreshes the shipped
ones, ``--dry-run`` says what would change, and ``--set-defaults`` lets the
shipped styles stand for their kind of column where nothing stands for it yet.
The money and percentage styles are never marked: they say what a number means,
and no reader wants every decimal turned into euros.

Two traps are already handled, and both were silent:

* ``xlsxwriter`` swaps the two colours of a solid fill, so a coloured cell used
  to come out in the foreground white the model carries by default. A solid
  fill now passes ``fg_color`` alone, and choosing a background colour implies
  a solid fill;
* pandas writes every date with a number format of its own, and a format on the
  cell beats the one the column carries. Date cells are written a second time
  with a format that merges the style and the date format.

File types
==========

The formats a project can produce depend on the libraries in its environment:
``xlsx`` needs XlsxWriter (always installed), ``pdf`` needs weasyprint, the geographic ones need
geopandas, fiona and shapely, and ``html`` and ``csv`` need nothing beyond
Django. The
admin only offers what is importable, while the value already saved on an
export stays on the list whatever its libraries: dropping it would clear the
configuration of that export the first time somebody opened its page.

``xls`` is a special case. pandas dropped the ``xlwt`` engine in 2.0, so on any
recent pandas the format cannot be written at all, whether or not ``xlwt`` is
installed.

``csv`` writes the first sheet of the export. The separator, the decimal
separator, the UTF-8 BOM and the formats of dates and of dates with a time are
set on the export, and default to a plain csv: comma, point, no BOM, ISO dates.
A date with a time zone is written in the local time of the project. Decimals
are written as they are, never through a float, and floats in plain notation,
never as ``1e-07``; an infinite value or a missing one leaves the cell empty.
The file is served as ``text/csv; charset=utf-8``. A text starting with
``=``, ``+``, ``-``, ``@``, a tab or a carriage return is prefixed with an
apostrophe, header included: a spreadsheet would run it as a formula.

Permissions
===========

An export and each of its columns can name a permission, in the
``app_label.codename`` form ``has_perm`` reads: the forms and the imported
documents refuse any other shape, and saving a permission the project does not
have shows a warning. Whoever lacks the permission of the export does not see its
action and gets a 404 from its url; whoever lacks the permission of a column gets
the file without that column, and a 403 when no column is left. Both suit the
projects that grant rights through permissions rather than through groups, and
both are empty by default.

The configuration screens
=========================

The columns of an export are configured in one inline table. The field of a row
is written by a searchable picker that walks the relation graph lazily, instead
of enumerating thousands of paths up front. The exclusions and the two styles
of a row live in a panel that opens under it, and the exclusion line only shows
where it is read, that is in every field mode.

A switch next to the page title tells the short way of reading the page from
the whole of it, and a link beside it shows the first rows this export would
write, read back from a real file. The page opens whole on its own when
something it would hide is not at its default, when a save came back refused,
and while the export does not exist yet.

A switch next to the page title tells the short way of reading the page from
the whole of it. The short way asks for the name, the model, the sheets and the
columns; the file type, the description, the search depth, the excluded models,
the enabling and the default styles are one click away. Nothing is written or
cleared by the switch, so saving from the short way leaves the hidden values
exactly as they were. The document template follows the file type instead: it
is asked for where it is read, that is for PDF and HTML, and it is required
there. The csv settings follow the file type in the same way and show only for
CSV; with any other type they keep their values and are never refused.

The model of an export is chosen in one search box that carries its application
with it, and the application is written on the export by the form. Changing the
model is not a small edit, because every column is a path that starts from it:
the form says so, asks for a confirmation, and reports afterwards how many
columns no longer resolve. Lowering the search depth is a different matter and
says so: the extractor never looks at the depth, so those columns are still
exported, they just cannot be found through the picker any more.

Moving a configuration between projects
=======================================

``Export.duplicate()`` copies an export with its sheets and columns. A whole
configuration travels as a JSON document that names models, styles, sheets and
groups instead of carrying database keys::

    manage.py flexport_export_config 12 > export.json
    manage.py flexport_import_config export.json

Writing the document is also an admin action on the list; reading one is a page
of its own, reached from the list. A style the target project does not have is
left unset rather than invented, and a document written by an older version is
still read.

``--replace`` rewrites the export with the same name on the same model, sheets
and columns included. ``--skip-existing`` leaves that export exactly as it is
and creates only the ones missing: it is the way to ship exports as initial
data and load them at every deploy without undoing what the users changed. The
same choice is ``load_export(document, replace=False, skip_existing=False)``,
whose report says ``skipped``, and ``load_documents``, whose report counts the
skipped exports and only the sheets and columns written. The two options
exclude each other.

Programmatic API
================

``Export.extractor(filepath, qs=None, internal_zip_filename=None, debug=False, user=None)``
    produce the file. ``filepath`` is a path or a file object and receives the
    output: it is not optional, and leaving it out raises. The ``pdf`` format is
    the exception, and always answers with an ``HttpResponse``. A column with a
    permission comes out only when ``user`` holds it, so it is left out when no
    user is given.

``Export.get_filename()``
    the name of the file, rendered from the ``file_name`` template of the
    export, extension included. The export is in the context under the name
    ``self``, so the template reads ``{{ self.action_name }}``.

``Export.is_enabled(request=None)``
    whether the export is active and this request may run it. An export with no
    group is enabled for everybody, and a superuser passes whatever the groups
    say. The permission of the export, when there is one, is asked of the user
    of the request on top of the groups. Called without a request it only
    answers about ``active``, and an export with a permission is not enabled.

``Export.duplicate(action_name=None)``
    a copy of the export, its sheets and its columns. The styles stay shared,
    because they describe an appearance and not a configuration.

``flexport.views.create_extraction``
    the view behind the admin action, which applies the list filters of the
    changelist when django-filtersmerger is installed. Reached through its url
    with no selection, it reads the records ``FLEXPORT_BASE_QUERYSET`` gives.

``flexport.utils_extractor.html_to_pdf(html, filename=None, download=True)``
    the PDF writer used by the ``pdf`` format.

Settings
========

``FLEXPORT_PDF_TEMPLATES_PATH``
    where the uploaded document templates are stored. It is the only required
    one: the application refuses to start without it.

``FLEXPORT_DEFAULT_QUERYSET_LIMIT``
    the ceiling on the records read when the extractor is called without a
    queryset. Defaults to 300. The admin action always passes one, so this does
    not limit it.

``FLEXPORT_EMPTY_QUERYSET_EXPORTS_ALL``
    whether running an export on an empty selection means every record or none.
    Defaults to false, which means none.

``FLEXPORT_XLSX_ALLOW_FORMULAS``
    whether a cell or a header that starts with ``=`` reaches the spreadsheet as
    a formula.
    Defaults to false, which writes it as text: the values come from the database
    and a spreadsheet runs a formula the moment somebody opens the file. Set it
    to true only where the exported data is meant to carry formulas.

``FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES``
    whether an xlsx also prefixes with an apostrophe the cells and headers that start with
    ``+``, ``-``, ``@``, a tab or a carriage return. Defaults to false, which
    prefixes only ``=`` and the array formulas ``{=...}``. xlsxwriter writes the
    others as plain text, but a file saved again as csv turns them into
    formulas. ``FLEXPORT_XLSX_ALLOW_FORMULAS`` set to true turns both off. A csv
    is always neutralized, whatever these two say.

``FLEXPORT_XLSX_BOOLEAN_LABELS``
    whether an xlsx writes a boolean cell as the translated "Yes" or "No" instead
    of the TRUE and FALSE of the spreadsheet. Defaults to false. A csv writes
    ``True`` and ``False`` either way.

``FLEXPORT_BASE_QUERYSET``
    the dotted path of a function ``(request, model) -> QuerySet`` that gives
    the records the extraction url reads when no selection comes with it. A
    project whose lists show each user only part of a table names here the
    function that gives the same part, or the url writes the whole table. A
    function that returns None raises ImproperlyConfigured.
    Defaults to none, which reads every record of the model. The admin and list
    actions are not affected: they pass the rows of the list.

``FLEXPORT_PDF_ALLOWED_PROTOCOLS``
    the url schemes a document template may load while the pdf is built.
    Defaults to ``{"https", "data"}``: a remote logo over https and an inline
    image both work, while ``http`` and ``file`` do not, so a template cannot
    make the server fetch an address of its own choosing or read a local file.

The screens under django-webix
==============================

The configuration is also available with the native Webix widgets, for the
projects that serve ``django_webix.contrib.admin``. It lives alongside the Django
admin screens and replaces none of them: a project without django-webix never
imports this and never pays for it.

The classes are declared and not registered, the way the contrib packages of
django-webix declare theirs, because the admin site belongs to the project::

    # myproject/dwadmin.py
    from flexport.dwadmin import ExportAdmin, ExportTemplateAdmin, StyleExportAdmin
    from flexport.models import Export, ExportTemplate, StyleExport

    site.register(Export, admin_class=ExportAdmin)
    site.register(StyleExport, admin_class=StyleExportAdmin)
    site.register(ExportTemplate, admin_class=ExportTemplateAdmin)

Registering a model does not put it on the menu. The entries are rows of
``WebixAdminMenu``, written by the project through its own
``custom_dwadmin_menu`` and created by ``manage.py set_admin_menu``. Export is
meant as a first level entry, with Styles and Templates below it.

``flexport.urls`` has to be included, as it already is for the Django admin
screens: the field picker reverses its endpoints and fails loudly without them.
So does ``django_webix.urls``, which the forms reverse for the autocomplete
lookup: without it the change form comes up as a NoReverseMatch.

Who downloads what
------------------

An export reached as an action of a list carries the rows the user was already
looking at, and the list decided what those are. An export reached through its
url carries nothing, so it writes the whole table, and that asks for the
permission to view the model being exported. A project that hands such a link to
somebody grants them ``view_<model>``.

Who is allowed in
-----------------

All four permissions ask ``can_manage_flexport``. Configuring an export means
choosing any model of the project and reading it, so the default is the narrow
one: only a superuser. A project that wants to hand the screens to somebody else
writes the rule on its own user model::

    class User(AbstractUser):
        def can_manage_flexport(self) -> bool:
            return self.has_perm("flexport.change_export")

The preview and the import are views added by the admin class, and a view added
that way never passes through the wrapper the site puts around its own urls.
They check on their own, and the preview asks for one thing more: the right to
view the model being exported, which is not the same as the right to configure
the export.

Things worth knowing
====================

* the styles are applied by comparing headers and not positions, because the
  dataframe is reordered while the descriptors are not;
* duplicate headers are renamed rather than dropped, so a file never loses a
  column to a name clash;
* a fixture dumped after these migrations does not load on a database that has
  not been migrated.

License
=======

flexport is released under the GNU General Public License v3.0 only. See the
``LICENSE`` file.
