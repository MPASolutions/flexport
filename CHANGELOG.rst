=========
Changelog
=========

26.7.1
======

Configuration screens
---------------------

* the field of a column is chosen through a search that walks the relation
  graph lazily, instead of a dropdown that enumerated every reachable path.
  On a corpus of 118 exports the old screen built 3953 paths per call and wrote
  about 107000 options into the page;
* every field mode is reachable from every node, the root included, and it is
  offered before the leaves of that node instead of after them;
* the model of an export is chosen in one box that carries its application with
  it. The application is no longer asked: it is written by the form;
* changing the model asks for a confirmation, because every column is a path
  that starts from it, and reports afterwards how many columns no longer
  resolve. Lowering the search depth reports what it hides and nothing more:
  those columns are still exported;
* the exclusions and the styles of a column live in a panel that opens under
  its row, which brought the row from 120 to 34 pixels. The exclusion line
  only shows in every field mode, where the extractor reads it;
* a switch next to the page title tells the short way of reading the change
  form from the whole of it, and the document template follows the file type;
* the header input shows the name the extractor would write as its placeholder,
  instead of filling itself in;
* an export can be duplicated, and a whole configuration travels between
  projects as a JSON document, through two commands, an admin action for
  writing it and a page of its own for reading one;
* a link beside the switch shows the first rows the export would write, read
  back from a real file whatever format the export is configured for. The list
  offers the same look in place of the old link, which ran the extraction over
  every record of the model at one click;
* the sheet and the order of a column are filled in by the form. They are both
  hidden, and refusing a row over them used to put "this field is required"
  under a field nobody could see.

Styles
------

* the styles are applied: the extractor used to hand a raw text column to
  xlsxwriter, which wants a dictionary;
* two targets instead of one, ``style_field`` for the header and
  ``style_column`` for the cells, both on the export as a default and on the
  column as an exception. ``style_model`` is deprecated and its value is copied
  into ``style_field`` by the migration;
* ``StyleExport.default_for`` marks a style as the default for a kind of
  column, which is read off the data and not off the Django field. An export
  that carried no style begins to come out formatted;
* ``<name>_styles`` gives a style to each column a dictionary property
  generates, alongside the ``<name>_keys`` that fixes their order;
* twelve styles ship with the package, installed by ``flexport_init_styles``.

Extraction
----------

* a dictionary property whose keys change from one record to the next no longer
  ends the export with a length mismatch: the columns are the union of what the
  records bring, and a missing cell stays empty;
* date cells keep the style of their column, which pandas used to overwrite
  with a number format of its own;
* a solid fill carries the chosen colour and not the foreground white the model
  defaults to, and choosing a background colour implies a solid fill;
* a format whose library is missing is not offered any more, and the failure of
  ``xls`` says what happened instead of surfacing from deep inside pandas.

Package
-------

* the package no longer depends on admintools, not even in its first migration,
  and the context processor it used to install has been removed. A project that
  still lists ``flexport.context_processors.flexport_prefix`` or
  ``FLEXPORT_VIEWS_PREFIX`` in its settings has to drop both;
* five of the seven message catalogues are translated. Catalan and Greek carry
  the whole set of entries, filled from the nearest language, and are waiting
  for somebody who speaks them;
* a test suite covers the package;
* a column reads one attribute of one model and no longer walks a dotted chain
  of its own: a path such as ``_meta.app_config.models_module.settings
  .SECRET_KEY`` used to write the secret key of the project into a cell;
* the preview asks for the permission to view the model it shows, and not only
  the one to read the export;
* two sheets asking for the same name stay two sheets: the workbook cannot hold
  both under one name, and the first one used to be dropped in silence;
* a sheet with no column no longer sinks the whole extraction, which is the
  state of every export the moment it is created.

Security
--------

* an export reached through its url carries no selection, so it writes the whole
  table: that now asks for the permission to view the model it exports, the same
  question the preview screen already asked. An export reached as an action is
  unchanged, because there the rows come from a list that has already decided
  what the user may see;
* the endpoints the configuration screens call ask for the permission to change
  an export, and no longer let any member of staff walk every model of the
  project and list its fields;
* a value that starts with ``=``, and an array formula in braces, are written as
  text and no longer as a formula the spreadsheet runs when somebody opens the
  file. ``FLEXPORT_XLSX_ALLOW_FORMULAS`` puts the old behaviour back for a
  project that writes formulas on purpose;
* the html to pdf step no longer follows ``http`` or ``file`` urls, so a document
  template cannot make the server fetch an address of its own choosing or read a
  file off the disk. ``FLEXPORT_PDF_ALLOWED_PROTOCOLS`` says what is allowed,
  and defaults to https and data;
* the file name is a template, and it is rendered with the fields of the export
  instead of the export itself: a name such as
  ``{{ self.model.model_class.objects.first }}`` used to write a record of the
  database into the name of a downloaded file. Every name built out of fields,
  ``{{ self.pk }}`` included, keeps working;
* the name of the shapefile inside the zip cannot walk out of its directory any
  more;
* ``Content-Disposition`` is quoted and escaped, so a name holding a space or a
  quote no longer produces a different header from the one intended.

Robustness
----------

* a configuration document is read and checked in one place, and every shape it
  can have comes back as a refusal instead of an error page: a json nested
  thousands of levels deep, a dictionary where a number was expected, a missing
  required field, a value longer than the column that holds it. That last one
  used to pass on SQLite and break on Postgres, which is to say it was invisible
  in the tests and visible in production;
* importing with "replace" over two exports of the same name always takes the
  oldest and says how many others it left alone, instead of choosing one of them
  without saying which;
* a column of an export no longer sinks its own page: the inline read the wrong
  model and the change form answered with an error;
* the change form reads the sheets and the styles once for the whole page
  instead of once per column: an export of twenty seven columns went from 602
  queries to 82;
* an html export no longer leaves an empty file behind when its template is
  missing.

Configuration screens
---------------------

* the Webix screens say what a change of model or of depth did to the columns,
  which until now only the Django screens did although both read the counts from
  the same place;
* a column that exports every field of a model refuses a heading typed by hand
  in both screens: such a column takes one heading per attribute from the model,
  and the one typed here was saved and never read;
* the sheet of a column is out of sight while the export has one sheet, in the
  Webix screens as it already was in the Django ones.

Upgrading
---------

Run the migrations. A fixture dumped after them does not load on a database
that has not been migrated.

Two changes are visible from outside. An export downloaded through its url now
asks for the permission to view the model it writes out: a project that hands
those links to people without it grants ``view_<model>`` where it wants them to
keep working. And a cell that starts with ``=`` reaches the spreadsheet as text:
a project that meant it as a formula sets ``FLEXPORT_XLSX_ALLOW_FORMULAS`` to
true.
