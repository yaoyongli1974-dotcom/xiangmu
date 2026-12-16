"""v0.8.0 server-side upload content validation and filename/path safety."""

from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

pytestmark = pytest.mark.integration

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32


def _upload(client, headers, name, content, content_type, project_id=None):
    data = {"project_id": project_id} if project_id else {}
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, content_type)},
        data=data,
    )


def _docx_bytes(macro: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
        if macro:
            zf.writestr("word/vbaProject.bin", b"macro")
    return buf.getvalue()


def test_valid_engineering_files_upload_with_sha256(client, tenant_a):
    headers = tenant_a["headers"]
    cases = [
        ("plan.pdf", PDF, "application/pdf"),
        ("photo.png", PNG, "image/png"),
        ("site.jpg", JPEG, "image/jpeg"),
        ("notes.txt", b"line1\nline2\n", "text/plain"),
        ("items.csv", b"a,b\n1,2\n", "text/csv"),
        (
            "doc.docx",
            _docx_bytes(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("bundle.zip", _docx_bytes(), "application/zip"),
    ]
    for name, content, ctype in cases:
        resp = _upload(client, headers, name, content, ctype)
        assert resp.status_code == 201, (name, resp.text)
        assert resp.json()["sha256"] == hashlib.sha256(content).hexdigest()
        assert resp.json()["status"] == "active"
        dl = client.get(f"/api/v1/documents/{resp.json()['id']}/download", headers=headers)
        assert dl.status_code == 200 and dl.content == content


def test_mime_spoofing_and_extension_spoofing_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    # Declared PNG but content is text.
    spoof_mime = _upload(client, headers, "fake.png", b"just text", "image/png")
    assert spoof_mime.status_code == 415, spoof_mime.text
    assert spoof_mime.json()["code"] == "unsupported_media_type"
    # Declared JPEG extension with PDF content.
    spoof_ext = _upload(client, headers, "fake.jpg", PDF, "image/jpeg")
    assert spoof_ext.status_code == 415, spoof_ext.text
    # Extension does not match declared MIME.
    mismatch = _upload(client, headers, "file.exe", b"hello", "text/plain")
    assert mismatch.status_code == 415
    # PDF MIME but text extension.
    pdf_txt = _upload(client, headers, "plan.txt", PDF, "application/pdf")
    assert pdf_txt.status_code == 415
    # Disallowed types (SVG, HTML, executable, macro-enabled office, script).
    for name, content, ctype in [
        ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml"),
        ("x.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("x.exe", b"MZ\x90\x00", "application/x-msdownload"),
        ("x.sh", b"#!/bin/sh\necho hi", "application/x-sh"),
        ("x.docm", _docx_bytes(macro=True), "application/vnd.ms-word.document.macroEnabled.12"),
    ]:
        resp = _upload(client, headers, name, content, ctype)
        assert resp.status_code == 415, (name, resp.text)
    # Macro-enabled content disguised as .docx is rejected.
    macro_docx = _upload(
        client,
        headers,
        "hidden.docx",
        _docx_bytes(macro=True),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert macro_docx.status_code == 415, macro_docx.text
    # Markup disguised as plain text is rejected.
    html_txt = _upload(client, headers, "evil.txt", b"<html><body>x</body></html>", "text/plain")
    assert html_txt.status_code == 415, html_txt.text


def test_zip_mime_rejected_for_non_ooxml_content_in_docx(client, tenant_a):
    headers = tenant_a["headers"]
    # A generic zip re-labelled as .docx lacks word/document.xml.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "hello")
    resp = _upload(
        client,
        headers,
        "wrong.docx",
        buf.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert resp.status_code == 415, resp.text


def test_special_filenames_do_not_escape_storage_and_no_overwrite(client, tenant_a, admin_engine):
    from sqlalchemy import text

    headers = tenant_a["headers"]
    names = [
        "../../../etc/passwd",
        "..\\..\\windows\\system32\\evil.txt",
        "/abs/path/note.txt",
        "weird \x00 name.txt",
        "中文 资料 \"quoted\".txt",
        "same.txt",
        "same.txt",
    ]
    ids = []
    for idx, name in enumerate(names):
        resp = _upload(client, headers, name, f"content-{idx}".encode(), "text/plain")
        assert resp.status_code == 201, (name, resp.text)
        ids.append(resp.json()["id"])
    assert len(set(ids)) == len(ids)

    with admin_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        keys = conn.execute(text("SELECT stored_key FROM file_objects")).scalars().all()
    assert len(set(keys)) == len(keys)
    for key in keys:
        assert ".." not in key
        assert not key.startswith("/")
        assert key.startswith(tenant_a["tenant_id"] + "/")

    from app.modules.documents.storage import get_storage

    storage = get_storage()
    for key in keys:
        assert storage.exists(key), key


def test_empty_file_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    resp = _upload(client, headers, "empty.txt", b"", "text/plain")
    assert resp.status_code == 422
    assert resp.json()["code"] == "empty_file"
