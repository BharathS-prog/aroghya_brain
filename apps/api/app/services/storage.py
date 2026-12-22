"""Supabase Storage helpers: upload documents and create signed URLs."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from ..supabase import SupabaseGateway

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoredObject:
    bucket: str
    path: str
    full_path: str


class StorageService:
    def __init__(self, gateway: SupabaseGateway, bucket: str, signed_url_ttl: int) -> None:
        self._gateway = gateway
        self._bucket = bucket
        # Never sign a URL for longer than five minutes.
        self._signed_url_ttl = max(1, min(int(signed_url_ttl), 300))

    async def upload_document(
        self,
        *,
        family_id: str,
        member_id: str,
        extension: str,
        data: bytes,
        content_type: str,
    ) -> StoredObject:
        ext = extension.lower().lstrip(".")
        object_path = f"{family_id}/{member_id}/{uuid4()}.{ext}"
        await self._gateway.upload_object(self._bucket, object_path, data, content_type)
        return StoredObject(
            bucket=self._bucket,
            path=object_path,
            full_path=f"{self._bucket}/{object_path}",
        )

    async def signed_url(self, source_file_path: str) -> str:
        path = source_file_path
        prefix = f"{self._bucket}/"
        if path.startswith(prefix):
            path = path[len(prefix) :]
        return await self._gateway.create_signed_url(self._bucket, path, self._signed_url_ttl)

    async def delete(self, source_file_path: str) -> bool:
        """Delete one stored object. Returns True when the delete call succeeded."""
        path = source_file_path
        prefix = f"{self._bucket}/"
        if path.startswith(prefix):
            path = path[len(prefix) :]
        try:
            await self._gateway.delete_object(self._bucket, path)
        except Exception as exc:  # noqa: BLE001 - cleanup must not mask the real error
            logger.warning("Could not delete stored object: %s", type(exc).__name__)
            return False
        return True
