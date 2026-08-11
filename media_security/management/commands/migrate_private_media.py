import os

from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Copy legacy sensitive files from public storage into private storage."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--delete-source", action="store_true")
        parser.add_argument("--limit", type=int, default=1000)

    def handle(self, *args, **options):
        if options["delete_source"] and not options["apply"]:
            raise CommandError("--delete-source requires --apply")

        from artists.models import ArtistApplication, PortfolioItemMedia
        from dispute.models import DisputeEvidence
        from users.models import UserAccount

        specifications = {
            UserAccount: (
                "doc_image1", "doc_image2", "doc_image3", "doc_image4", "doc_image5",
                "business_permit", "government_id", "government_id_back",
            ),
            ArtistApplication: (
                "sample_video1", "sample_video2", "sample_video3",
                "award_image1", "award_image2", "award_image3", "front_id", "back_id",
            ),
            PortfolioItemMedia: ("file",),
            DisputeEvidence: ("file",),
        }
        source_storage = storages["default"]
        destination_storage = storages["private"]
        limit = max(1, options["limit"])
        discovered = migrated = missing = 0

        for model, field_names in specifications.items():
            for instance in model.objects.order_by("pk").iterator():
                for field_name in field_names:
                    name = getattr(instance, field_name).name
                    if not name or destination_storage.exists(name):
                        continue
                    if discovered >= limit:
                        break
                    discovered += 1
                    if not source_storage.exists(name):
                        missing += 1
                        self.stderr.write(f"Missing {model._meta.label}.{field_name}: {name}")
                        continue
                    field = model._meta.get_field(field_name)
                    new_name = field.generate_filename(instance, os.path.basename(name))
                    self.stdout.write(f"{model._meta.label}.{field_name}: {name} -> {new_name}")
                    if not options["apply"]:
                        continue
                    with source_storage.open(name, "rb") as source:
                        stored_name = destination_storage.save(new_name, source)
                    model.objects.filter(pk=instance.pk).update(**{field_name: stored_name})
                    migrated += 1
                    if options["delete_source"]:
                        source_storage.delete(name)
                if discovered >= limit:
                    break
            if discovered >= limit:
                break

        mode = "Migrated" if options["apply"] else "Dry run found"
        self.stdout.write(
            self.style.SUCCESS(
                f"{mode} {migrated if options['apply'] else discovered} file(s); "
                f"{missing} source file(s) missing."
            )
        )
