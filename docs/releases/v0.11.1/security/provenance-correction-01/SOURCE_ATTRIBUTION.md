# 来源归因结论（SOURCE_ATTRIBUTION）

## 1. 历史候选镜像（原 PR #47 候选 digest）

| 字段 | API | Web |
|---|---|---|
| 镜像 index digest | `sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc` | `sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027` |
| platform manifest digest | `sha256:f12c22c6aba6dad199014034f0e3d2567e013d45ce6181d9d5b4599e3a88287e` | `sha256:808af4c2469b4e80dab155c6c6dbee82f57a8f82190df0a633d31d0ddf264d86` |
| config digest | `sha256:0eb869fd003708f3f4fcfd6a79e8bb588aa9f461ad81bf080b9c0517db73df14` | `sha256:2084aa97a073a9eb382872e64d34e039af45def87fce1a1ef615b0b6daea2500` |
| 内嵌 attestation manifest | `sha256:0c7bd08e5889a31f3392d12f34c43b398730e24836718c32f81b71598a53e021` | `sha256:e104bf1abec929d6b1c98a11e7d5ddea18e03f7cc284f06dbf8dadce2806ac91` |
| 内嵌 provenance | `https://slsa.dev/provenance/v1`（BuildKit SLSA v1，未签名） | 同左 |
| provenance 记录 `vcs:revision` | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` | `73f0ace9d7097118e386edd25654f7b4b4dfa58e` |
| provenance 记录 `vcs:source` | `https://github.com/yaoyongli1974-dotcom/xiangmu.git` | 同左 |
| provenance `configSource.path` | `Dockerfile.api` | `Dockerfile.web` |
| provenance build 时间 | `2026-12-25T16:15:07+08:00` – `16:17:48+08:00` | `2026-12-25T16:17:58+08:00` |
| provenance invocationId | `ra7xt2qj5x7tidtbpyl8t03sb` | `n51jxqzif809bi3ul7avuhx4z` |
| 实际源码 commit | **无法验证（null）** | **无法验证（null）** |
| 源码归因状态 | **SOURCE_ATTRIBUTION_PARTIAL** | **SOURCE_ATTRIBUTION_PARTIAL** |
| 是否仍作为可信来源候选 | 否；已被新候选替代 | 否；已被新候选替代 |

### 关键判定依据

1. 历史候选镜像的 OCI index 中**确实存在** BuildKit SLSA v1 provenance attestation（attestation manifest 位于 index 内，`vnd.docker.reference.digest` 指向 platform manifest；provenance subject digest 与 platform manifest blob SHA256 一致，已实测 recompute）。
2. 但 provenance 记录的 `vcs:revision` 是 `73f0ace`（main 基线），而：
   - `73f0ace` 中 `deploy/Dockerfile.api` 为 `python:3.13-slim`、`deploy/Dockerfile.web` 为原有 nginx 配置；
   - 历史候选镜像内为 Alpine（API `3.25.1`，Web `3.23.8`），含 PR #47 的 Dockerfile 修改；
   - 历史候选镜像构建时间（2026-12-25 16:15–16:17 +08:00）早于 PR #47 commit `d7c7dff` 的提交时间（16:23:46 +08:00）。
3. 因此历史候选镜像实际构建自**未提交工作区**（脏工作树），BuildKit 把当时 HEAD `73f0ace` 记入 `vcs:revision`。`73f0ace` 不能作为这些镜像的源码归因；实际源码 commit 无法由构建记录证明。
4. 结论：历史候选镜像来源归因 **SOURCE_ATTRIBUTION_PARTIAL**（有 BuildKit 构建记录与材料，但源码 commit/构建上下文不可验证；`source_commit=null`，禁止写入推测值）。原 manifest 将 `source_commit` 写为 `73f0ace` 属于错误归因；本专项已将其标记为历史、superseded，并重建新候选。

### 历史候选已验证的部分

- provenance attestation 的 subject digest、predicateType、build 时间、materials（含基础镜像 index digest）均已复核，并已保存到 `evidence/original/{api,web}-original-provenance-attestation.json`。
- 历史镜像内应用源码与 HEAD `backend/app` 逐文件 sha256 一致（前次审查实测 163 文件），但这只是内容比对，不等同于提交级构建证明。
- 未发现历史镜像内嵌 SBOM attestation（仅有 provenance layer）；历史 SBOM 绑定仅为外部记录。

## 2. 新候选镜像（本次重新构建）

| 字段 | API | Web |
|---|---|---|
| 本地 tag | `xiangmu-api:pr47-d7c7dff-provenance` | `xiangmu-web:pr47-d7c7dff-provenance` |
| index digest（docker Id） | `sha256:54d26bacbbe075be42923f68f6a1c404f45459f6efb4f0c0fa108822c9cffd97` | `sha256:e31e677bd1fd07159c01c1074ebc95d90778964c97d26d0aafcdbc5ae61987ff` |
| platform manifest digest | `sha256:5f0cb5106e71afc945e8e11466903950d4e4732c82dbbc31537551d26514d78b` | `sha256:c754476963b6b2602e31cd4f9bfdcb8cb4456d9fe88c1065c3acfd2a57873b6d` |
| config digest | `sha256:2ec7f8c3d10d9c5295709b328c8a08faa8dab1078fc59537a8e6feeb920a3d17` | `sha256:bc7d7f81569900fe9e2726fb980c1319f6f5682a80ba4a43cc4c99666f3ecc01` |
| source_commit | `d7c7dff1183d140949062bf4e725b1bd31a2c1f2` | `d7c7dff1183d140949062bf4e725b1bd31a2c1f2` |
| source_ref | PR #47 head `fix/v0.11.1-container-high-cve-remediation` | 同左 |
| build context commit | `d7c7dff...`（clean worktree，`git status --porcelain` 为空） | 同左 |
| build context tree | `185b9cde8e9eefa527923f205c0881b392c0a6c6` | 同左 |
| Dockerfile path | `deploy/Dockerfile.api` | `deploy/Dockerfile.web` |
| Dockerfile git blob SHA | `902fb86df8717a3db322d80aa412a72b17a72a38` | `5312a02d7e8fba9d47f2333ea1e0d2f77ffc45d1` |
| Dockerfile sha256 | `78563def090dc9ec1ac383a28f46c4f756e7e93084d50c670f26d365793e92a2` | `881666460559553e4b68e3f52599e5e00ff0122ab926ec6f3fc14ad532655aee` |
| provenance `vcs:revision` | `d7c7dff...` | `d7c7dff...` |
| provenance subject digest | `sha256:5f0cb510...d78b`（= platform manifest） | `sha256:c7544769...73b6d` |
| provenance signing | `signature_verified=false`（BuildKit 本地构建 attestation，未做密码学签名） | 同左 |
| 来源归因状态 | **SOURCE_ATTRIBUTION_VERIFIED** | **SOURCE_ATTRIBUTION_VERIFIED** |
| 验证状态 | VERIFIED（来源/材料/上下文/哈希逐项校验通过） | VERIFIED |

注：新候选镜像未推送到任何 registry，未使用正式版本标签，不构成发布。

## 3. 工作区污染核验

- 构建使用 `git worktree add --detach /tmp/opencode/xiangmu-build-d7c7dff d7c7dff` 创建的独立干净工作树；构建开始时 `git status --porcelain` 输出为空（0 行）。
- 构建上下文为仓库根目录（`context=.`），`-f deploy/Dockerfile.api|web`。
- `.dockerignore` 内容来自 `d7c7dff`（blob `e05468342ffe1a26098df7f944cbb518b18333c3`），排除 `.git`、`docs`、`node_modules` 等。
- BuildKit provenance 记录 `vcs:localdir:context=.`、`vcs:localdir:dockerfile=deploy`、`vcs:revision=d7c7dff...`，与干净工作树 HEAD 一致；`git status` 清洁证据及 build context 记录见 `evidence/build/build-context.json`。
- 未使用 Docker build secrets；未发现外部文件注入或不明的构建上下文修改。
- 限制：临时工作树在主机重启后被系统清理；`build-context.json` 在重启后由 Git 对象与提交内容重建/核验（Dockerfile 副本由 `git show d7c7dff:...` 生成，blob/sha256 复算一致；构建日志与 provenance  attestation 保留）。构建时的 clean 状态由执行记录证明，而非持久化 `git status` 原始输出文件。
