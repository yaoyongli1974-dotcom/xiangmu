# v0.11.1 PR #47 Provenance Correction 01（证据纠正专项）

- 任务编号：XIANGMU-V0.11.1-PR47-PROVENANCE-CORRECTION-01
- 生成时间（UTC）：2026-12-27T01:43:59Z（manifest/证据生成）；后续校验时间见 `VALIDATION_REPORT.md`
- PR：#47 `fix/v0.11.1-container-high-cve-remediation`（保持 OPEN；本任务不合并、不发布）
- PR HEAD：`d7c7dff1183d140949062bf4e725b1bd31a2c1f2`
- main 基线：`73f0ace9d7097118e386edd25654f7b4b4dfa58e`
- v0.11.1 Tag：`a18bd03eb873c0d106c5c4b9bc241b1e80f6e4c9` → `73f0ace...`（未修改）
- 执行分支：`fix/v0.11.1-pr47-provenance-correction`（基于 PR #47 HEAD `d7c7dff...`；仅新增本专项文件与验证脚本/测试）
- 独立 PR：#48（base 为 PR #47 分支 `fix/v0.11.1-container-high-cve-remediation`，未合并）

## 目的

纠正前次独立审查（CONDITIONAL_PASS）发现的 R47-04 供应链证据问题：

1. 历史候选镜像 manifest 将镜像归因到 main `73f0ace`/v0.11.1 Tag，构建工作区实际未提交（脏工作树）。
2. 历史 SBOM 与镜像 digest 仅为人工外部记录。
3. 基础镜像 digest 未记录。
4. manifest 中 `generated_at` 占位、checksums 引用缺失、release 状态未明确。

本专项同时保留历史证据（只读复制/引用），并产出经过实际重新构建的新候选镜像证据链：
**Git 源码 → 干净构建上下文 → BuildKit 构建与基础镜像解析 → 镜像 Digest → SBOM/Attestation → Trivy 扫描 → manifest → checksums → 归档**。

## 目录

| 路径 | 内容 |
|---|---|
| `README.md` | 本文件：新旧证据隔离与结构说明 |
| `BASELINE.md` | Stage 0 实时基线与原始证据完整性 |
| `SOURCE_ATTRIBUTION.md` | 历史/新候选镜像源码归因结论 |
| `BUILD_PROVENANCE.md` | 新候选构建过程、上下文与 attestation 核验 |
| `BASE_IMAGE_DIGESTS.md` | 历史/新候选基础镜像 index/platform digest |
| `SBOM_BINDING.md` | SBOM 文件、绑定类型、attestation 与验证等级 |
| `MANIFEST_SCHEMA.md` | 四个 manifest 字段语义与交叉引用规则 |
| `VALIDATION_REPORT.md` | 自动验证结果、测试结果与最终结论 |
| `RISK_REGISTER.md` | 剩余风险与限制 |
| `manifests/` | 纠正后的 4 个 manifest |
| `checksums/SHA256SUMS` | 证据文件 SHA256（不含归档目录与其自身） |
| `evidence/original/` | 历史原始证据的只读副本（与原始文件哈希逐一核对） |
| `evidence/build/` | 新候选构建日志、BuildKit provenance attestation、build-context、基础镜像解析、运行时验证 |
| `evidence/images/` | 新候选镜像 inspect 与 OCI index descriptor |
| `evidence/sbom/` | 新候选 SPDX SBOM、SBOM attestation、绑定记录；历史 SBOM 绑定记录 |
| `evidence/scans/` | 新候选 Trivy 原始 JSON/TXT |
| `evidence/archive/` | 证据归档、归档 SHA256 侧车、归档解包验证（不包含在归档自身中） |

## 新旧证据隔离说明

- **历史原件未覆盖**：`docs/releases/v0.11.1/security/candidate/*`、`baseline/*`、原 evidence tar.gz 及历史独立审查报告 `docs/releases/v0.11.1/reviews/*` 均未被修改（见 `BASELINE.md` 哈希清单）。本专项中 `evidence/original/*` 是对历史文件的只读副本，校验和与原文件一致。
- **历史候选镜像（原 digest）**：`xiangmu-api:sec`（`3b1578...`）、`xiangmu-web:sec`（`0ab192...`）保留在本地，未被删除或替换。
- **新候选镜像**：从干净提交 `d7c7dff` 重新构建，使用新的本地 tag `xiangmu-api:pr47-d7c7dff-provenance` / `xiangmu-web:pr47-d7c7dff-provenance`，产生新 digest：
  - API `sha256:54d26bacbbe075be42923f68f6a1c404f45459f6efb4f0c0fa108822c9cffd97`
  - Web `sha256:e31e677bd1fd07159c01c1074ebc95d90778964c97d26d0aafcdbc5ae61987ff`
  - 未推送 GHCR；未使用 `v0.11.1` 正式标签；未覆盖历史镜像。
- **历史材料验证字段**：基础镜像 digest、原 Trivy 扫描、原 SBOM 文件哈希均已核对；历史镜像实际源码 commit 无法验证（见 `SOURCE_ATTRIBUTION.md`）。
- **无法追溯字段**：历史镜像 `source_commit` 置为 `null`，状态 `SOURCE_ATTRIBUTION_PARTIAL`，不得用于“来源已验证”的声明。
- **重新生成文件**：新候选 SBOM、Trivy 扫描、BuildKit provenance/SBOM attestation、manifest、checksums、归档与验证报告。

## 验证方式

```bash
python3 scripts/security/verify_v0111_provenance.py \
  --evidence-dir docs/releases/v0.11.1/security/provenance-correction-01 \
  --strict --json-report /tmp/provenance-verification.json
```

退出码：0 通过；1 验证失败；2 输入/参数错误；3 strict 模式遇到关键 UNVERIFIABLE/FAILED。

## 发布授权边界

本专项仅完成候选镜像 provenance 证据纠正，不构成正式发布授权：

- PR #47 未合并；已创建独立 PR #48（未合并、未授权合并）；未修改 Tag；未创建 Release；未推送正式镜像。
- 历史 GHCR `v0.11.1` 标签仍指向旧基线镜像 `272488...`/`469b09c...`，不由本专项修改。
