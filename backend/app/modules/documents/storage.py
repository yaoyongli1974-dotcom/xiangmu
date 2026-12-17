"""Storage abstraction with a local filesystem backend.

Keys are generated server-side (tenant uuid + random uuid + extension) and are
always validated to stay inside the storage root. User supplied paths are never
used for filesystem access.

Implemented backend: :class:`LocalStorage` (local filesystem, temp file +
atomic ``os.replace`` inside the same filesystem). :class:`StorageBackend` is
the Protocol future S3/MinIO adapters would implement; no S3 adapter exists in
this version.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol

from app.core.config import settings
from app.core.errors import ValidationError

_SCOPE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class StorageBackend(Protocol):
    name: str

    def put(self, key: str, source: BinaryIO) -> int: ...

    def get(self, key: str) -> BinaryIO: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class LocalStorage:
    name = "local"

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or settings.storage_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.tmp = self.root / ".tmp"
        self.tmp.mkdir(parents=True, exist_ok=True)
        self._active_tmp: set[Path] = set()
        self._active_lock = threading.Lock()

    @staticmethod
    def _tmp_scope_for_key(key: str) -> str:
        """Tenant/shard directory for staging, derived from the server-side key.

        Storage keys are generated as ``<tenant_id>/<yyyy>/<mm>/<uuid>.<ext>``.
        Only a safe first path segment is accepted; anything else shares an
        isolated ``_shared`` scope rather than escaping ``.tmp``.
        """
        first = key.split("/", 1)[0]
        return first if _SCOPE_RE.match(first) else "_shared"

    def _scope_dir(self, scope: str) -> Path:
        if not _SCOPE_RE.match(scope):
            raise ValidationError("Invalid staging scope")
        path = self.tmp / scope
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def validate_key(key: str) -> str:
        if not key or "\\" in key or "\x00" in key:
            raise ValidationError("Invalid storage key")
        path = PurePosixPath(key)
        if path.is_absolute() or any(part in ("..", ".") for part in path.parts):
            raise ValidationError("Invalid storage key")
        if not path.parts or path.parts[0] == ".tmp":
            raise ValidationError("Invalid storage key")
        return str(path)

    def _path(self, key: str) -> Path:
        safe_key = self.validate_key(key)
        candidate = (self.root / safe_key).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValidationError("Invalid storage key")
        return candidate

    def put(self, key: str, source: BinaryIO) -> int:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        scope_dir = self._scope_dir(self._tmp_scope_for_key(key))
        token = uuid.uuid4().hex
        tmp_path = scope_dir / f"{token}.part"
        lease_path = scope_dir / f"{token}.lease"
        resolved_tmp = tmp_path.resolve()
        size = 0
        with self._active_lock:
            self._active_tmp.add(resolved_tmp)
        try:
            # The lease marks an in-flight upload. Its mtime is refreshed while
            # bytes are written; cleanup skips files whose lease is still fresh
            # or whose part path is active in this process.
            lease_path.write_text(str(os.getpid()), encoding="utf-8")
            with open(tmp_path, "wb") as handle:
                while chunk := source.read(1024 * 1024):
                    handle.write(chunk)
                    size += len(chunk)
                    now = time.time()
                    os.utime(lease_path, (now, now))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        finally:
            with self._active_lock:
                self._active_tmp.discard(resolved_tmp)
            lease_path.unlink(missing_ok=True)
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        return size

    def get(self, key: str) -> BinaryIO:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return open(path, "rb")

    def delete(self, key: str) -> None:
        target = self._path(key)
        # Refuse to follow symlinks (a compromised key must not delete outside
        # the storage root or unrelated files).
        if target.is_symlink():
            raise ValidationError("Refusing to delete a symlink in storage")
        parent = target.parent
        while parent != self.root:
            if parent.is_symlink():
                raise ValidationError("Refusing to delete through a symlinked directory")
            parent = parent.parent
        target.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def hash_file(self, key: str) -> tuple[int, str]:
        """Stream a stored object to compute its size and SHA-256 without loading it fully."""
        import hashlib

        path = self._path(key)
        hasher = hashlib.sha256()
        size = 0
        with open(path, "rb") as handle:
            while chunk := handle.read(1024 * 1024):
                hasher.update(chunk)
                size += len(chunk)
        return size, hasher.hexdigest()

    def list_keys(self) -> Iterator[str]:
        """Yield every stored object key (relative POSIX path), excluding ``.tmp``."""
        if not self.root.exists():
            return
        for dirpath, _dirnames, filenames in os.walk(self.root):
            base = Path(dirpath)
            if base == self.tmp or self.tmp in base.parents:
                continue
            for name in filenames:
                if name.endswith(".part") or name.endswith(".tmp"):
                    continue
                rel = (base / name).resolve().relative_to(self.root).as_posix()
                yield rel

    def _iter_tmp_scope_dirs(self, tenant_id: str | None) -> list[Path]:
        if not self.tmp.exists():
            return []
        if tenant_id is not None:
            if not _SCOPE_RE.match(tenant_id):
                return []
            scoped = self.tmp / tenant_id
            return [scoped] if scoped.is_dir() else []
        return [entry for entry in self.tmp.iterdir() if entry.is_dir()]

    def stale_tmp_files(
        self, *, older_than_seconds: float | None = None, tenant_id: str | None = None
    ) -> list[str]:
        """List staging files eligible for cleanup, optionally tenant-scoped.

        Tenant-scoped scans only look inside ``.tmp/<tenant_id>`` so a tenant
        reconcile can never observe or remove another tenant's staging files.
        Files with a fresh lease or active in this process are protected.
        """
        now = time.time()
        stale: list[str] = []
        with self._active_lock:
            active = set(self._active_tmp)
        for scope_dir in self._iter_tmp_scope_dirs(tenant_id):
            try:
                entries = list(scope_dir.iterdir())
            except OSError:
                continue
            for entry in entries:
                try:
                    if not entry.is_file() or not entry.name.endswith(".part"):
                        continue
                    if entry.resolve() in active:
                        continue
                    lease = entry.with_suffix(".lease")
                    if lease.exists():
                        if older_than_seconds is None or (
                            now - lease.stat().st_mtime < older_than_seconds
                        ):
                            continue
                    if older_than_seconds is not None:
                        if now - entry.stat().st_mtime < older_than_seconds:
                            continue
                    rel = entry.relative_to(self.tmp).as_posix()
                    stale.append(rel)
                except OSError:
                    continue
        for entry in self.tmp.iterdir() if self.tmp.exists() and tenant_id is None else []:
            try:
                if entry.is_file() and entry.name.endswith(".part"):
                    if entry.resolve() in active:
                        continue
                    lease = entry.with_suffix(".lease")
                    if lease.exists() and (
                        older_than_seconds is None
                        or now - lease.stat().st_mtime < older_than_seconds
                    ):
                        continue
                    if older_than_seconds is not None and (
                        now - entry.stat().st_mtime < older_than_seconds
                    ):
                        continue
                    stale.append(entry.name)
            except OSError:
                continue
        return sorted(stale)

    def cleanup_tmp(
        self, *, older_than_seconds: float | None = None, tenant_id: str | None = None
    ) -> int:
        """Remove stale ``.tmp`` part files; returns the number removed.

        ``tenant_id=None`` is the global staging cleanup; tenant reconcile must
        pass its own tenant id. Active uploads (fresh lease / in-process temp
        file) are never deleted. Safe to call repeatedly (idempotent).
        """
        removed = 0
        for rel in self.stale_tmp_files(
            older_than_seconds=older_than_seconds, tenant_id=tenant_id
        ):
            entry = self.tmp / rel
            try:
                entry.unlink(missing_ok=True)
                entry.with_suffix(".lease").unlink(missing_ok=True)
                removed += 1
            except OSError:
                continue
        return removed

    def clear(self) -> None:  # test helper
        if self.root.exists():
            shutil.rmtree(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.tmp.mkdir(parents=True, exist_ok=True)


_storage: LocalStorage | None = None


def get_storage() -> LocalStorage:
    global _storage
    if _storage is None:
        _storage = LocalStorage()
    return _storage
