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
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol

from app.core.config import settings
from app.core.errors import ValidationError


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
        tmp_path = self.tmp / f"{uuid.uuid4().hex}.part"
        size = 0
        try:
            with open(tmp_path, "wb") as handle:
                while chunk := source.read(1024 * 1024):
                    handle.write(chunk)
                    size += len(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        finally:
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

    def cleanup_tmp(self, *, older_than_seconds: float | None = None) -> int:
        """Remove stale ``.tmp`` part files; returns the number removed."""
        import time

        now = time.time()
        removed = 0
        if not self.tmp.exists():
            return 0
        for entry in self.tmp.iterdir():
            try:
                if not entry.is_file():
                    continue
                if older_than_seconds is not None:
                    age = now - entry.stat().st_mtime
                    if age < older_than_seconds:
                        continue
                entry.unlink(missing_ok=True)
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
