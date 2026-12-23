"""Django-compatible Supabase Storage backend using the Supabase Storage REST API.

All server-side requests authenticate with SUPABASE_SERVICE_ROLE_KEY from environment
variables. Public buckets return direct public URLs; private buckets return
time-limited signed URLs.
"""

from __future__ import annotations

import mimetypes
from io import BytesIO
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile, File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


def _normalize_path(name: str) -> str:
    """Normalize storage paths to clean POSIX object keys."""
    return name.replace("\\", "/").lstrip("/")


def _quote_path(name: str) -> str:
    return quote(_normalize_path(name), safe="/")


@deconstructible
class SupabaseStorage(Storage):
    """Base Django Storage backend backed by a Supabase Storage bucket."""

    def __init__(
        self,
        bucket: str | None = None,
        is_public: bool = True,
        signed_url_ttl: int | None = None,
        timeout: int = 30,
    ):
        self.bucket = bucket
        self.is_public = is_public
        self.signed_url_ttl = signed_url_ttl
        self.timeout = timeout

    @property
    def _base_url(self) -> str:
        url = getattr(settings, "SUPABASE_URL", "").rstrip("/")
        if not url:
            raise ImproperlyConfigured("SUPABASE_URL is not configured.")
        return url

    @property
    def _service_key(self) -> str:
        key = getattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
        if not key:
            raise ImproperlyConfigured("SUPABASE_SERVICE_ROLE_KEY is not configured.")
        return key

    @property
    def _ttl(self) -> int:
        if self.signed_url_ttl is not None:
            return self.signed_url_ttl
        return int(getattr(settings, "SUPABASE_SIGNED_URL_TTL", 3600))

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_key}",
            "apikey": self._service_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def _resolve_bucket(self, name: str) -> tuple[str, bool]:
        """Return (bucket_name, is_public) for a given object key."""
        if self.bucket:
            return self.bucket, self.is_public
        raise ImproperlyConfigured("No Supabase Storage bucket specified.")

    def _guess_content_type(self, name: str, content: File) -> str:
        ct = getattr(content, "content_type", None)
        if ct:
            ct = ct.split(";")[0].strip().lower()
            audio_aliases = {
                "audio/mp3": "audio/mpeg",
                "audio/m4a": "audio/x-m4a",
                "audio/x-wav": "audio/wav",
                "audio/wave": "audio/wav",
                "audio/opus": "audio/ogg",
                "application/ogg": "audio/ogg",
            }
            if _normalize_path(name).startswith("voice_messages/") and ct == "video/webm":
                return "audio/webm"
            return audio_aliases.get(ct, ct)
        guessed, _ = mimetypes.guess_type(name)
        return guessed or "application/octet-stream"

    def _save(self, name: str, content: File) -> str:
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        content_type = self._guess_content_type(key, content)

        if hasattr(content, "seek"):
            content.seek(0)
        data = content.read()
        if isinstance(data, str):
            data = data.encode("utf-8")

        endpoint = f"{self._base_url}/storage/v1/object/{bucket}/{_quote_path(key)}"
        resp = requests.post(
            endpoint,
            data=data,
            headers=self._headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "false",
                }
            ),
            timeout=self.timeout,
        )
        if not resp.ok:
            raise IOError(
                f"Supabase Storage upload failed for '{bucket}/{key}' "
                f"(HTTP {resp.status_code}): {resp.text}"
            )
        return key

    def upload_bytes(
        self,
        name: str,
        data: bytes,
        content_type: str | None = None,
        upsert: bool = False,
    ) -> str:
        """Direct helper for uploading raw bytes (e.g., migrations/idempotent sync)."""
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        if not content_type:
            content_type, _ = mimetypes.guess_type(key)
        content_type = content_type or "application/octet-stream"

        endpoint = f"{self._base_url}/storage/v1/object/{bucket}/{_quote_path(key)}"
        resp = requests.post(
            endpoint,
            data=data,
            headers=self._headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "true" if upsert else "false",
                }
            ),
            timeout=self.timeout,
        )
        if not resp.ok:
            raise IOError(
                f"Supabase Storage upload failed for '{bucket}/{key}' "
                f"(HTTP {resp.status_code}): {resp.text}"
            )
        return key

    def _open(self, name: str, mode: str = "rb") -> File:
        key = _normalize_path(name)
        bucket, is_public = self._resolve_bucket(key)
        if is_public:
            endpoint = f"{self._base_url}/storage/v1/object/public/{bucket}/{_quote_path(key)}"
            resp = requests.get(endpoint, timeout=self.timeout)
        else:
            endpoint = f"{self._base_url}/storage/v1/object/authenticated/{bucket}/{_quote_path(key)}"
            resp = requests.get(endpoint, headers=self._headers(), timeout=self.timeout)
        if not resp.ok:
            raise FileNotFoundError(
                f"Supabase Storage object not found: '{bucket}/{key}' (HTTP {resp.status_code})"
            )
        return ContentFile(BytesIO(resp.content).getvalue(), name=key)

    def delete(self, name: str) -> None:
        if not name:
            return
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        endpoint = f"{self._base_url}/storage/v1/object/{bucket}"
        resp = requests.delete(
            endpoint,
            json={"prefixes": [key]},
            headers=self._headers({"Content-Type": "application/json"}),
            timeout=self.timeout,
        )
        # Treat 404 as already deleted
        if not resp.ok and resp.status_code != 404:
            raise IOError(
                f"Supabase Storage delete failed for '{bucket}/{key}' "
                f"(HTTP {resp.status_code}): {resp.text}"
            )

    def exists(self, name: str) -> bool:
        if not name:
            return False
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        endpoint = f"{self._base_url}/storage/v1/object/info/authenticated/{bucket}/{_quote_path(key)}"
        resp = requests.get(endpoint, headers=self._headers(), timeout=self.timeout)
        if resp.status_code == 200:
            return True
        if resp.status_code in (400, 404):
            return False
        # Fallback for Supabase variants: HEAD authenticated object
        head = requests.head(
            f"{self._base_url}/storage/v1/object/authenticated/{bucket}/{_quote_path(key)}",
            headers=self._headers(),
            timeout=self.timeout,
        )
        return head.status_code == 200

    def size(self, name: str) -> int:
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        endpoint = f"{self._base_url}/storage/v1/object/info/authenticated/{bucket}/{_quote_path(key)}"
        resp = requests.get(endpoint, headers=self._headers(), timeout=self.timeout)
        if resp.ok:
            data = resp.json()
            if "size" in data and data["size"] is not None:
                return int(data["size"])
            meta = data.get("metadata") or {}
            if "size" in meta:
                return int(meta["size"])
        head = requests.head(
            f"{self._base_url}/storage/v1/object/authenticated/{bucket}/{_quote_path(key)}",
            headers=self._headers(),
            timeout=self.timeout,
        )
        if head.ok and "Content-Length" in head.headers:
            return int(head.headers["Content-Length"])
        raise FileNotFoundError(f"Cannot determine size for '{bucket}/{key}'.")

    def create_signed_url(self, name: str, expires_in: int | None = None) -> str:
        """Generate a time-limited signed URL for a private (or public) object."""
        key = _normalize_path(name)
        bucket, _ = self._resolve_bucket(key)
        ttl = self._ttl if expires_in is None else int(expires_in)
        endpoint = f"{self._base_url}/storage/v1/object/sign/{bucket}/{_quote_path(key)}"
        resp = requests.post(
            endpoint,
            json={"expiresIn": ttl},
            headers=self._headers({"Content-Type": "application/json"}),
            timeout=self.timeout,
        )
        if not resp.ok:
            raise IOError(
                f"Failed to create signed URL for '{bucket}/{key}' "
                f"(HTTP {resp.status_code}): {resp.text}"
            )
        signed_path = resp.json().get("signedURL") or resp.json().get("signedUrl")
        if not signed_path:
            raise IOError(f"Unexpected signed URL response: {resp.text}")
        if signed_path.startswith("http"):
            return signed_path
        if not signed_path.startswith("/storage/v1"):
            signed_path = f"/storage/v1{signed_path}"
        return f"{self._base_url}{signed_path}"

    def url(self, name: str) -> str:
        key = _normalize_path(name)
        bucket, is_public = self._resolve_bucket(key)
        if is_public:
            return f"{self._base_url}/storage/v1/object/public/{bucket}/{_quote_path(key)}"
        return self.create_signed_url(key)


@deconstructible
class RoutedSupabaseStorage(SupabaseStorage):
    """Default Django storage that routes object keys to their dedicated bucket.

    This preserves existing model fields and requires zero database migrations.
    """

    def _resolve_bucket(self, name: str) -> tuple[str, bool]:
        key = _normalize_path(name)
        buckets = getattr(settings, "SUPABASE_BUCKETS", {})
        if key.startswith("profile_pictures/"):
            return buckets.get("profile_pictures", "profile-pictures"), True
        if key.startswith("post_images/") or key.startswith("post_media/"):
            return buckets.get("post_media", "post-media"), True
        if key.startswith("chat_attachments/"):
            return buckets.get("chat_attachments", "chat-attachments"), False
        if key.startswith("voice_messages/"):
            return buckets.get("voice_messages", "voice-messages"), False
        # Default fallback to public post-media bucket
        return buckets.get("post_media", "post-media"), True


@deconstructible
class ProfilePictureStorage(SupabaseStorage):
    def __init__(self, **kwargs):
        buckets = getattr(settings, "SUPABASE_BUCKETS", {})
        super().__init__(
            bucket=buckets.get("profile_pictures", "profile-pictures"),
            is_public=True,
            **kwargs,
        )


@deconstructible
class PostMediaStorage(SupabaseStorage):
    def __init__(self, **kwargs):
        buckets = getattr(settings, "SUPABASE_BUCKETS", {})
        super().__init__(
            bucket=buckets.get("post_media", "post-media"),
            is_public=True,
            **kwargs,
        )


@deconstructible
class ChatAttachmentStorage(SupabaseStorage):
    def __init__(self, **kwargs):
        buckets = getattr(settings, "SUPABASE_BUCKETS", {})
        super().__init__(
            bucket=buckets.get("chat_attachments", "chat-attachments"),
            is_public=False,
            **kwargs,
        )


@deconstructible
class VoiceMessageStorage(SupabaseStorage):
    def __init__(self, **kwargs):
        buckets = getattr(settings, "SUPABASE_BUCKETS", {})
        super().__init__(
            bucket=buckets.get("voice_messages", "voice-messages"),
            is_public=False,
            **kwargs,
        )
