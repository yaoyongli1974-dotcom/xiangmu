# v0.9.1 安全报告（SECURITY REPORT）

- 基线：v0.9.0（`02ae532`）
- 范围：依赖漏洞、密钥扫描、容器/镜像、RLS 运行时、权限边界、上传/存储（既有能力回归）
- 环境：PostgreSQL 17.12、Node 24、Python 3.13

## 1. 依赖漏洞扫描

### 1.1 运行时依赖（生产镜像等价环境）

在仅安装 `backend` 运行时依赖（`pip install .`，与 `deploy/Dockerfile.api` 一致）的干净虚拟环境中执行：

```text
python -m pip_audit --local --skip-editable
→ No known vulnerabilities found
（仅 xiangmu-backend 自身因未发布 PyPI 被跳过审计）
```

前端：

```text
npm audit --omit=dev --audit-level=high
→ found 0 vulnerabilities
```

### 1.2 开发/工具链环境（已接受的风险）

完整开发虚拟环境中额外安装了 `semgrep 1.189.0`（CI 的 `semgrep (informational)` 步骤临时安装，不在 `pyproject.toml`，
不进入 API 镜像）。其传递依赖在审计时报告 6 个已知漏洞：

| 包 | 当前版本 | 漏洞数 | 修复版本 | 关系 | 是否进入运行时 |
| --- | --- | --- | --- | --- | --- |
| `mcp` | 1.29.0 | 5（CVE-2026-59951 / 116685 / 116684 / 116686 / 115563） | 1.30.0 / 2.2.0 | `semgrep` 精确 pin `mcp==1.29.0` | 否（仅开发者/CI 静态扫描工具） |
| `wcmatch` | 8.5.2 | 1（CVE-2026-132276） | 11.2 | `semgrep` 要求 `wcmatch~=8.3` | 否 |

**不能直接升级的依据**：semgrep 1.189.0 在元数据中精确固定 `mcp==1.29.0`、`wcmatch~=8.3`；
强制升级会破坏 semgrep 依赖解析或其运行兼容性，且这两个包不参与平台请求处理、不接触租户数据。

**风险接受记录（P2）**：

- 影响面：仅开发者本机与 CI 的 semgrep 静态扫描进程；API/Web 镜像与运行时不安装 semgrep；
- 临时控制：semgrep 扫描步骤保持 informational（不阻断构建），但 gitleaks / pip-audit（运行时干净环境）/
  npm audit / trivy HIGH-CRITICAL 均为强制门禁；
- 后续：跟踪 semgrep 上游升级，待其放宽 mcp/wcmatch 约束后升级并复扫；
- 复评时间：v0.10.0 规划前。

## 2. 密钥与敏感信息

```text
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest detect --source /repo
→ 114 commits scanned, no leaks found (EXIT 0)
```

- 未提交 `.env`、数据库密码或生产数据（gitleaks 全历史扫描）；
- 收款幂等指纹不包含银行账号/身份证号；日志仅记录租户/合同/收款 id 与业务金额，不记录敏感凭证；
- 审计记录保留操作主体、租户、项目、实体、动作、时间与摘要。

## 3. RLS 与租户隔离（运行时）

详见 `RLS_RUNTIME_EVIDENCE.md`（98 条证据，0 FAIL，全部以 `app_runtime` 执行）：

- 8 张 v0.9.0 业务表：RLS `ENABLE` + `FORCE`，策略 `p_<table>_tenant_isolation`，`tenant_id` 不可变触发器；
- 跨租户 SELECT/UPDATE/DELETE 均为 0 行，跨租户 INSERT 被 42501 拒绝；
- 未设置租户上下文读取 0 行；连接池归还后上下文重置（归还后 0 行）；
- `contract_versions` / `cost_record_history` 仅 `SELECT,INSERT`，UPDATE/DELETE/TRUNCATE 被拒绝；
- 运行角色 `app_runtime` 非表 owner、非 superuser、无 `BYPASSRLS`，`TRUNCATE` 全部拒绝。

## 4. 权限边界

见 `RBAC_VERIFICATION_REPORT.md`：修复 F-091-09（成员身份越权读取财务明细），
正向/负向 13 个场景、6 类角色 × 9 项能力全部通过；`business.read` 不授予明细；
未授权项目 403/404 且不返回业务数据；跨租户 404/空。

## 5. 事务与并发安全

- 收款/变更审批使用合同行锁 + 唯一约束 + 状态机；同 Key 并发仅一笔，重复审批/冲销 409；
- 失败事务不留下收款行与审计（测试断言）；
- 金额全程 `Decimal`/`NUMERIC(18,2)`，无浮点。

## 6. 前端与构建

- 前端 `npm run build` 通过；单入口 bundle 1.8 MB（gzip ≈ 533 KB）。评估：合同/成本/工作台页面与既有页面共享
  AntD 与常用组件，路由级 `React.lazy` 可拆分但需改造全部路由与加载态，风险/收益比不适合本加固版本；
  记录为 **P3**，建议 v0.10.0 做路由级代码分割；
- 未引入新依赖（仅新增 API 客户端方法与提示 UI），`npm audit --omit=dev` 0 漏洞。

## 7. CI 安全门禁

`.github/workflows/security.yml` 保持：
secret-scan（gitleaks，阻断）、dependency-scan（pip-audit + npm audit，阻断）、
trivy 镜像 HIGH/CRITICAL（阻断）、semgrep（informational）。本版未删除或放宽任何规则。
实际运行结果见 `FINAL_ACCEPTANCE_REPORT.md`。

## 8. 结论

- 无未解决 P0/P1 安全问题；
- 运行时依赖 0 已知漏洞；工具链传递依赖风险已隔离并记录接受；
- **PASS（安全口径）**，附 P2 风险接受（semgrep 工具链）与 P3（bundle 体积）。
