"""
Pluggable Document Storage Adapter (Free-Tier Neon BYTEA -> Drop-In Enterprise NAS / S3 / R2).

Menyiapkan batas antarmuka bersih antara logika aplikasi dan media biner PDF/gambar:
- Mode Free Saat Ini (`STORAGE_BACKEND=database`): biner PDF tersimpan di PostgreSQL BYTEA
  (`dokumen.isi`) terkompresi <= 250 KB.
- Mode On-Premise PLN (`STORAGE_BACKEND=local_fs`): menyimpan biner ter-shard per SHA-256
  ke folder/NAS terpasang (`STORAGE_NAS_DIR`, mis. Synology NAS).
- Mode Cloud Enterprise (`STORAGE_BACKEND=s3`): mengunggah ke AWS S3 / Cloudflare R2 / MinIO
  dan menghasilkan Presigned URL sementara saat diunduh, tanpa memuat biner ke DB relasional.
"""

from __future__ import annotations

import hashlib
import os
import threading
from abc import ABC, abstractmethod
from typing import Optional


class DocumentStorageAdapter(ABC):
    name: str = "abstract"

    @abstractmethod
    def put_bytes(self, object_key: str, content: bytes, content_type: str = "application/pdf") -> str:
        ...

    @abstractmethod
    def get_bytes(self, object_key: str) -> Optional[bytes]:
        ...

    @abstractmethod
    def delete(self, object_key: str) -> None:
        ...

    def get_presigned_url(self, object_key: str, expires_in: int = 300) -> Optional[str]:
        return None


class DatabaseByteaStorageAdapter(DocumentStorageAdapter):
    """Adapter aktif Free-Tier: metadata & biner berada dalam satu transaksi PostgreSQL."""

    name = "database_bytea"

    def put_bytes(self, object_key: str, content: bytes, content_type: str = "application/pdf") -> str:
        return object_key

    def get_bytes(self, object_key: str) -> Optional[bytes]:
        return None  # dibaca langsung dari kolom `isi` tabel `dokumen`

    def delete(self, object_key: str) -> None:
        return None


class LocalFilesystemStorageAdapter(DocumentStorageAdapter):
    """Adapter On-Premise / Synology NAS mounted directory dengan path-traversal guard."""

    name = "local_filesystem_nas"

    def __init__(self, base_dir: str) -> None:
        self.base_dir = os.path.realpath(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _resolve(self, object_key: str) -> str:
        digest = hashlib.sha256(object_key.encode("utf-8")).hexdigest()
        shard_dir = os.path.join(self.base_dir, digest[:2], digest[2:4])
        os.makedirs(shard_dir, exist_ok=True)
        safe_leaf = os.path.basename(object_key).replace("..", "")
        target = os.path.realpath(os.path.join(shard_dir, f"{digest}_{safe_leaf}"))
        if not target.startswith(self.base_dir + os.sep):
            raise ValueError("Path traversal terdeteksi pada object_key.")
        return target

    def put_bytes(self, object_key: str, content: bytes, content_type: str = "application/pdf") -> str:
        path = self._resolve(object_key)
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(content)
        os.replace(tmp, path)
        return os.path.relpath(path, self.base_dir)

    def get_bytes(self, object_key: str) -> Optional[bytes]:
        full = os.path.realpath(os.path.join(self.base_dir, object_key))
        if not full.startswith(self.base_dir + os.sep) or not os.path.isfile(full):
            return None
        with open(full, "rb") as fh:
            return fh.read()

    def delete(self, object_key: str) -> None:
        full = os.path.realpath(os.path.join(self.base_dir, object_key))
        if full.startswith(self.base_dir + os.sep) and os.path.isfile(full):
            os.remove(full)


class S3CompatibleStorageAdapter(DocumentStorageAdapter):
    """Adapter Enterprise Object Storage (AWS S3 / Cloudflare R2 / MinIO on-premise)."""

    name = "s3_compatible"

    def __init__(self, bucket: str, endpoint_url: Optional[str] = None, region: str = "ap-southeast-1") -> None:
        import boto3  # type: ignore

        self.bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region,
        )

    def put_bytes(self, object_key: str, content: bytes, content_type: str = "application/pdf") -> str:
        self._s3.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=content,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return object_key

    def get_bytes(self, object_key: str) -> Optional[bytes]:
        resp = self._s3.get_object(Bucket=self.bucket, Key=object_key)
        return resp["Body"].read()

    def delete(self, object_key: str) -> None:
        self._s3.delete_object(Bucket=self.bucket, Key=object_key)

    def get_presigned_url(self, object_key: str, expires_in: int = 300) -> Optional[str]:
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=max(30, min(900, int(expires_in))),
        )


_STORAGE_LOCK = threading.Lock()
_ACTIVE_STORAGE: Optional[DocumentStorageAdapter] = None


def get_storage_backend() -> DocumentStorageAdapter:
    global _ACTIVE_STORAGE
    if _ACTIVE_STORAGE is not None:
        return _ACTIVE_STORAGE
    with _STORAGE_LOCK:
        if _ACTIVE_STORAGE is not None:
            return _ACTIVE_STORAGE
        mode = (os.getenv("STORAGE_BACKEND") or "database").strip().lower()
        if mode == "s3" and os.getenv("S3_BUCKET"):
            try:
                _ACTIVE_STORAGE = S3CompatibleStorageAdapter(
                    bucket=os.environ["S3_BUCKET"].strip(),
                    endpoint_url=os.getenv("S3_ENDPOINT_URL"),
                    region=os.getenv("S3_REGION", "ap-southeast-1"),
                )
                return _ACTIVE_STORAGE
            except Exception:
                pass
        elif mode == "local_fs" and os.getenv("STORAGE_NAS_DIR"):
            _ACTIVE_STORAGE = LocalFilesystemStorageAdapter(os.environ["STORAGE_NAS_DIR"].strip())
            return _ACTIVE_STORAGE
        _ACTIVE_STORAGE = DatabaseByteaStorageAdapter()
        return _ACTIVE_STORAGE
