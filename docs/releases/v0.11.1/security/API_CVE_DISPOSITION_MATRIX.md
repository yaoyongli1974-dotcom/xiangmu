# API 基线 16 个唯一 HIGH CVE 处置矩阵

基线镜像 `ghcr.io/yaoyongli1974-dotcom/xiangmu/api@sha256:272488e12b57566e04345f62ab50a3e3b055e654efde52bb46415274194f98cd`；Trivy 0.77.0；53 条 HIGH finding / 16 个唯一 CVE；全部 Debian 13 基础系统包，`FixedVersion=None`。

| CVE | 受影响包（代表） | 当前版本 | FixedVersion | 基线状态 | 治理方案 | 候选结果 |
|---|---|---|---|---|---|---|
| CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base/bin | 6.5+20250216-2 | None | Debian 13 无可用修复 | 切换 `python:3.13-alpine` 运行时并重扫 | 消除（0 finding） |
| CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | None | 同上 | 同上 | 消除 |
| CVE-2026-119374 | libsqlite3-0 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-119379 | libsqlite3-0 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-119586 | libsqlite3-0 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-146838 | libc6, libc-bin | 2.41-12+deb13u6 | None | 同上 | 同上 | 消除 |
| CVE-2026-154739 | libsqlite3-0 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-154740 | libsqlite3-0 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-16742 | libsystemd0, libudev1 | 257.13-1~deb13u1 | None | 同上 | 同上 | 消除 |
| CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | None | 同上 | 同上 | 消除 |
| CVE-2026-76642 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 2.41.5-0+deb13u1 | None | 同上 | 同上 | 消除 |
| CVE-2026-78408 | 同上 util-linux 家族 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-78409 | 同上 util-linux 家族 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-78410 | 同上 util-linux 家族 | 同上 | None | 同上 | 同上 | 消除 |
| CVE-2026-91094 | dpkg | 1.22.22 | None | 同上 | 同上 | 消除 |
| CVE-2026-9538 | perl-base | 5.40.1-6+deb13u1 | None | 同上 | 同上 | 消除 |

说明：未以“应用未调用”为豁免依据；通过更换基础发行版移除受影响 Debian 系统包，并在 Alpine 候选镜像中执行 `apk upgrade --no-cache` 消除可修复包。候选镜像真实扫描结果：CRITICAL=0、HIGH=0、MEDIUM=0、LOW=0（见 `candidate/api-trivy.json`）。

运行时兼容性验证：`python:3.13-alpine` + `libpq` 下 FastAPI 启动、`/healthz` 返回 200、非 root UID 10001、后端全量测试 543 passed（见运行时回归报告）。
