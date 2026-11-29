# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - ADAPTER STORAGE DOKUMEN
# FUNGSI          : Abstraksi DocumentStorageAdapter memisahkan biner PDF/gambar
#                   antara PostgreSQL BYTEA (Free-Tier), filesystem NAS lokal
#                   (on-premise), dan object storage S3/R2/MinIO (Enterprise).
# CARI            : [CARI: storage backend, adapter dokumen, NAS lokal, S3 R2, BYTEA, get_storage_backend]
# TITIK UBAH UTAMA: DocumentStorageAdapter, DatabaseByteaStorageAdapter, LocalFilesystemStorageAdapter, S3CompatibleStorageAdapter, get_storage_backend
# ============================================================================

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


# Kontrak antarmuka penyimpanan biner dokumen (BYTEA DB, NAS lokal, atau S3/R2)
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
_ACTIVE_STORAGE_SIG: Optional[tuple] = None


def reset_storage_backend() -> None:
    """Reset singleton cache (terutama untuk unit test saat env berubah)."""
    global _ACTIVE_STORAGE, _ACTIVE_STORAGE_SIG
    with _STORAGE_LOCK:
        _ACTIVE_STORAGE = None
        _ACTIVE_STORAGE_SIG = None


def _build_storage_for_mode(mode: str) -> DocumentStorageAdapter:
    from config.settings import settings

    norm = (mode or "").strip().lower()
    if norm in ("s3", "s3_compatible") and settings.s3_bucket:
        try:
            return S3CompatibleStorageAdapter(
                bucket=settings.s3_bucket,
                endpoint_url=settings.s3_endpoint_url,
                region=settings.s3_region,
            )
        except Exception:
            pass
    elif norm in ("local_fs", "local_filesystem_nas") and settings.storage_nas_dir:
        return LocalFilesystemStorageAdapter(settings.storage_nas_dir)
    return DatabaseByteaStorageAdapter()


# Mengembalikan singleton DocumentStorageAdapter sesuai konfigurasi STORAGE_BACKEND aktif
def get_storage_backend() -> DocumentStorageAdapter:
    global _ACTIVE_STORAGE, _ACTIVE_STORAGE_SIG
    from config.settings import settings

    sig = (
        settings.storage_backend,
        settings.storage_nas_dir,
        settings.s3_bucket,
        settings.s3_endpoint_url,
        settings.s3_region,
    )
    if _ACTIVE_STORAGE is not None and _ACTIVE_STORAGE_SIG == sig:
        return _ACTIVE_STORAGE
    with _STORAGE_LOCK:
        if _ACTIVE_STORAGE is not None and _ACTIVE_STORAGE_SIG == sig:
            return _ACTIVE_STORAGE
        _ACTIVE_STORAGE = _build_storage_for_mode(settings.storage_backend)
        _ACTIVE_STORAGE_SIG = sig
        return _ACTIVE_STORAGE


def get_storage_backend_for_name(backend_name: Optional[str]) -> DocumentStorageAdapter:
    """Mengembalikan adapter sesuai nama `storage_backend` pada baris DB (fallback legacy/aktif)."""
    norm = (backend_name or "").strip().lower()
    if norm in ("", "database", "database_bytea"):
        return DatabaseByteaStorageAdapter()
    active = get_storage_backend()
    if norm == active.name:
        return active
    return _build_storage_for_mode(norm)
