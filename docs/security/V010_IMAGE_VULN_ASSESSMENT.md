# v0.1.0 镜像 OS 层漏洞评估（Debian 13 / Alpine 3.23）

> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：安全/运维车道
> 关联文档：[生产安全](../deployment/PRODUCTION_SECURITY.md)、[发布报告](../release/V010_RELEASE_REPORT.md)、[发布检查清单](../release/V010_RELEASE_CHECKLIST.md)

## 0. 结论摘要

- API 镜像（`python:3.13-slim`，Debian 13.8 trixie）不含例外清单时扫描可见 **47 条 OS 层 HIGH 包行**，去重后为 **11 个唯一 CVE**，全部为 `FixedVersion: None`；应用 `.trivyignore.yaml`（11 条时间盒例外）后，`trivy image --severity CRITICAL,HIGH --ignorefile .trivyignore.yaml` 的剩余 HIGH/CRITICAL 为 **0**（2026-12-13 复扫确认）。
- 经逐 CVE 核查 Debian Security Tracker（2026-12-12），**全部为上游未修复**（`<no-dsa>` / `<postponed>`，归为 Minor）。trixie-security 源在基础镜像中**默认已启用**，`apt-get dist-upgrade` 对这批包 **0 项可升级**，即不是版本滞后问题。
- 逐条分析攻击路径后，**在本运行时均不可达**：容器以 uid 10001 非 root 运行，`cap_drop: ALL`、`no-new-privileges:true`、`read_only: true` 根文件系统，应用仅使用 PostgreSQL，不调用 mount/nsenter/infocmp/ACL/Perl/SQLite。
- 判定：**非 P0 阻断项**，按「时间盒风险接受」记录于 `.trivyignore.yaml`，每季度与每次基础镜像升级后复扫；可修复项（CVE-2026-54369 acl）持续跟踪。
- Web 镜像已升级至 `nginx:1.29-alpine`（Alpine 3.23.4）+ `apk upgrade`，复扫 **0 条 CRITICAL/HIGH**。

## 1. 扫描环境与方法

| 项 | 值 |
| --- | --- |
| 扫描工具 | Trivy 0.77.0 |
| 漏洞库 | trivy-db 2026-12-12 |
| 扫描范围 | `--scanners vuln --severity CRITICAL,HIGH` |
| API 镜像 | `deploy/Dockerfile.api`，base `python:3.13-slim`（debian 13.8，构建 2026-11-23） |
| Web 镜像 | `deploy/Dockerfile.web`，base `nginx:1.29-alpine`（Alpine 3.23.4） |
| 命令 | `trivy image --scanners vuln --severity CRITICAL,HIGH <image>` |

## 2. 已消除漏洞（本轮修复）

| 类别 | 包 | 处置 | 复扫结果 |
| --- | --- | --- | --- |
| Python 包噪声 | msgpack 1.1.2、setuptools 70.3.0、urllib3 2.7.0（来自 `pip/_vendor`） | 运行时镜像删除 pip/setuptools/wheel 及其 vendored 库 | Python lang-pkgs 0 条 |
| Debian 可修复项 | libc6、libc-bin、openssl、libssl3t64、libzstd1 | `apt-get --only-upgrade` + `dist-upgrade` | 0 条 |
| Web 镜像 | brotli-libs、libcrypto3、libssl3 等 | 升级 nginx 1.29-alpine + `apk upgrade` | 0 条 CRITICAL/HIGH |

## 3. 残余 OS 漏洞与可达性判断

| CVE | 包 | Debian trixie 状态 | trixie 修复版本 | 攻击路径 | 本运行时可达 |
| --- | --- | --- | --- | --- | --- |
| CVE-2026-76642 | util-linux（多子包） | vulnerable / no-dsa Minor | 无 | 本地用户借 `X-mount.idmap`/`owner` 钩子提权，需特权 mount/fstab 路径 | 否 |
| CVE-2026-78408 | util-linux（nsenter） | vulnerable / no-dsa Minor | 无 | 特权操作者 `nsenter --join-cgroup` 指向攻击者容器 | 否 |
| CVE-2026-78409 | util-linux（mount） | vulnerable / no-dsa Minor | 无 | fstab 授权条目 + `X-mount.subdir` 挂载宿主路径 | 否 |
| CVE-2026-78410 | util-linux（mount） | vulnerable / no-dsa Minor | 无 | fstab + SUID mount + `X-mount.owner` 重定向 bind | 否（no-new-privileges 中和 SUID） |
| CVE-2026-54369 | acl（libacl1） | vulnerable / no-dsa（将随 point release 修复） | 无 | 特权调用者跟随攻击者路径的符号链接穿越 | 否（应用不使用 ACL API） |
| CVE-2025-69720 | ncurses（多子包） | vulnerable / no-dsa Minor | 无 | `infocmp` 处理构造 terminfo 的栈溢出 | 否（不执行 infocmp） |
| CVE-2026-119373 | sqlite3（libsqlite3-0） | vulnerable / no-dsa Minor | 无 | FTS5 负 rowid + prefix MATCH 堆溢出 | 否（不加载 SQLite） |
| CVE-2026-119374 | sqlite3 | vulnerable / no-dsa Minor | 无 | FTS5 secure-delete 索引损坏堆溢出 | 否（不加载 SQLite） |
| CVE-2026-119379 | sqlite3 | vulnerable / no-dsa Minor | 无 | session 扩展 changeset 堆溢出 | 否（不使用 session 扩展） |
| CVE-2026-16742 | systemd（libsystemd0/libudev1） | vulnerable / no-dsa Minor | 无 | systemd-homed 组成员提权 | 否（无 systemd-homed，非 PID 1） |
| CVE-2026-9538 | perl（perl-base） | vulnerable / postponed Minor | 无 | Archive::Tar `_read_tar` 内存耗尽 | 否（未安装 Archive::Tar） |

来源：`https://security-tracker.debian.org/tracker/<CVE-ID>`，访问日期 2026-12-12。

## 4. 采用的收敛控制（与漏洞无关的纵深防御）

- 容器非 root（uid 10001 / nginx uid 101），`cap_drop: [ALL]`，`no-new-privileges:true`，`read_only: true` + tmpfs `/tmp`。
- API 仅跑 Python 运行时，镜像内删除构建工具与 pip/setuptools。
- 运行时仅 PostgreSQL，不引入 SQLite、Perl、ncurses 交互路径。
- 数据库最小权限与 RLS（见 [RLS 设计](../security/RLS_DESIGN.md)）。

## 5. 接受与跟踪决策

| 项 | 决策 | 依据 | 复核时间 |
| --- | --- | --- | --- |
| 11 个唯一 CVE / 47 条 OS HIGH 包行 | 时间盒接受（`.trivyignore.yaml`，应用后剩余 0） | 上游未修复 + 运行时不可达 + 纵深防御在生效 | 2026-03-12 或基础镜像升级后 |
| CVE-2026-54369 | 跟踪修复 | Debian 明确将随 trixie point release 修复 | 每次 point release 后 |
| CVE-2026-9538 | 视为扫描映射噪声 | 脆弱模块 Archive::Tar 不在镜像内 | 同上 |

## 6. 复核与升级路径（待验证）

- **待验证**：切换至 `python:3.13-slim` 更新的 point release（13.9+）后复扫，确认 11 个唯一 CVE 是否被上游修复，并在修复后移除对应 ignore 条目。
- **备选**：评估 distroless / Alpine Python 镜像，进一步缩小 OS 包面。若采用，需重验 psycopg 二进制兼容、gunicorn 启动与健康检查。
- **待验证**：在 CI 的 `dependency-scan`/`trivy` job 中强制读取 `.trivyignore.yaml`，并输出「被忽略项清单」到构建日志，避免静默忽略。
- **未执行**：本轮未在 CI 实跑 trivy（仅本地执行）；未创建 `.trivyignore` 之外的白名单机制。
