"""Idempotently migrate DB-referenced local media files to Supabase Storage.

Preserves exact object keys (e.g. profile_pictures/..., post_images/...), skips
files that already exist in Supabase Storage to avoid duplicates, and leaves
local files under MEDIA_ROOT untouched.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

from accounts.models import StudentProfile
from posts.models import Post


class Command(BaseCommand):
    help = "Migrate DB-referenced local media files to Supabase Storage."

    def handle(self, *args, **options):
        media_root = Path(settings.MEDIA_ROOT)
        refs: list[tuple[str, str]] = []

        for profile in (
            StudentProfile.objects.exclude(profile_picture="")
            .exclude(profile_picture__isnull=True)
            .order_by("id")
        ):
            refs.append((f"StudentProfile#{profile.id}", profile.profile_picture.name))

        for post in (
            Post.objects.exclude(image="")
            .exclude(image__isnull=True)
            .order_by("id")
        ):
            refs.append((f"Post#{post.id}", post.image.name))

        if not refs:
            self.stdout.write("No DB-referenced media files found.")
            return

        uploaded = 0
        skipped = 0
        missing = 0

        for label, key in refs:
            local_path = media_root / key.replace("/", Path("/").anchor or "/")
            local_path = media_root.joinpath(*key.replace("\\", "/").split("/"))
            if not local_path.is_file():
                self.stderr.write(f"[MISSING LOCAL] {label}: {local_path}")
                missing += 1
                continue

            if default_storage.exists(key):
                self.stdout.write(f"[SKIP EXISTS] {label}: {key}")
                skipped += 1
                continue

            content_type, _ = mimetypes.guess_type(str(local_path))
            data = local_path.read_bytes()
            default_storage.upload_bytes(key, data, content_type=content_type)
            self.stdout.write(
                self.style.SUCCESS(f"[UPLOADED] {label}: {key} ({len(data)} bytes)")
            )
            uploaded += 1

        self.stdout.write(
            f"Summary: uploaded={uploaded}, skipped={skipped}, missing={missing}"
        )
