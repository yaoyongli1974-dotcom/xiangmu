"""Server-side uploaded content validation (v0.8.0).

The client-supplied ``Content-Type`` is never trusted on its own: the file's
leading bytes are sniffed (PDF/PNG/JPEG/WEBP/ZIP magic, OLE2 compound file for
legacy Office, UTF-8/plain text for txt/csv) and must agree with both the
declared MIME type and the file extension.

High-risk types (SVG, HTML, executables, scripts, macro-enabled Office) are
never in the allowlist and are rejected regardless of extension.
"""

from __future__ import annotations

import zipfile
from typing import BinaryIO

from app.core.errors import AppError, ValidationError

# declared MIME -> allowed extensions (lowercase, with dot)
MIME_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "application/pdf": (".pdf",),
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/webp": (".webp",),
    "text/plain": (".txt", ".csv", ""),
    "text/csv": (".csv",),
    "application/zip": (".zip",),
    "application/msword": (".doc",),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (".docx",),
    "application/vnd.ms-excel": (".xls",),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (".xlsx",),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": (".pptx",),
}

ALLOWED_MIME_TYPES = frozenset(MIME_EXTENSIONS)

# extension -> the MIME types that may legitimately carry it
EXTENSION_FAMILY: dict[str, str] = {
    ".pdf": "pdf",
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".webp": "webp",
    ".txt": "text",
    ".csv": "text",
    ".zip": "zip",
    ".docx": "ooxml",
    ".xlsx": "ooxml",
    ".pptx": "ooxml",
    ".doc": "ole2",
    ".xls": "ole2",
}

OOXML_CONTENT_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
OOXML_MAIN = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}


class UnsupportedFileType(AppError):
    code = "unsupported_media_type"
    status_code = 415
    message = "Unsupported file type"


def _is_valid_utf8_text(head: bytes) -> bool:
    # Text uploads must be valid UTF-8 and free of NUL/binary control bytes.
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        # A multi-byte char may be cut at the head boundary; retry trimming up to 3 bytes.
        for trim in (1, 2, 3):
            try:
                head[:-trim].decode("utf-8")
                return True
            except UnicodeDecodeError:
                continue
        return False
    for byte in head:
        if byte < 0x20 and byte not in (0x09, 0x0A, 0x0D):
            return False
    return True


def _sniff_zip(head: bytes) -> str:
    if not head.startswith(b"PK\x03\x04") and not head.startswith(b"PK\x05\x06"):
        return "invalid"
    return "zip"


def _sniff(head: bytes) -> str:
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(OLE2_MAGIC):
        return "ole2"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if _is_valid_utf8_text(head):
        return "text"
    # True binary magic may still be text whose bytes are valid UTF-8; for text
    # families accept any non-magic payload that decodes as UTF-8 (no NUL).
    return "binary"


def validate_upload(
    *,
    filename: str,
    declared_content_type: str,
    data_prefix: bytes,
    prefix_is_complete: bool,
    container: BinaryIO | None = None,
) -> None:
    """Validate MIME / extension / content consistency.

    ``data_prefix`` is the first bytes of the file (>= 64 bytes unless the
    whole file is smaller and ``prefix_is_complete`` is True). ``container`` is
    a seekable stream over the full upload, used to inspect zip containers.
    """
    declared = declared_content_type.split(";")[0].strip().lower()
    if declared not in ALLOWED_MIME_TYPES:
        raise UnsupportedFileType(
            "Unsupported file type",
            details={"content_type": declared},
        )
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    # text/plain is also the legacy default for extension-less plain uploads
    # (e.g. a sanitised traversal filename); content is still validated below.
    allowed_exts = MIME_EXTENSIONS[declared]
    if ext not in allowed_exts and not (declared == "text/plain" and "." not in filename):
        raise UnsupportedFileType(
            "File extension does not match the declared MIME type",
            details={"content_type": declared, "extension": ext or None},
        )
    family = EXTENSION_FAMILY.get(ext)
    if family is None and declared == "text/plain":
        family = "text"
    sniffed = _sniff(data_prefix)
    if family == "text":
        if not _is_valid_utf8_text(data_prefix):
            raise UnsupportedFileType(
                "File content is not valid text",
                details={"content_type": declared, "extension": ext},
            )
        # A .csv/.txt must not masquerade as HTML/SVG markup.
        head_lower = data_prefix.lstrip()[:64].lower()
        if head_lower.startswith((b"<svg", b"<!doctype html", b"<html", b"<script")):
            raise UnsupportedFileType(
                "Markup content is not allowed",
                details={"content_type": declared, "extension": ext},
            )
        return
    if family == "ooxml":
        if not (data_prefix.startswith(b"PK\x03\x04") or data_prefix.startswith(b"PK\x05\x06")):
            raise UnsupportedFileType(
                "Office Open XML content required",
                details={"content_type": declared, "extension": ext},
            )
        _validate_ooxml(ext, container)
        return
    if family == "zip":
        if sniffed != "zip":
            raise UnsupportedFileType(
                "ZIP content required",
                details={"content_type": declared, "extension": ext},
            )
        return
    if sniffed != family:
        raise UnsupportedFileType(
            "File content does not match its declared type",
            details={"content_type": declared, "extension": ext, "detected": sniffed},
        )


def _validate_ooxml(ext: str, container: BinaryIO | None) -> None:
    if container is None:
        return
    try:
        container.seek(0)
        with zipfile.ZipFile(container) as zf:
            names = set(zf.namelist())
            infos = zf.infolist()
    except zipfile.BadZipFile as exc:
        raise ValidationError(
            "File is not a valid Office Open XML archive", code="invalid_file_content"
        ) from exc
    main = OOXML_MAIN.get(ext)
    if main and main not in names:
        raise UnsupportedFileType(
            "Archive content does not match its extension",
            details={"extension": ext},
        )
    lowered = [n.lower() for n in names]
    if "word/vbaproject.bin" in lowered:
        raise UnsupportedFileType(
            "Macro-enabled documents are not allowed", details={"extension": ext}
        )
    total_uncompressed = sum(info.file_size for info in infos)
    if total_uncompressed > 200 * 1024 * 1024:
        raise ValidationError(
            "Archive expands beyond the allowed limit", code="archive_too_large"
        )
