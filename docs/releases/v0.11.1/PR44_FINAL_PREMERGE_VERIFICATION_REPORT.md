# v0.11.1 PR #44 发布证据完整性补强与合并前最终验证报告

- 日期：2026-12-22
- PR：https://github.com/yaoyongli1974-dotcom/xiangmu/pull/44
- 结论：**PASS**（专项补强实现与自动化验证全部通过；PR 保持 OPEN，等待负责人审查与合并授权）

## A. Git 基线

- 初始 main SHA：`55204ae2b3e29a054399b9f64fc54da8889c7bda`（= origin/main，未变化）
- 初始 PR HEAD：`2fe5ae6a1b513778e32439e81e15f241ee71aecd`（执行前核实为 OPEN / MERGEABLE / CLEAN，31 项检查全 pass）
- 分支：`feature/v0.11.1-release-supply-chain`
- 本轮实现提交：`63701abc6d8f2ab84620a7c13ed02451aa3e1ce3`（`fix(release): complete version and notes evidence records`；PR 最新 HEAD 以 GitHub 页面为准）
- 工作区：除上一轮准入复审留下的未跟踪 `docs/releases/v0.11.1/RELEASE_READINESS_REPORT.md` 外，仅本任务允许范围文件变更；未清理、未纳入本 PR

## B. P2 问题处置

| 项目 | 结果 |
|---|---|
| `checks/version-validation.json` | 新增；字段 schema_version=1.0、check_type=version_validation、status、validated_at、source（commit_sha/version/tag/tag_object_sha/peeled_commit）、5 个具名 checks、errors |
| `checks/release-notes-validation.json` | 新增；字段 schema_version=1.0、check_type=release_notes_validation、status、validated_at、source、notes.source/content_sha256/content_length（UTF-8 字节长度）、4 个具名 checks、errors |
| 真实性 | commit SHA 来自 `GITHUB_SHA`，version 来自 VERSION 文件读取，tag 来自 `GITHUB_REF_NAME`，Notes SHA256 来自实际校验内容；Annotated Tag object SHA 与 peel commit 分别记录，未混淆 |
| 纳入 manifest | 是的：`release-manifest.json.evidence_files` 与新增 `checks` 列表均包含两个 JSON |
| 纳入 checksums | 是的：`checksums.sha256` 覆盖两个 JSON；篡改或单文件缺失时校验失败 |
| 进入 Tarball | 是的：`xiangmu-<tag>-release-evidence.tar.gz` 包含两个 JSON（文件系统级测试验证） |
| 正向/负向/篡改测试 | 通过：两条记录生成成功；Lightweight tag、不存在 tag、错误 commit、tag/VERSION 不匹配、VERSION 文件不一致、Notes 缺失/空/版本不匹配/内容冲突均记录失败状态与错误原因；JSON 损坏/缺失/篡改均被校验拒绝 |

## C. 实现变更

| 文件 | 变更 | 与现有流程关系 |
|---|---|---|
| `scripts/release_tools.py` | 新增 `build_version_validation_record`、`build_release_notes_validation_record`、`validate_check_evidence`、`_utc_now` 与 CLI `version-validation`、`notes-validation`、`validate-check-evidence`；`--help` 支持。复用 `validate_version`、`verify_tag`、`resolve_release_notes`、`sha256_file`，版本一致性复用执行 `scripts/check_version_consistency.sh`，未重写校验规则；失败写入结构化失败记录并返回退出码 1 | 不改动原 `verify-tag`/`require-notes`/`publish` 行为 |
| `scripts/release_evidence.py` | `release_manifest` 增加 `checks` 显式清单；其余 manifest 生成逻辑不变 | 保持原有 manifest schema 向后兼容 |
| `.github/workflows/release.yml` | `evidence` job 内新增两个 JSON 生成步骤（失败阻断 evidence）；publish 新增 `validate-check-evidence` 后再校验 checksums；DAG、触发规则、权限、幂等与资产列表均未改变 | `version-gate → ci → images → evidence → publish` 不变 |
| `backend/tests/unit/test_release_supply_chain.py` | 新增结构化证据生成/失败/篡改/manifest/checksum/tarball/CLI/workflow 静态测试（含临时 Git 仓库真实 Annotated/Lightweight Tag 与真实版本脚本） | 与已有供应链测试共存 |
| `docs/releases/release_supply_chain/RELEASE_SUPPLY_CHAIN_RUNBOOK.md` | 记录新 JSON 生成、校验与 publish 前门禁 | 与既有 runbook 合并 |
| `docs/releases/v0.11.1/RELEASE_SUPPLY_CHAIN_REPORT.md` | P2 遗留项标记为已关闭 | 不倒改原始供应链专项结论 |

未修改业务代码、数据库、版本文件、Dockerfile、Trivy/Syft 版本或阈值、v0.11.0 发布对象。

## D. 测试证据

环境：Linux；真实 PostgreSQL 17（127.0.0.1:55432）与 Redis（127.0.0.1:56379/15）；backend venv。

| 命令 | 结果 |
|---|---|
| `ruff check app tests`（backend） | All checks passed |
| `mypy app` | Success: no issues found in 163 source files |
| `pytest -q tests/unit/test_release_supply_chain.py` | 59 passed |
| `pytest -q tests/unit/test_release_supply_chain.py tests/integration/test_release_tools.py tests/unit/test_version_consistency_script.py` | 101 passed |
| `pytest -q`（全量） | **543 passed in 213.31s**（0 failed / 0 skipped；原 527 + 本轮新增 16） |
| `python3 scripts/release_tools.py --help` | exit 0，输出新增子命令 |
| `version-validation` / `notes-validation` / `validate-check-evidence` 错误参数 | 各返回 usage，负向用例退出码 1 |
| JSON 文件系统级验证 | 生成、读取、`json.loads`、`content_sha256` 与实际字节一致、manifest/checksum/tar 收录、篡改/缺失失败均通过 |

## E. GitHub Actions

- 执行前 PR HEAD `2fe5ae6`：CI pull_request run `51025456684`、Security `51025462842`、CI push `51025443901` 均 success，31/31 check-runs pass。
- 推送本轮提交 `63701ab` 后：CI pull_request run `51086799309` success；Security pull_request run `51086799372` success；CI push run `51086781248` success；31/31 check-runs success（13 项 Required Checks 全绿，0 pending/fail/skipped）；PR #44 仍 OPEN / MERGEABLE / CLEAN。

## F. 剩余风险

- P0/P1：无。
- P2：本轮已关闭原供应链报告中的结构化校验证据 P2 遗留项；v0.11.1 真实镜像 digest/镜像扫描/SBOM 仍属正式发布阶段证据（NOT VERIFIED），非本轮证据可闭环范围。
- P3：Action 仍使用主要版本标签（未改）；结构化证据校验目前确认 JSON 结构与来源一致性，不再次执行镜像扫描（扫描在 evidence job 已执行且由 checksums/资产校验保护）。
- 历史风险 R-06 等状态不变。

## G. 合并与发布状态

- PR #44：OPEN；未合并。
- v0.11.1 Tag：未创建；GitHub Release：未创建；正式镜像：未推送。
- 真实镜像扫描与镜像 SBOM：未在本轮生成（发布阶段任务）。
- v0.11.0 Tag/Release：未修改。

本任务完成不代表合并授权或正式发布授权；须等待负责人单独授权。
