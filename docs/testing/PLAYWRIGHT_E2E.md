# Playwright 浏览器 E2E 测试

> 状态：已执行（本地真实栈） | 版本：v0.1.0 | 日期：2026-12-13
> 任务：V010-IMPLEMENTATION（P1-02 门禁闭环）
> 关联文档：[V010_RELEASE_REPORT.md](../release/V010_RELEASE_REPORT.md)、[PRODUCTION_SECURITY.md](../deployment/PRODUCTION_SECURITY.md)、[.github/workflows/ci.yml](../../.github/workflows/ci.yml)

本文档记录 v0.1.0 浏览器级端到端测试的真实工程结构、执行方式、已执行结果与限制。所有数字均来自实际运行输出；未执行项显式标注 NOT EXECUTED。

## 1. 目的

后端 API 集成测试与 RLS 安全测试只能证明服务端契约；浏览器测试补充证明：

- 真实前端构建产物经 Nginx 提供，真实 FastAPI + PostgreSQL 17 + Redis 作为后端。
- 登录、刷新、登出等会话行为在真实 Cookie 策略下成立。
- 访问令牌不进入 localStorage/sessionStorage；刷新令牌不可被 JavaScript 读取。
- 跨租户访问在 UI 和 HTTP 两层均被拒绝（不仅菜单隐藏）。
- 权限变化反映到实际访问结果。

## 2. 工程结构

```
e2e/
├── package.json          # @playwright/test 1.56.1, typescript 5.9.3
├── package-lock.json     # 支持 npm ci
├── tsconfig.json         # strict + noUncheckedIndexedAccess
├── playwright.config.ts  # chromium only, 1 worker, retain-on-failure
├── global-setup.ts       # 校验 /healthz、/readyz(db+redis)、/api/v1/version
├── fixtures/api.ts       # 建租户/用户/邀请/项目，唯一化 email 与 code，readError
├── auth.spec.ts          # 5 tests
├── tenant-isolation.spec.ts # 2 tests
├── project-workflow.spec.ts # 1 test
├── session-security.spec.ts # 3 tests
├── audit.spec.ts         # 1 test
└── README.md
scripts/e2e/run.sh        # 临时 env → compose up → 等待 ready → playwright → down
```

测试与 `frontend/` 的 Vitest 单元测试完全分离；`e2e/` 独立 `package.json`，不污染前端构建依赖。

## 3. 执行环境

| 项目 | 值 |
| --- | --- |
| 运行方式 | Docker Compose 全栈（postgres:17 + redis:7-alpine + api + nginx web） |
| 前端 | Vite 生产构建产物，经 Nginx 同源提供，`/api/` 反代到 api:8000 |
| 浏览器 | Chromium（Playwright 1.56.1 自带版本） |
| baseURL | `E2E_BASE_URL`，默认 `http://localhost:8080` |
| Cookie | `ENV=local` 下 `Secure=false`（仅本地 HTTP）；生产 `COOKIE_SECURE=true` 走 TLS |
| 并发 | `workers: 1`、`fullyParallel: false`（共享数据库状态，串行保证可重复） |
| 重试 | CI 下 `retries: 1`；本地 0 |
| 失败证据 | trace / screenshot / video 均 `retain-on-failure` |

## 4. 用例清单（12 tests）

### 4.1 auth.spec.ts（5）

| 用例 | 断言重点 |
| --- | --- |
| 登录成功进入应用 | 表单提交后跳转、`/auth/me` 返回用户与当前租户、Header 展示用户名 |
| 错误密码提示 | 显示统一错误码文案，不泄漏账号是否存在 |
| 锁定后提示 | 连续失败触发 429，UI 显示限流/稍后再试提示 |
| 刷新后保持登录 | 页面 reload 后仍认证（刷新令牌走 HttpOnly Cookie） |
| 登出回到登录页 | 清空内存 token，跳转 `/login` |

### 4.2 session-security.spec.ts（3）

| 用例 | 断言重点 |
| --- | --- |
| 刷新令牌不进入 JS 可读存储 | `localStorage`/`sessionStorage` 无 access/refresh token；cookie `xiangmu_refresh` 为 HttpOnly（`context.cookies()` 可见 `httpOnly: true`） |
| 刷新令牌轮换 | 一次 `/auth/refresh` 成功后旧值重放返回 401 `refresh_reuse`，整族撤销 |
| 登出后刷新失败 | 登出后再 `/auth/refresh` 返回 401（family 撤销），证明 [logout 修复](../security/AUDIT_POLICY.md) 生效 |

### 4.3 tenant-isolation.spec.ts（2）

| 用例 | 断言重点 |
| --- | --- |
| 仅见授权租户 | A 用户租户列表只含 A；切换未授权 B 返回 403 `tenant_forbidden` |
| 跨租户项目/审计访问被拒 | 直接访问 B 项目详情返回 404（不泄漏存在性）；B 审计不可见；UI 与服务端双拒绝 |

### 4.4 project-workflow.spec.ts（1）

| 用例 | 断言重点 |
| --- | --- |
| 创建组织 → 创建项目 → 添加成员 → 查看详情 | 每步真实 API 201/200，列表与详情出现真实记录，成员角色正确展示 |

### 4.5 audit.spec.ts（1）

| 用例 | 断言重点 |
| --- | --- |
| 审计记录可查与动作过滤 | 真实 `audit_events` 返回；`action=` 过滤命中；分页 `page=2&page_size=10` 生效；只读无编辑入口 |

## 5. 已执行结果（真实）

- 命令：`cd e2e && CI=1 E2E_BASE_URL=http://localhost:8080 npx playwright test`
- 结果：**12 passed, 0 failed, 0 skipped**（约 17.6s，exit 0）
- 报告：`e2e/playwright-report/index.html`；`e2e/test-results/.last-run.json` 状态 `passed`
- 前置：`scripts/e2e/run.sh` 全量重建 compose 栈，`/readyz` 返回 `{status:ready,db:ok,redis:ok}`

E2E 同时验证了本轮两个真实缺陷修复：

1. logout 撤销 refresh 家族（`session-security.spec.ts` 断言 401）。
2. web 镜像同源 API 基址（登录页真实可用，无 CSP `connect-src` 拒绝）。

## 6. CI 集成

`.github/workflows/ci.yml` 的 `e2e-playwright (nginx + FastAPI + postgres:17 + redis)` job：

- 构建真实 compose 栈、`npx playwright install --with-deps chromium`、运行测试。
- 失败时 `if: always()` 上传 `e2e/playwright-report` 与 `e2e/test-results`（含 trace/screenshot）。
- 非 `continue-on-error`，且已列入 main 分支保护的必需检查（13 项之一）。
- 禁用「失败改 skip」「重试掩盖持续失败」：CI 重试上限 1 次，最终失败仍阻断。

## 7. 浏览器矩阵

| 浏览器 | 状态 |
| --- | --- |
| Chromium | 已覆盖 |
| Firefox | NOT EXECUTED（后续扩展） |
| WebKit | NOT EXECUTED（后续扩展） |

## 8. 限制与已知偏差

| 项 | 说明 | 状态 |
| --- | --- | --- |
| Secure Cookie 真实 TLS | 本地为 HTTP，`Secure=false`；生产需在 TLS 环境复验 `Secure` 生效 | NOT EXECUTED（需预发 TLS） |
| 沙箱 CAP 限制 | 本机 `cap_drop: ALL` 下 redis entrypoint 降权失败；已用 `entrypoint: [redis-server]` 修复，CI runner 正常 | 已解决 |
| 跨租户文件访问 UI 层 | 文件元数据隔离已有 API/RLS 测试覆盖；浏览器层未单独设用例 | 部分（API 已证） |
| 多浏览器/移动端 | 仅桌面 Chromium | NOT EXECUTED |

## 9. 复现步骤

```bash
# 1. 准备 env（测试口令，勿提交）
cp .env.example /tmp/opencode/main.env   # 填入 REDIS_PASSWORD 等
# 2. 启动全栈
docker compose --env-file /tmp/opencode/main.env -p xmmain up -d --build
# 3. 等待 /readyz=ready，运行 E2E
cd e2e && npm ci && npx playwright install --with-deps chromium
CI=1 E2E_BASE_URL=http://localhost:8080 npx playwright test
# 4. 清理
docker compose --env-file /tmp/opencode/main.env -p xmmain down -v
```
