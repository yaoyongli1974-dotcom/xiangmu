# 风险登记（RISK_REGISTER）

| 编号 | 严重程度 | 事实 | 影响 | 处理结果 | 需负责人决策 |
|---|---|---|---|---|---|
| PC01-R01 | P1 | 历史候选镜像 provenance 记录 `vcs:revision=73f0ace`，但镜像含未提交的 PR #47 Dockerfile 修改；实际源码 commit 无法验证（`source_commit=null`，`SOURCE_ATTRIBUTION_PARTIAL`） | 历史镜像不能作为“来源已验证”的候选；原 manifest 的 `source_commit=73f0ace` 归因错误 | 保留历史证据与镜像；manifest 标记 historical + superseded；重新构建新候选 `d7c7dff` 并取得干净 provenance | 是（是否接受历史镜像仅作历史留存、不再作为发布候选） |
| PC01-R02 | P1 | 历史/新候选的 BuildKit attestation（provenance、SBOM）均为本地未签名 in-toto JSON（`signature_verified=false`，`cryptographic_attestation=false`） | 无法提供密码学签名级供应链证明；只能证明 OCI 内容哈希绑定与本地构建记录 | 如实记录 `PARTIALLY_VERIFIED`；不宣称签名证明；验证脚本禁止将 false 解释为 VERIFIED | 是（是否需要 sigstore/notation 等签名基础设施，超出本任务范围） |
| PC01-R03 | P2 | Dockerfile 使用浮动基础镜像标签（`python:3.13-alpine`、`nginx:1.29-alpine`、`node:24-alpine`）并执行 `apk upgrade` | 未来重新构建会解析到不同 digest，当前证据不可跨构建复用 | 本专项记录本次实际解析的 index/platform digest；未修改 Dockerfile（按授权边界） | 是（是否在后续发布流水线固定 digest 或自动重新生成证据） |
| PC01-R04 | P2 | 新候选镜像未推送到 registry（本地构建），OCI tar 未提交仓库（仅提取 attestation/SPDX/descriptor 等） | 独立审查者不能在 registry 侧验证签名/attestation 分发；需依赖仓库内证据与本地镜像 | 已归档完整 attestation/SPDX/manifest/checksum 与镜像 inspect；未自动推 registry（禁止） | 是（是否授权推送候选镜像/制品库） |
| PC01-R05 | P2 | 历史 GHCR `v0.11.1` 标签仍指向旧失败基线镜像（API `272488...` HIGH 53；Web `469b09c...` HIGH 6）；v0.11.1 Release 不存在；Tag 仍指向 main `73f0ace`（不含 PR #47） | 若误用 GHCR v0.11.1 或旧 Tag 会发布/使用旧漏洞镜像 | 本专项未修改 Tag/Release/GHCR；manifest 明确候选非正式发布；保留旧失败证据 | 是（后续正式发布准备与旧镜像处置需单独授权） |
| PC01-R06 | P3 | 历史镜像 SBOM 无内嵌 attestation，仅外部 digest+file hash 绑定；历史 SBOM 生成器为 syft 1.31.0 | 历史 SBOM 绑定等级仅 PARTIALLY_VERIFIED | 保存外部 binding 记录并如实标注；新候选改用镜像内嵌 BuildKit SBOM attestation（仍为未签名 PARTIALLY_VERIFIED） | 否 |
| PC01-R07 | P3 | Web 镜像 Trivy 目标 OS 标签显示 `alpine 3.23.4`，镜像 `/etc/alpine-release` 与 `alpine-release` 包为 `3.23.8` | 仅为 Trivy OS 标签检测现象，包版本/漏洞计数基于实际包清单 | 记录于文档；重扫复现且 0 漏洞 | 否 |
| PC01-R08 | P3 | 构建临时工作树在主机重启后清理；`build-context.json` 事后由 Git 对象/提交与保留的构建日志/attestation 生成 | 构建时 `git status` 清洁状态无独立持久化日志文件（仅有执行记录与 attestation `vcs:revision`） | 保留构建日志、provenance attestation、Dockerfile 副本与 Git blob/sha256 复算证据 | 否 |
| PC01-R09 | P3 | 运行时验证为短时功能测试（健康检查、DB/Redis、HEALTHCHECK、优雅退出），未做长时压测/生产 compose 完整网络验证 | 残余稳定性风险 | 记录未验证范围 | 否（发布前建议 staging 验证） |

## P0 检查

- 未覆盖/删除历史证据：否（哈希核对一致）。
- 未猜测填写 `source_commit`：新候选由干净 `d7c7dff` 构建并有 provenance；历史候选 `source_commit=null`。
- 未用当前标签冒充历史基础 digest：历史基础 digest 来自历史 provenance materials。
- SBOM 绑定真实且声明等级准确：是（含未签名声明）。
- manifest digest 一致：验证脚本强制。
- checksums/归档一致：由验证脚本与解包校验验证。
- 未发现凭据/Secret 泄露：验证脚本扫描通过。
- 未执行未授权 Tag/Release/正式镜像操作：是。
- 历史扫描与原镜像 digest 对应：保留未改。
