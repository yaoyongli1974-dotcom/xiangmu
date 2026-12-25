# 发布安全门禁复验报告

- 复验对象：`.github/workflows/release.yml`、`scripts/release_tools.py`、`scripts/release_evidence.py` 与候选镜像证据。
- 真实发布 run `51636989766` 的失败被保留：Trivy 门禁阻止了含 HIGH 漏洞镜像发布（预期行为，未绕过）。
- 已核验门禁项：
  - Annotated Tag：`verify-annotated-tag v0.11.1 73f0ace...` PASS（对象类型 `tag`，未改动 Tag）；
  - 版本一致性：`check_version_consistency.sh --tag v0.11.1` PASS；
  - Trivy CRITICAL/HIGH 阻断：基线镜像门禁失败（API 53 HIGH、Web 6 HIGH），候选镜像门禁 exit 0（API/Web 均 CRITICAL=0、HIGH=0）；未使用 `--ignore-unfixed`、未降低阈值、未添加 allowlist；
  - SBOM：`syft 1.31.0` 生成 source/api-image/web-image SPDX JSON，`validate_spdx_document` 结构/组件数/绑定校验通过；
  - 证据包：`release_tools.write_evidence_bundle` 生成 `checksums.sha256` 与 `xiangmu-v0.11.1-security-remediation-evidence.tar.gz`（+ `.sha256`），`sha256sum -c` 全部成功（14 个文件 + tar.gz）。
- 负向保障：`test_release_supply_chain.py` 60 项（含 Lightweight Tag、错误 commit、版本不一致、Critical/High 门禁、SPDX 损坏/重复 SPDXID/digest 不匹配、checksums 篡改/缺失、publish 阻断链、__main__ 顺序、tag fetch）通过。
- 结论：若以候选镜像进行正式发布构建并满足门禁（CRITICAL=0、HIGH=0、SBOM/digest 绑定、证据包完整），现有 Release Workflow 可安全完成发布；本轮不触发正式发布，不创建 Tag/Release。
