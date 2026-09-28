"""Write the configuration of an export as a portable document."""

import json

from django.core.management.base import BaseCommand, CommandError

from flexport.config_io import dump_export
from flexport.models import Export


class Command(BaseCommand):
    help = "Write the configuration of an export as JSON."

    def add_arguments(self, parser):
        parser.add_argument("export_id", type=int)
        parser.add_argument("-o", "--output", help="File to write, standard output otherwise.")

    def handle(self, *args, **options):
        export = Export.objects.filter(pk=options["export_id"]).first()
        if export is None:
            raise CommandError("No export with id %s." % options["export_id"])

        document = json.dumps(dump_export(export), indent=1, ensure_ascii=False, default=str)
        if options["output"]:
            with open(options["output"], "w") as handle:
                handle.write(document)
            self.stdout.write(self.style.SUCCESS("written to %s" % options["output"]))
        else:
            self.stdout.write(document)
