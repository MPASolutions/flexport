"""Build an export from a portable configuration document."""

import json

from django.core.management.base import BaseCommand, CommandError

from flexport.config_io import inspect_document, load_export


class Command(BaseCommand):
    help = "Read an export configuration from JSON."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--dry-run", action="store_true", help="Report what would happen and stop.")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--replace", action="store_true", help="Reuse the export with the same name instead of adding one."
        )
        mode.add_argument(
            "--skip-existing",
            action="store_true",
            help="Leave alone an export with the same name on the same model instead of adding one.",
        )

    def handle(self, *args, **options):
        try:
            with open(options["path"]) as handle:
                document = json.load(handle)
        except (OSError, ValueError) as error:
            raise CommandError("The file could not be read: %s" % error)

        if options["dry_run"]:
            report = inspect_document(document)
            for error in report["errors"]:
                self.stdout.write(self.style.ERROR(str(error)))
            for warning in report["warnings"]:
                self.stdout.write(self.style.WARNING(str(warning)))
            self.stdout.write("would create %d sheets and %d columns" % (report["sheets"], report["fields"]))
            return

        try:
            export, report = load_export(document, replace=options["replace"], skip_existing=options["skip_existing"])
        except ValueError as error:
            raise CommandError(str(error))
        for warning in report["warnings"]:
            self.stdout.write(self.style.WARNING(str(warning)))
        if report["skipped"]:  # the warnings above already say so
            return
        self.stdout.write(self.style.SUCCESS("export %s ready (id %s)" % (export.action_name, export.pk)))
