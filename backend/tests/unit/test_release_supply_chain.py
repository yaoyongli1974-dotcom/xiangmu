"""Supply-chain release gate tests: annotated tags, vuln gate, SBOMs, evidence.

Tests run against temporary local Git repositories and synthetic Trivy/SPDX
inputs. No real tag, image, GitHub Release or registry interaction happens.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import release_evidence  # noqa: E402
import release_tools  # noqa: E402
from release_tools import ReleaseToolError  # noqa: E402

SHA = "55204ae2b3e29a054399b9f64fc54da8889c7bda"
DIGEST_API = "sha256:" + "a" * 64
DIGEST_WEB = "sha256:" + "b" * 64


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False, env=env
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


@pytest.fixture
def git_repo(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "VERSION").write_text("0.11.1\n", encoding="utf-8")
    _git(repo, "add", "VERSION")
    _git(repo, "commit", "-q", "-m", "init")
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", "-a", "v0.11.1", "-m", "release", head)
    _git(repo, "tag", "v0.11.2-light", head)
    return repo, head


def _spdx(
    name: str, *, digest: str | None = None, source_sha: str | None = None, packages: int = 2
) -> dict:
    doc = {
        "spdxVersion": "SPDX-2.3",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": name,
        "documentNamespace": f"https://example.com/{name}",
        "packages": [
            {"SPDXID": f"SPDXRef-Pkg-{i}", "name": f"pkg-{i}", "versionInfo": "1.0"}
            for i in range(packages)
        ],
    }
    if digest:
        doc["externalRefs"] = [{"referenceCategory": "PACKAGE-MANAGER", "referenceLocator": digest}]
    if source_sha:
        doc["comment"] = f"source commit {source_sha}"
    return doc


def _write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- annotated tag -----------------------------------------------------------


def test_annotated_tag_passes(git_repo) -> None:
    repo, head = git_repo
    result = release_tools.verify_tag_with_version("v0.11.1", head, "0.11.1", repo)
    assert result["tag_object_type"] == "tag"
    assert result["peeled_commit"] == head
    assert result["tag_object_sha"] != head
    assert result["version"] == "0.11.1"


def test_lightweight_tag_fails(git_repo) -> None:
    repo, head = git_repo
    with pytest.raises(ReleaseToolError, match="lightweight"):
        release_tools.verify_annotated_tag("v0.11.2-light", head, repo)


def test_tag_points_to_wrong_commit_fails(git_repo) -> None:
    repo, head = git_repo
    with pytest.raises(ReleaseToolError, match="expected"):
        release_tools.verify_annotated_tag("v0.11.1", "0" * 40, repo)


def test_missing_tag_fails(git_repo) -> None:
    repo, head = git_repo
    with pytest.raises(ReleaseToolError):
        release_tools.verify_annotated_tag("v0.11.1", head, repo / "nonexistent")


def test_tag_version_mismatch_fails(git_repo) -> None:
    repo, head = git_repo
    with pytest.raises(ReleaseToolError, match="VERSION"):
        release_tools.verify_tag_with_version("v0.11.1", head, "0.12.0", repo)


@pytest.mark.parametrize("bad", ["0.11.1", "v0.11", "v0.11.1/../x", "release-0.11.1"])
def test_tag_format_rejected(git_repo, bad: str) -> None:
    repo, head = git_repo
    with pytest.raises(ReleaseToolError):
        release_tools.verify_tag_with_version(bad, head, "0.11.1", repo)


# --- vulnerability gate ------------------------------------------------------


def test_vuln_counts_and_gate_blocks_critical(tmp_path: Path) -> None:
    report = {"Results": [{"Vulnerabilities": [{"Severity": "CRITICAL"}, {"Severity": "MEDIUM"}]}]}
    counts = release_tools.parse_vuln_counts(report)
    assert counts["CRITICAL"] == 1 and counts["MEDIUM"] == 1
    with pytest.raises(ReleaseToolError, match="gate failed"):
        release_tools.evaluate_vulnerability_gate(counts)
    with pytest.raises(ReleaseToolError, match="gate failed"):
        release_tools.evaluate_vulnerability_gate({"HIGH": 1})


def test_vuln_gate_allows_medium_low() -> None:
    release_tools.evaluate_vulnerability_gate({"CRITICAL": 0, "HIGH": 0, "MEDIUM": 3, "LOW": 4})


def test_vuln_gate_refuses_allowlist_injection() -> None:
    with pytest.raises(ReleaseToolError, match="allowlist"):
        release_tools.evaluate_vulnerability_gate({"CRITICAL": 1}, allowlist=("CVE-X",))


def test_vuln_cli_fails_when_report_missing(tmp_path: Path) -> None:
    assert release_tools._cli(["vuln-gate", str(tmp_path / "missing.json")]) == 1


# --- SBOM validation ---------------------------------------------------------


def test_spdx_valid_passes(tmp_path: Path) -> None:
    path = _write_json(tmp_path / "ok.spdx.json", _spdx("api", digest=DIGEST_API))
    summary = release_tools.validate_spdx_document(path, expected_digest=DIGEST_API)
    assert summary["packages"] == 2
    assert summary["spdx_version"] == "SPDX-2.3"


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d.pop("spdxVersion"),
        lambda d: d.pop("packages"),
        lambda d: d["packages"].append(dict(d["packages"][0])),
        lambda d: d["packages"].append({"name": "no-id"}),
        lambda d: d.__setitem__("packages", []),
    ],
    ids=[
        "missing-field",
        "missing-packages",
        "duplicate-spdxid",
        "package-missing-id",
        "empty-packages",
    ],
)
def test_spdx_invalid_fails(tmp_path: Path, mutator) -> None:
    doc = _spdx("api", digest=DIGEST_API)
    mutator(doc)
    path = _write_json(tmp_path / "bad.spdx.json", doc)
    with pytest.raises(ReleaseToolError):
        release_tools.validate_spdx_document(path, expected_digest=DIGEST_API)


def test_spdx_corrupt_json_fails(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.spdx.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ReleaseToolError, match="valid JSON"):
        release_tools.validate_spdx_document(path, min_packages=1)


def test_spdx_missing_file_fails(tmp_path: Path) -> None:
    with pytest.raises(ReleaseToolError, match="missing"):
        release_tools.validate_spdx_document(tmp_path / "none.spdx.json")


def test_spdx_digest_mismatch_fails(tmp_path: Path) -> None:
    path = _write_json(tmp_path / "api.spdx.json", _spdx("api", digest=DIGEST_WEB))
    with pytest.raises(ReleaseToolError, match="digest"):
        release_tools.validate_spdx_document(path, expected_digest=DIGEST_API)


def test_spdx_source_sha_mismatch_fails(tmp_path: Path) -> None:
    path = _write_json(tmp_path / "source.spdx.json", _spdx("src", source_sha="f" * 40))
    with pytest.raises(ReleaseToolError, match="source commit"):
        release_tools.validate_spdx_document(path, expected_source_sha=SHA)


# --- evidence bundle & manifests --------------------------------------------


def test_evidence_bundle_checksums_and_archive(tmp_path: Path) -> None:
    root = tmp_path / "release-evidence"
    _write_json(root / "sbom" / "source.spdx.json", _spdx("source", source_sha=SHA))
    (root / "checks").mkdir(parents=True)
    (root / "checks" / "tag-validation.json").write_text('{"ok": true}', encoding="utf-8")
    archive = tmp_path / "xiangmu-v0.11.1-release-evidence.tar.gz"
    release_tools.write_evidence_bundle(root, archive_path=archive)
    assert archive.is_file()
    assert release_tools.verify_sha256_manifest(root / "checksums.sha256") == 2
    with tarfile.open(archive) as tar:
        names = tar.getnames()
    assert any(n.endswith("sbom/source.spdx.json") for n in names)
    assert any(n.endswith("checksums.sha256") for n in names)
    sidecar = Path(str(archive) + ".sha256").read_text(encoding="utf-8").split()[0]
    assert sidecar == hashlib.sha256(archive.read_bytes()).hexdigest()


def test_checksum_mismatch_and_missing_file_fail(tmp_path: Path) -> None:
    root = tmp_path / "ev"
    _write_json(root / "a.json", {"a": 1})
    manifest = release_tools.write_evidence_bundle(root)
    (root / "a.json").write_text('{"a": 2}', encoding="utf-8")
    with pytest.raises(ReleaseToolError, match="mismatch"):
        release_tools.verify_sha256_manifest(manifest)
    (root / "a.json").unlink()
    with pytest.raises(ReleaseToolError, match="missing"):
        release_tools.verify_sha256_manifest(manifest)


def test_checksum_empty_manifest_fails(tmp_path: Path) -> None:
    manifest = tmp_path / "checksums.sha256"
    manifest.write_text("", encoding="utf-8")
    with pytest.raises(ReleaseToolError, match="empty"):
        release_tools.verify_sha256_manifest(manifest)


def test_image_manifest_requires_both_digests(tmp_path: Path) -> None:
    data = release_evidence.image_manifest_from_buildx(
        release_version="0.11.1",
        source_commit=SHA,
        api_meta_path=_write_json(tmp_path / "api.json", {"containerimage.digest": DIGEST_API}),
        web_meta_path=_write_json(tmp_path / "web.json", {"containerimage.digest": DIGEST_WEB}),
        api_repository="ghcr.io/o/r/api",
        web_repository="ghcr.io/o/r/web",
        platforms=["linux/amd64"],
    )
    assert data["images"]["api"]["digest"] == DIGEST_API
    assert data["images"]["web"]["commit_tag"] == f"sha-{SHA}"
    assert data["source_commit"] == SHA

    with pytest.raises(ReleaseToolError, match="digest"):
        release_evidence.image_manifest_from_buildx(
            release_version="0.11.1",
            source_commit=SHA,
            api_meta_path=_write_json(tmp_path / "api-bad.json", {}),
            web_meta_path=_write_json(tmp_path / "web.json", {"containerimage.digest": DIGEST_WEB}),
            api_repository="ghcr.io/o/r/api",
            web_repository="ghcr.io/o/r/web",
        )


def test_sbom_manifest_binds_digests_and_hashes(tmp_path: Path) -> None:
    src = _write_json(tmp_path / "source.spdx.json", _spdx("source", source_sha=SHA))
    api = _write_json(tmp_path / "api-image.spdx.json", _spdx("api", digest=DIGEST_API))
    web = _write_json(tmp_path / "web-image.spdx.json", _spdx("web", digest=DIGEST_WEB))
    manifest = release_evidence.sbom_manifest(
        release_version="0.11.1",
        source_commit=SHA,
        source_sbom=src,
        api_sbom=api,
        web_sbom=web,
        api_digest=DIGEST_API,
        web_digest=DIGEST_WEB,
        syft_version="1.31.0",
        generated_at="2026-12-22T00:00:00Z",
    )
    assert manifest["api_image"]["digest"] == DIGEST_API
    assert manifest["api_image"]["sbom_sha256"] == hashlib.sha256(api.read_bytes()).hexdigest()
    assert manifest["source_sbom"]["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()


def test_release_manifest_requires_annotated_tag_and_digests(tmp_path: Path) -> None:
    tag_validation = release_tools.verify_tag_with_version  # exists
    assert callable(tag_validation)
    tag_path = _write_json(
        tmp_path / "tag-validation.json",
        {
            "tag_name": "v0.11.1",
            "tag_object_type": "tag",
            "tag_object_sha": "c" * 40,
            "peeled_commit": SHA,
            "version": "0.11.1",
        },
    )
    images = {
        "api": {
            "repository": "r/api",
            "version_tag": "v0.11.1",
            "commit_tag": f"sha-{SHA}",
            "digest": DIGEST_API,
            "platforms": ["linux/amd64"],
        },
        "web": {
            "repository": "r/web",
            "version_tag": "v0.11.1",
            "commit_tag": f"sha-{SHA}",
            "digest": DIGEST_WEB,
            "platforms": ["linux/amd64"],
        },
    }
    image_manifest_path = _write_json(
        tmp_path / "image-manifest.json",
        {"release_version": "0.11.1", "source_commit": SHA, "images": images},
    )
    sbom_manifest_path = _write_json(
        tmp_path / "sbom-manifest.json",
        {
            "source_sbom": {"file": "source.spdx.json"},
            "api_image": {"sbom_file": "api-image.spdx.json"},
            "web_image": {"sbom_file": "web-image.spdx.json"},
        },
    )
    manifest = release_evidence.release_manifest(
        release_version="0.11.1",
        tag_name="v0.11.1",
        tag_validation_path=tag_path,
        source_commit=SHA,
        main_baseline=SHA,
        workflow_run_id="123",
        image_manifest_path=image_manifest_path,
        sbom_manifest_path=sbom_manifest_path,
        evidence_files=["release-manifest.json"],
        generated_at="2026-12-22T00:00:00Z",
    )
    assert manifest["tag_object_type"] == "tag"
    assert manifest["images"]["api"]["digest"] == DIGEST_API

    bad_tag = _write_json(
        tmp_path / "tag-bad.json",
        {"tag_object_type": "commit", "tag_object_sha": "c" * 40, "peeled_commit": SHA},
    )
    with pytest.raises(ReleaseToolError, match="annotated"):
        release_evidence.release_manifest(
            release_version="0.11.1",
            tag_name="v0.11.1",
            tag_validation_path=bad_tag,
            source_commit=SHA,
            main_baseline=SHA,
            workflow_run_id="123",
            image_manifest_path=image_manifest_path,
            sbom_manifest_path=sbom_manifest_path,
            evidence_files=[],
            generated_at="2026-12-22T00:00:00Z",
        )


# --- workflow static checks --------------------------------------------------


def _workflow_text() -> str:
    return (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")


def test_workflow_requires_annotated_tag_and_version() -> None:
    workflow = _workflow_text()
    assert "verify-tag-version" in workflow
    assert "verify-annotated-tag" in workflow
    assert "GITHUB_REF_TYPE" in workflow
    assert "check_version_consistency.sh --tag" in workflow


def test_workflow_scans_final_images_by_digest_and_blocks_on_findings() -> None:
    workflow = _workflow_text()
    assert "trivy image --scanners vuln --severity CRITICAL,HIGH --exit-code 1" in workflow
    assert "${IMAGE_PREFIX}/api@${api_digest}" in workflow
    assert "${IMAGE_PREFIX}/web@${web_digest}" in workflow
    assert "vuln-gate release-evidence/security/api-trivy.json" in workflow
    assert "vuln-gate release-evidence/security/web-trivy.json" in workflow
    assert "--ignore-unfixed" not in workflow
    # scans must run in the evidence job which publish depends on
    assert "needs: [version-gate, images, evidence]" in workflow


def test_workflow_generates_layered_sboms_bound_to_digests() -> None:
    workflow = _workflow_text()
    assert "syft scan dir:. -o spdx-json=release-evidence/sbom/source.spdx.json" in workflow
    assert "spdx-json=release-evidence/sbom/api-image.spdx.json" in workflow
    assert "spdx-json=release-evidence/sbom/web-image.spdx.json" in workflow
    assert 'validate-sbom release-evidence/sbom/api-image.spdx.json "${api_digest}"' in workflow
    assert 'validate-sbom release-evidence/sbom/web-image.spdx.json "${web_digest}"' in workflow


def test_workflow_packages_and_verifies_evidence_assets() -> None:
    workflow = _workflow_text()
    assert "release-evidence.tar.gz" in workflow
    assert "verify-checksums dist/release-evidence/checksums.sha256" in workflow
    assert "sha256sum -c checksums.sha256" in workflow
    assert "verify-assets" in workflow
    assert "release-manifest.json" in workflow
    assert "image-manifest.json" in workflow
    assert "sbom-manifest.json" in workflow
    assert "vulnerability-summary.json" in workflow


def test_workflow_least_privilege_and_no_pr_write_path() -> None:
    workflow = _workflow_text()
    # top-level default is read-only; write scopes only on specific jobs
    head = workflow.split("jobs:", 1)[0]
    assert "permissions:\n  contents: read" in head
    assert "packages: write" in workflow
    assert "pull_request" not in workflow
    # write-scm appears only once (publish job) and not in the top-level block
    assert workflow.count("contents: write") == 1
    assert workflow.count("packages: write") == 1
    assert "cancel-in-progress: false" in workflow


def test_workflow_no_untrusted_ref_interpolation() -> None:
    workflow = _workflow_text()
    # tag name comes from GITHUB_REF_NAME via env, never interpolated from events
    assert "github.event.pull_request" not in workflow
    assert "${{ github.event" not in workflow
    assert "GITHUB_REF_NAME" in workflow
    assert "fetch-depth: 0" in workflow


# --- workflow pipeline simulation with fake git/gh/trivy/syft ---------------


@pytest.mark.parametrize(
    "step_failure", ["none", "critical", "high", "sbom-digest", "missing-checksum", "light-tag"]
)
def test_release_gate_chain_blocks_release_on_failures(tmp_path: Path, step_failure: str) -> None:
    """Simulate the ordered gate chain: any failure prevents publish."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "VERSION").write_text("0.11.1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "VERSION")
    _git(repo, "commit", "-q", "-m", "init")
    head = _git(repo, "rev-parse", "HEAD")
    if step_failure == "light-tag":
        _git(repo, "tag", "v0.11.1", head)
    else:
        _git(repo, "tag", "-a", "v0.11.1", "-m", "release", head)

    evidence = tmp_path / "release-evidence"
    _write_json(evidence / "sbom" / "source.spdx.json", _spdx("source", source_sha=head))
    _write_json(
        evidence / "sbom" / "api-image.spdx.json",
        _spdx("api", digest=(DIGEST_WEB if step_failure == "sbom-digest" else DIGEST_API)),
    )
    _write_json(evidence / "sbom" / "web-image.spdx.json", _spdx("web", digest=DIGEST_WEB))
    api_vulns = []
    if step_failure == "critical":
        api_vulns = [{"Severity": "CRITICAL", "VulnerabilityID": "CVE-1"}]
    if step_failure == "high":
        api_vulns = [{"Severity": "HIGH", "VulnerabilityID": "CVE-2"}]
    _write_json(
        evidence / "security" / "api-trivy.json", {"Results": [{"Vulnerabilities": api_vulns}]}
    )
    _write_json(evidence / "security" / "web-trivy.json", {"Results": []})
    release_tools.write_evidence_bundle(evidence)
    if step_failure == "missing-checksum":
        (evidence / "checksums.sha256").unlink()

    publish_called = {"value": False}

    def gh_runner(cmd):
        if cmd[:3] == ["gh", "release", "create"]:
            publish_called["value"] = True
            return subprocess.CompletedProcess(list(cmd), 0, "released\n", "")
        if cmd[0] == "git" and "cat-file" in cmd:
            return subprocess.CompletedProcess(list(cmd), 0, "tag\n", "")
        if cmd[0] == "git":
            proc = subprocess.run(list(cmd), capture_output=True, text=True, check=False)
            return proc
        return subprocess.CompletedProcess(list(cmd), 1, "", "not found")

    gate_error: str | None = None
    try:
        release_tools.verify_tag_with_version("v0.11.1", head, "0.11.1", repo)
        release_tools.evaluate_vulnerability_gate(
            release_tools.parse_vuln_counts(
                json.loads((evidence / "security" / "api-trivy.json").read_text(encoding="utf-8"))
            )
        )
        release_tools.validate_spdx_document(
            evidence / "sbom" / "api-image.spdx.json", expected_digest=DIGEST_API, min_packages=1
        )
        release_tools.validate_spdx_document(
            evidence / "sbom" / "web-image.spdx.json", expected_digest=DIGEST_WEB, min_packages=1
        )
        release_tools.verify_sha256_manifest(evidence / "checksums.sha256")
        notes = tmp_path / "docs" / "releases" / "v0.11.1" / "RELEASE_NOTES.md"
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_text("# notes\n", encoding="utf-8")
        release_tools.publish_release("v0.11.1", head, notes, repo_root=repo, runner=gh_runner)
    except ReleaseToolError as exc:
        gate_error = str(exc)

    if step_failure == "none":
        assert gate_error is None
        assert publish_called["value"] is True
    else:
        assert gate_error is not None
        assert publish_called["value"] is False, f"publish must not run when {step_failure} fails"


# --- published release verification -----------------------------------------


def test_verify_release_assets_ok_and_failures(tmp_path: Path) -> None:
    base = {
        "tagName": "v0.11.1",
        "isDraft": False,
        "isPrerelease": False,
        "url": "https://example/release",
        "assets": [
            {"name": "a.tar.gz", "size": 10},
            {"name": "source.spdx.json", "size": 20},
        ],
    }

    def runner(payload):
        def _run(cmd):
            return subprocess.CompletedProcess(list(cmd), 0, json.dumps(payload), "")

        return _run

    result = release_tools.verify_release_assets(
        "v0.11.1", ["a.tar.gz", "source.spdx.json"], runner=runner(base)
    )
    assert result["tag"] == "v0.11.1"

    with pytest.raises(ReleaseToolError, match="missing"):
        release_tools.verify_release_assets(
            "v0.11.1", ["a.tar.gz", "gone.json"], runner=runner(base)
        )

    draft = dict(base, isDraft=True)
    with pytest.raises(ReleaseToolError, match="draft"):
        release_tools.verify_release_assets("v0.11.1", ["a.tar.gz"], runner=runner(draft))

    empty = dict(base, assets=[{"name": "a.tar.gz", "size": 0}])
    with pytest.raises(ReleaseToolError, match="empty"):
        release_tools.verify_release_assets("v0.11.1", ["a.tar.gz"], runner=runner(empty))

    wrong_tag = dict(base, tagName="v0.11.0")
    with pytest.raises(ReleaseToolError, match="mismatch"):
        release_tools.verify_release_assets("v0.11.1", ["a.tar.gz"], runner=runner(wrong_tag))


def test_cli_supply_chain_subcommands(tmp_path: Path, capsys) -> None:
    sbom = _write_json(tmp_path / "sbom.spdx.json", _spdx("src", source_sha=SHA))
    assert release_tools._cli(["validate-sbom", str(sbom), "", SHA, "1"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["packages"] == 2

    report = _write_json(tmp_path / "trivy.json", {"Results": []})
    assert release_tools._cli(["vuln-gate", str(report)]) == 0
    assert "CRITICAL" in capsys.readouterr().out

    bad_report = _write_json(
        tmp_path / "trivy-bad.json", {"Results": [{"Vulnerabilities": [{"Severity": "HIGH"}]}]}
    )
    assert release_tools._cli(["vuln-gate", str(bad_report)]) == 1
    assert "gate failed" in capsys.readouterr().err

    root = tmp_path / "ev"
    _write_json(root / "x.json", {"x": 1})
    release_tools.write_evidence_bundle(root)
    assert release_tools._cli(["verify-checksums", str(root / "checksums.sha256")]) == 0
    assert '"checked": 1' in capsys.readouterr().out
    assert release_tools._cli([]) == 2


def test_runbook_documents_gates() -> None:
    runbook = (
        REPO_ROOT / "docs/releases/release_supply_chain/RELEASE_SUPPLY_CHAIN_RUNBOOK.md"
    ).read_text(encoding="utf-8")
    for token in ("annotated", "Trivy", "CRITICAL,HIGH", "sbom-manifest.json", "verify-assets"):
        assert token in runbook
