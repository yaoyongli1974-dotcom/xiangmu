# 筑序前端（v0.1.0）

基于 **React 19 + TypeScript + Vite + Ant Design 5 + React Router 7 + TanStack Query 5** 的多租户项目交付平台前端。

前端只调用真实的 `/api/v1` 接口，不包含 mock 数据或“演示成功”开关。空状态、加载状态与错误状态均由真实请求结果驱动。

## 环境要求

- Node.js >= 20.19（当前验证版本 24.15.0）
- npm >= 10（当前验证版本 11.12.1）
- 后端 FastAPI 服务监听 `http://localhost:8000`

## 快速开始

```bash
cd frontend
npm install            # 或 npm ci（有 package-lock.json）
cp .env.example .env   # 按需修改 API 地址
npm run dev            # http://localhost:5173
```

开发服务器将 `/api` 代理到 `VITE_API_PROXY_TARGET`（默认 `http://localhost:8000`）。若希望浏览器使用同源相对路径（推荐，避免 CORS 与 Cookie 问题），将 `VITE_API_BASE_URL` 设为空：

```dotenv
VITE_API_BASE_URL=
VITE_API_PROXY_TARGET=http://localhost:8000
```

默认 `VITE_API_BASE_URL=http://localhost:8000`，此时请求直接发送到后端，后端需允许对应来源的 CORS 与 credentials。

## 验证命令

```bash
npm run typecheck   # tsc app + node 配置
npm run lint        # ESLint 9 flat config
npm run build       # typecheck + vite build（产物 dist/）
npm test -- --run   # vitest 单次运行
```

## 路由与页面

| 路由 | 页面 | 接口 |
| --- | --- | --- |
| `/login` | 登录 | `POST /api/v1/auth/login` |
| `/dashboard` | 工作台（项目数、成员数） | `GET /projects`、`GET /tenants/{id}/memberships`（取 `total`） |
| `/tenants` | 我的租户、创建租户 | `GET /tenants`（并结合 `/auth/me`）、`POST /tenants` |
| `/organizations` | 组织树、创建/编辑/删除 | `/organizations` |
| `/projects` | 项目分页、搜索、创建 | `/projects` |
| `/projects/:id` | 项目概览、成员增删与角色 | `/projects/{id}`、`/projects/{id}/members`、`/roles`、`/tenants/{id}/memberships` |
| `/settings/roles` | 角色列表、权限查看、创建角色 | `/roles`、`/permissions`（创建提交 `permission_codes`） |
| `/settings/audit` | 审计筛选与分页（只读） | `/audit` |
| `/403`、`*` | 无权限 / 不存在 | — |

路由守卫仅依据前端认证状态做跳转；**菜单隐藏与页面权限提示只是交互体验，不构成授权控制**。服务端始终对每个请求执行 RBAC、租户上下文与数据范围校验，前端隐藏的菜单被直接访问 API 时仍会收到 403。

## 认证与会话

- access token 只保存在内存（`src/auth/session.ts`），不写入任何持久化存储。
- 当前后端在登录/刷新响应中返回 `refresh_token`（尚未下发 HttpOnly cookie），因此 refresh token 暂存于 `sessionStorage`，仅当前标签页可见，退出/过期即清除；这比 `localStorage` 暴露面小。后端改为 HttpOnly cookie 后可直接移除该回退。
- 所有请求使用 `credentials: "include"`；刷新页面时用 `POST /auth/refresh` 恢复会话。
- 业务请求遇到 401 时自动尝试刷新一次并重放原请求；刷新失败会清空令牌、清空 TanStack Query 缓存并回到登录页。
- 租户切换调用 `POST /auth/switch-tenant` 并清空全部查询缓存。**当前后端尚未实现该路由**（返回 404）；前端会提示并保留原租户会话，不会伪造切换成功。

## API 客户端

`src/api/client.ts` 统一封装：

- base URL：`VITE_API_BASE_URL`（默认 `http://localhost:8000`）+ `/api/v1`；开发时可设为空走 Vite 代理
- Bearer JWT、`credentials: include`
- 统一错误 JSON `{ code, message, request_id, details }` → `ApiError`
- `ApiError` 暴露 `status`、`code`、`requestId`、`isForbidden`、`isNotFound`、`isLockout`
- 登录限流（429 / `rate_limited` 等）在登录页显示专门的锁定提示

类型定义在 `src/api/types.ts`，已按当前后端 `identity/tenancy/organization/project/audit` 的 Pydantic schema 对齐：权限码采用 `resource.action`（如 `project.read`）、`/auth/me` 为扁平结构、成员角色传 `role_codes`、创建角色传 `permission_codes`、项目成员按 `user_id` 删除。`src/api/normalize.ts` 在边界处处理分页/数组、组织树与兼容字段。

## 目录结构

```text
frontend/
├── src/
│   ├── api/            # client + auth/tenants/organizations/projects/members/roles/audit + types
│   ├── auth/           # AuthContext、内存 token、路由守卫
│   ├── components/     # AppShell、ErrorBoundary、PageHeader、状态组件
│   ├── pages/          # 登录/租户/工作台/组织/项目/项目详情/角色/审计/错误页
│   ├── test/           # setup + 单元/组件测试
│   ├── utils/          # 日期、状态、权限标签
│   ├── App.tsx         # ConfigProvider、QueryClient、AuthProvider、Router
│   ├── router.tsx      # React Router 7 路由表
│   ├── queryClient.ts
│   ├── main.tsx
│   └── styles.css
├── .env.example
├── eslint.config.js
├── index.html
├── package.json
├── tsconfig.json
├── tsconfig.node.json
├── vite.config.ts
└── vitest.config.ts
```

## 测试

- `src/test/login.test.tsx`：登录必填/邮箱格式校验、429 锁定提示。
- `src/test/api-client.test.tsx`：统一错误映射、429、非 JSON 错误、Bearer 注入。
- `src/test/projects-empty.test.tsx`：项目列表真实空状态渲染。
- `src/test/route-guard.test.tsx`：未登录访问受保护路由重定向到 `/login`。
- `src/test/contract-normalize.test.tsx`：`/auth/me` 扁平响应与项目成员扁平行的归一化。

## 已知边界

- 后端当前未实现 `POST /auth/switch-tenant`。前端保留真实调用与失败提示；后端补齐后无需修改页面。
- 后端审计接口暂不支持操作人筛选参数。动作筛选由服务端执行；操作人筛选仅作用于当前已加载页，并在页面明确提示。
- 组织更新契约仅支持 `name/node_type/sort_no`；编辑弹窗中组织编码与上级组织为只读并说明原因。
- 前端没有文件上传页面（不在本次前端范围内）；审计只读；角色只支持创建与查看权限，编辑权限集合后续接入。
- 角色创建要求至少勾选一个权限；若权限目录加载失败或账号无 `role.manage`，新建按钮禁用并显示原因。
- 服务端接口仍按租户隔离与 RBAC 强制校验；所有前端权限隐藏都只是体验优化。
