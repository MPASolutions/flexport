=========
Changelog
=========

All notable changes to this project will be documented in this file.

The format is based on `Keep a Changelog <https://keepachangelog.com/en/1.1.0/>`_.
This project uses calendar versioning (YY.M.PATCH).

[26.12.2] 2026-12-17
++++++++++++++++++++

Fixed
~~~~~

* The pdf and html exports started from a list action (Django admin and django-webix) now reach the user: the pdf
  download was empty and the html one failed with an error 500.

Changed
~~~~~~~

* The documentation is published on Read the Docs at https://flexport.readthedocs.io,
  built from ``.readthedocs.yaml`` and ``docs/requirements.txt``. The project URLs and the README link to it.

[26.12.1] 2026-12-17
++++++++++++++++++++

Added
~~~~~

* First release on PyPI under the name ``flexport``.
* ``LICENSE`` file with the full text of the GNU General Public License v3.0, included in the source distribution.
* Optional extras: ``geo`` (fiona, geopandas, shapely, for the zip, kml, gml, gpx, gpkg and geojson formats) and
  ``test`` (pytest, pytest-django). The legacy ``xls`` format stays unavailable: pandas 2.0 dropped the xlwt engine.
* Package metadata: description, maintainers (Alessio Bazzanella and Alessandro Regolini), ``Changelog`` project URL,
  Django 6.1 classifier, license declared as the SPDX expression ``GPL-3.0-only``, Arwa and
  Enogis srl among the authors.

Changed
~~~~~~~

* XlsxWriter is now a required dependency: the Excel file is the main output, and with a clean install ``xlsx`` was
  reported as not available. Minimum versions are declared for every dependency (``Django>=6.0``, ``pandas>=3.0``,
  ``openpyxl>=3.1.5``, ``weasyprint>=68``, ``xlsxwriter>=3.0``); there are no exact pins.
* OpenPyXL is now a required dependency: the preview of an export reads the generated file back with
  ``pandas.read_excel``, which needs it.
* The build requires ``setuptools>=77`` for the SPDX license expression.
* Comments no longer name a specific host project.

Fixed
~~~~~

* The geographic tests are skipped when fiona, geopandas or shapely are not installed, instead of failing.

[26.12.0] 2026-12-17
++++++++++++++++++++

Added
~~~~~

* CSV export: a new ``csv`` file type that writes the first sheet of the export. The separator, the decimal separator,
  the UTF-8 BOM and the date and date-time formats are set on the export (``csv_delimiter``, ``csv_decimal_separator``,
  ``csv_bom``, ``csv_date_format``, ``csv_datetime_format``); the defaults give a plain csv with comma, point, no BOM
  and ISO dates. Decimals are written as they are, never through a float, and the file is served as ``text/csv;
  charset=utf-8``. The csv settings show in the configuration screens only for the CSV file type.
* ``permission`` on ``Export`` and on ``FieldExport``, in the ``app_label.codename`` form read by ``has_perm``. Whoever
  lacks the permission of an export does not see its action and gets a 404 from its url; whoever lacks the permission
  of a column gets the file without that column, and a 403 when no column is left. Both are empty by default.
  ``Export.is_enabled()`` asks the permission on top of the groups, so called without a request it answers False for an
  export that has one.
* ``user`` argument on ``Export.extractor()``: a column with a permission is written only when ``user`` holds it, so it
  is left out when no user is given.
* ``FLEXPORT_BASE_QUERYSET`` setting: dotted path of a function ``(request, model) -> QuerySet`` that gives the records
  read by the extraction url when no selection comes with it. Projects whose lists show each user only part of a table
  should set it, otherwise the url writes the whole table (the behaviour so far, and still the default). A function
  returning ``None`` raises ``ImproperlyConfigured``.
* ``FLEXPORT_XLSX_NEUTRALIZE_ALL_PREFIXES`` setting: also prefix with an apostrophe the xlsx cells and headers that
  start with ``+``, ``-``, ``@``, a tab or a carriage return. Off by default. A csv is always neutralized.
* ``FLEXPORT_XLSX_BOOLEAN_LABELS`` setting: write xlsx boolean cells as the translated "Yes" or "No" instead of TRUE
  and FALSE. Off by default.
* ``flexport_import_config --skip-existing`` and ``load_export(..., skip_existing=True)``: leave an existing export
  with the same name on the same model exactly as it is and create only the missing ones, so exports shipped as initial
  data can be loaded at every deploy without undoing what users changed. The report says ``skipped``. It excludes
  ``--replace``.

Changed
~~~~~~~

* Port to Django 6, pandas 3 and WeasyPrint 70. The Django classifier is now 6.0. With WeasyPrint 68 and later the PDF
  step uses the ``URLFetcher`` class (redirects are not followed); older WeasyPrint versions keep using the plain
  callable, with the same ``FLEXPORT_PDF_ALLOWED_PROTOCOLS`` rules.
* Run ``manage.py migrate``: migrations 0019 to 0023 are new. The upload folder of ``ExportTemplate.template`` is now a
  function that reads ``FLEXPORT_PDF_TEMPLATES_PATH`` at upload time, so the migration no longer changes with each
  project setting. ``FieldExport.all_fields_exclude`` is a ``CharField`` of 2000 characters instead of a ``TextField``:
  a longer list of names does not fit any more.
* ``FlexportConfig.default_auto_field`` is ``AutoField``, the key the migrations were written with: a project with
  another ``DEFAULT_AUTO_FIELD`` is no longer asked for a migration of this package.
* WeasyPrint is imported only when a PDF is built.
* A header that starts with ``=`` is neutralized in the xlsx like a cell, unless ``FLEXPORT_XLSX_ALLOW_FORMULAS`` is
  true.

Fixed
~~~~~

* A date-time with a time zone in an xlsx made the whole export fail, because a spreadsheet has no time zones: it is
  now written as local wall time. An empty cell in a date-time column no longer fails either. The other formats keep
  the value as it is.
* A reverse one-to-one relation without its record gave an error instead of empty cells.
* A column with a very long list of excluded fields, stored as a text large object by some databases, made the
  ``DISTINCT`` of the extractor fail.

[26.10.0] 2026-10-15
++++++++++++++++++++

Added
~~~~~

* New configuration screens for exports, on the Django admin and, for projects that serve
  ``django_webix.contrib.admin``, on native Webix screens (``flexport.dwadmin``: ``ExportAdmin``,
  ``ExportTemplateAdmin``, ``StyleExportAdmin``). The Webix screens are optional: a project without django-webix never
  loads them. The project registers them in its own ``dwadmin.py`` and adds the menu entry itself.
* The field of a column is chosen through a search that walks the relation graph lazily, instead of a dropdown that
  enumerated every reachable path (on a corpus of 118 exports the old screen wrote about 107000 options into the page).
  Every field mode is reachable from every node, the root included. The model of an export is chosen in one box that
  carries its application with it.
* Changing the model of an export asks for confirmation and reports how many columns no longer resolve; lowering the
  search depth reports what it hides. A switch next to the page title tells the short way of reading the change form
  from the whole of it.
* Export preview: a link beside the switch shows the first rows the export would write, read back from a real file
  whatever the format. It asks for the permission to view the model it shows.
* ``Export.duplicate()`` and an admin action to duplicate an export. A whole configuration travels between projects as
  a JSON document, through the new commands ``flexport_export_config`` and ``flexport_import_config`` (``--dry-run``,
  ``--replace``), an admin action to write it and a page to read one.
* Cell styles are now applied: the extractor used to hand a raw text column to xlsxwriter, which wants a dictionary.
  Styles have two targets, ``style_field`` for the header and ``style_column`` for the cells, both on the export as a
  default and on the column as an exception. ``StyleExport.default_for`` marks a style as the default for a kind of
  column (read from the data, not from the Django field), so an export that carried no style now comes out formatted.
  Free colours are accepted, and a solid fill carries the chosen colour. ``<name>_styles`` gives a style to each column
  a dictionary property generates, next to ``<name>_keys`` that fixes their order. ``manage.py flexport_init_styles``
  installs twelve styles shipped with the package.
* Settings ``FLEXPORT_DEFAULT_QUERYSET_LIMIT`` (ceiling on the records read when the extractor is called without a
  queryset, default 300; before it was fixed at 300) and ``FLEXPORT_EMPTY_QUERYSET_EXPORTS_ALL`` (see Changed).
* The package ships a test suite and the message catalogues of five of the seven languages are translated; Catalan and
  Greek carry the whole set of entries, filled from the nearest language.
* Migrations 0012 to 0018 are new: run ``manage.py migrate``. A fixture dumped after them does not load on a database
  that has not been migrated.

Changed
~~~~~~~

* ``style_model`` is deprecated: its value is copied into ``style_field`` by the migration.
* The package no longer depends on admintools, not even in its first migration: the colour field uses its own input
  widget and the bundled colorpicker was removed. The context processor ``flexport.context_processors.flexport_prefix``
  and the ``FLEXPORT_VIEWS_PREFIX`` setting were removed: a project that still lists either in its settings has to drop
  it.
* An export downloaded through its url asks for the permission to view the model it writes out, the same question the
  preview already asked: a project that hands those links to people without it must grant ``view_<model>`` where it
  wants them to keep working. An export reached as an admin action is unchanged.
* Running an export from the extraction view with an empty selection no longer writes the whole table: the selection
  stays empty. A project that relied on the old behaviour sets ``FLEXPORT_EMPTY_QUERYSET_EXPORTS_ALL`` to true.
* A cell that starts with ``=`` and an array formula in braces are written as text, not as a formula the spreadsheet
  runs when somebody opens the file. A project that writes formulas on purpose sets ``FLEXPORT_XLSX_ALLOW_FORMULAS`` to
  true.
* A column reads one attribute of one model and no longer walks a dotted chain of its own.
* The file name is a template rendered with the fields of the export instead of the export itself. Every name built out
  of fields, ``{{ self.pk }}`` included, keeps working.
* The change form reads the sheets and the styles once for the whole page instead of once per column (an export of
  twenty seven columns went from 602 queries to 82).
* The sheet and the order of a column are filled in by the form, and the sheet is hidden while the export has one
  sheet.

Fixed
~~~~~

* Two sheets asking for the same name stay two sheets; the first one used to be dropped in silence.
* A sheet with no column no longer sinks the whole extraction.
* Date cells keep the style of their column, which pandas used to overwrite with a number format of its own.
* A format whose library is missing is not offered any more, and ``xls`` (dropped by pandas 2.0) fails with a clear
  message instead of an error from deep inside pandas.
* A column of an export no longer sinks its own page: the inline read the wrong model.
* Importing a configuration document refuses with a message any malformed shape (a json nested thousands of levels
  deep, a wrong type, a missing field, a value longer than its column), instead of an error page; with ``--replace``
  over several exports of the same name the oldest is taken and the others left alone, with a report.
* An html export no longer leaves an empty file behind when its template is missing.

Security
~~~~~~~~

* The endpoints the configuration screens call ask for the permission to change an export, and no longer let any member
  of staff walk every model of the project and list its fields.
* A value that starts with ``=``, and an array formula in braces, are written as text. ``FLEXPORT_XLSX_ALLOW_FORMULAS``
  puts the old behaviour back.
* The html to pdf step no longer follows ``http`` or ``file`` urls, so a document template cannot make the server fetch
  an arbitrary address or read a file off the disk. ``FLEXPORT_PDF_ALLOWED_PROTOCOLS`` says what is allowed and
  defaults to ``{"https", "data"}``.
* A column path such as ``_meta.app_config.models_module.settings.SECRET_KEY`` no longer writes the secret key of the
  project into a cell.
* The file name template can no longer read a record of the database into the name of a downloaded file, the name of
  the shapefile inside the zip cannot walk out of its directory, and ``Content-Disposition`` is quoted and escaped.

[26.8.0] 2026-08-19
+++++++++++++++++++

Changed
~~~~~~~

* Internal changes only (an issue template for the repository).

[26.7.1] 2026-07-29
+++++++++++++++++++

Changed
~~~~~~~

* Updated message catalogues. Internal changes only.

[26.7.0] 2026-07-23
+++++++++++++++++++

Fixed
~~~~~

* Shapefile export (``zip``): the file inside the archive no longer carries a double extension when the download name
  already ends in ``.zip``.

[26.6.0] 2026-06-10
+++++++++++++++++++

Changed
~~~~~~~

* pandas is imported only when an export runs, so importing ``flexport`` is lighter.
* Duplicate column headers in an export no longer abort it with "duplicate verbose field names": the duplicates are
  renamed with a progressive suffix (`` A``, `` B``, ... `` Z``, `` AA``, ...) and the file is produced. A note is
  printed in debug mode.

[26.4.0] 2026-04-15
+++++++++++++++++++

Fixed
~~~~~

* A property that returns a list of dictionaries now produces its columns correctly: the keys were read from the wrong
  object and the rows were never collected, so the export failed.

[26.3.0] 2026-03-02
+++++++++++++++++++

Changed
~~~~~~~

* Updated message catalogues. Internal changes only.

[26.1.0] 2026-02-02
+++++++++++++++++++

Changed
~~~~~~~

* The ``tests`` and ``docs`` packages are no longer installed with the distribution.

[25.12.0] 2025-12-17
++++++++++++++++++++

Changed
~~~~~~~

* Packaging moved from ``setup.py`` and ``requirements.txt`` to ``pyproject.toml``. The package now declares
  ``requires-python >= 3.12`` and unpinned ``Django``, ``pandas`` and ``weasyprint`` dependencies (they were exact
  versions); the classifiers declare Django 5.2 and the GPLv3 license. Python versions older than 3.12 are no longer
  supported.
* ``Export.extractor()`` takes ``debug`` instead of ``show``, and a new ``internal_zip_filename`` that names the
  shapefile inside the zip.
* Added Sphinx documentation sources.

Fixed
~~~~~

* Shapefile export (``zip``): the shapefile is built in a temporary directory and written to the target path or buffer,
  so no stray ``.shp``, ``.dbf`` or ``.cpg`` files are left next to the output.

[25.10.0] 2025-10-07
++++++++++++++++++++

Changed
~~~~~~~

* The export is built in memory: the download view no longer writes a temporary file and ``extractor()`` accepts a path
  or a ``BytesIO`` object. ``FLEXPORT_TEMP_PATH`` is no longer required, and ``Export.get_filepath()`` was removed.
* The extractor function takes ``debug`` instead of ``show``.
* Removed the ``flexport.logging_flexport`` module and its ``.conf`` file, and the internal helpers ``get_model`` and
  ``build_django_paths_fields``. ``appendi_destra`` is now ``add_right``; the ``MODEL`` argument of
  ``get_model_elements`` and related functions is now ``Model``.
* ``flexport/__init__.py`` imported ``django_dal.params`` without declaring django-dal as a dependency, so the package
  needed django-dal installed (removed again in 25.12.0).

Fixed
~~~~~

* The Django admin no longer fails when the ``ContentType`` model is already registered.

[25.2.0] 2025-02-05
+++++++++++++++++++

Changed
~~~~~~~

* The pinned Django version in the requirements went from 5.1.2 to 5.1.5.

Fixed
~~~~~

* KML export works again with geopandas 1.0, whose default engine mixes the dataframe columns with the native KML
  ``name`` and ``description`` attributes: KML is written with the ``fiona`` engine.

[24.12.0] 2024-12-17
++++++++++++++++++++

Changed
~~~~~~~

* Code reformatted and linted (black, isort, flake8); no behavioural changes.

[24.11.0] 2024-11-27
++++++++++++++++++++

Changed
~~~~~~~

* The package pinned exact versions in its requirements: Django 5.1.2, pandas 2.2.3 and weasyprint 62.3 (replacing the
  open ranges). ``setup.py`` no longer imports pip internals.

Fixed
~~~~~

* Excel export with pandas 2: the writer is closed with ``close()`` when ``save()`` no longer exists.

[24.9.0] 2024-09-02
+++++++++++++++++++

Fixed
~~~~~

* Debug output of the extractor printed the wrong variable.

[24.8.0] 2024-08-26
+++++++++++++++++++

Changed
~~~~~~~

* Internal changes only.

[24.4.1] 2024-04-08
+++++++++++++++++++

Fixed
~~~~~

* The help text of ``Export.file_name`` is built with ``format_lazy`` so it translates correctly (migration 0011).

[24.3.1] 2024-03-11
+++++++++++++++++++

Changed
~~~~~~~

* Updated message catalogues. Internal changes only.

[24.3.0] 2024-03-08
+++++++++++++++++++

Changed
~~~~~~~

* Default column headers taken from the verbose name use ``capfirst`` instead of ``capitalize``, so a verbose name that
  already has capitals (for example an acronym) is no longer lowercased; leading and trailing spaces are stripped.

[24.1.0] 2024-01-17
+++++++++++++++++++

Changed
~~~~~~~

* Internal changes only.

[23.5.1] 2023-05-17
+++++++++++++++++++

Fixed
~~~~~

* Excel ``xls`` writer no longer receives the ``options`` argument that pandas dropped.
* The message of an export with duplicate header names had a typo.

[23.5.0] 2023-05-09
+++++++++++++++++++

Fixed
~~~~~

* ``Export.is_enabled()`` always returned True. An export with groups is now enabled only for superusers and members of
  those groups, an export without groups for everybody, and ``request`` became optional. Exports that were visible to
  everybody by mistake are no longer.

[23.4.2] 2023-04-17
+++++++++++++++++++

Changed
~~~~~~~

* Internal changes only.

[23.4.1] 2023-04-04
+++++++++++++++++++

Changed
~~~~~~~

* pandas is limited to versions below 2.0.0 in the requirements.

[23.4.0] 2023-04-04
+++++++++++++++++++

Fixed
~~~~~

* Missing ``import types`` made the attribute list of a model fail.

[23.1.2] 2023-01-27
+++++++++++++++++++

Changed
~~~~~~~

* Updated message catalogues. Internal changes only.

[23.1.1] 2023-01-26
+++++++++++++++++++

Changed
~~~~~~~

* Internal changes only.

[23.1.0] 2022-12-20
+++++++++++++++++++

Added
~~~~~

* The ``get_<field>_display`` methods of a model are offered as exportable attributes, and callable values
  (``functools.partial``) are evaluated when read.

Changed
~~~~~~~

* Packaging and file permissions fixes for newer Ubuntu releases.

[1.0.0] 2022-11-28
++++++++++++++++++

Added
~~~~~

* Configurable data export for Django: an ``Export`` is a database row that names a model, a few sheets and a list of
  columns; the package walks the relations up to a chosen depth, flattens what it finds (fields, properties, dictionary
  and list values) and writes a file.
* File types: Excel (``xlsx``, ``xls``), PDF (through WeasyPrint and uploaded HTML templates), HTML, and geographic
  formats (Shapefile in a zip, KML, GML, GPX, GPKG, GeoJSON) through geopandas.
* Cell styles (fonts, borders, patterns, colours and number formats) for Excel exports, and a style for each header.
* Django admin integration: configuration of exports, sheets and columns, an export action added to the admin lists of
  the models, restriction of an export to groups, and the extraction url.
* The file name is a template (for example with the date) and the list filters of the changelist are applied when
  django-filtersmerger is installed.
* Message catalogues for English, Italian, German, Spanish, French, Catalan and Greek. Python 3 and Django 1.11 or
  later.
