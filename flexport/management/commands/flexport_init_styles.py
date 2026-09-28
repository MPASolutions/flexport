"""Install the styles the package ships with, without touching the ones already there."""

from django.core.management.base import BaseCommand
from django.db import transaction

from flexport.models import StyleExport
from flexport.styles import DEFAULT_STYLES

# which shipped style stands for which kind of column, when asked for it. The
# money and percentage ones are left out on purpose: they say what a number
# means, and no reader wants every decimal of every export turned into euros.
DEFAULT_FOR_CODE = {
    "header": "header",
    "text": "text",
    "integer": "integer",
    "decimal2": "decimal",
    "date": "date",
    "datetime": "datetime",
}


class Command(BaseCommand):
    help = "Install or refresh the styles shipped with flexport."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Say what would change and stop.")
        parser.add_argument(
            "--overwrite", action="store_true", help="Also bring the shipped styles already installed up to date."
        )
        parser.add_argument(
            "--set-defaults",
            action="store_true",
            help="Also let the shipped styles stand for their kind of column, where no style stands for it yet.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        overwrite = options["overwrite"]
        set_defaults = options["set_defaults"]
        created = updated = skipped = marked = 0

        with transaction.atomic():
            for definition in DEFAULT_STYLES:
                values = dict(definition)
                code = values.pop("code")
                name = values["name"]
                values["is_builtin"] = True

                existing = StyleExport.objects.filter(code=code).first()
                if existing is None and StyleExport.objects.filter(name=name).exists():
                    # a style of the same name already exists and is not ours
                    skipped += 1
                    self.stdout.write("skipped %s: a style with this name already exists" % name)
                    continue

                if existing is None:
                    created += 1
                    if not dry_run:
                        StyleExport.objects.create(code=code, **values)
                elif overwrite:
                    updated += 1
                    if not dry_run:
                        for key, value in values.items():
                            setattr(existing, key, value)
                        existing.save()
                else:
                    skipped += 1

            if set_defaults:
                taken = set(StyleExport.objects.exclude(default_for="").values_list("default_for", flat=True))
                for code, kind in DEFAULT_FOR_CODE.items():
                    if kind in taken:
                        continue
                    style = StyleExport.objects.filter(code=code).first()
                    if style is None:
                        continue
                    marked += 1
                    taken.add(kind)
                    if not dry_run:
                        style.default_for = kind
                        style.save()

            if dry_run:
                transaction.set_rollback(True)

        message = "%s: %d created, %d updated, %d left alone" % (
            "would be" if dry_run else "done",
            created,
            updated,
            skipped,
        )
        if set_defaults:
            message += ", %d standing for a kind of column" % marked
        self.stdout.write(self.style.SUCCESS(message))
