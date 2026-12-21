# 私有化部署
> 状态：草稿（待评审） | 版本：v0.1.0 | 日期：2026-12-12
> 任务：V010-IMPLEMENTATION | 责任人：DOC（文档车道）
> 关联文档：[部署架构](../architecture/DEPLOYMENT_ARCHITECTURE.md)、[生产安全](./PRODUCTION_SECURITY.md)、[备份恢复](../operations/BACKUP_RESTORE.md)、[迁移政策](../database/MIGRATION_POLICY.md)

## 1. 部署形态

v0.1.0 私有化为**单租户、同源、单机 Docker Compose**：

- 同一代码库、同一后端镜像，仅配置与密钥不同；不为私有化拉分支。
- 前端静态资源与 API 同源：`/` 由 Nginx 托管 SPA，`/api/v1` 反代到 API。
- 数据库 PostgreSQL 17 不暴露公网；仅 API 与迁移容器可访问。
- 文件使用本地存储卷；不引入 S3、Redis、Celery。
- 迁移作为一次性 `migrate` 服务执行，成功后才启动 API。

```mermaid
graph TB
    U[浏览器] -->|HTTPS 443 或内网 8080| FE[frontend Nginx]
    FE -->|/api/v1| API[api FastAPI]
    API -->|SQL app_runtime| DB[(PostgreSQL 17)]
    M[migrate 一次性] -->|DDL migration_owner| DB
    API -->|文件读写| VOL[(uploads 卷)]
    BK[backup 作业] -->|pg_dump| DB
    BK -->|归档| BKV[(backups 卷/外置)]
```

## 2. 目录与文件

```text
deploy/
├── docker/
│   ├── backend.Dockerfile
│   └── frontend.Dockerfile
├── nginx/
│   └── default.conf
└── postgres/
    └── init/
        └── 00_roles.sh
compose.yaml
.env.example
.dockerignore
Dockerfile -> deploy/docker/backend.Dockerfile（或在 compose 中指定）
```

## 3. 后端镜像（多阶段）

```dockerfile
# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential libpq-dev \
 && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /src
COPY backend/pyproject.toml backend/README.md ./
RUN pip install --upgrade pip && pip install .

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 curl \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=10001:10001 backend/app ./app
COPY --chown=10001:10001 backend/alembic ./alembic
COPY --chown=10001:10001 backend/alembic.ini ./

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--proxy-headers"]
```

要求：

1. 构建阶段与运行阶段分离，运行镜像不含编译器。
2. 非 root 用户 `10001`，无 home，无 shell。
3. 不复制 `.env`、测试、文档、Git。
4. 镜像只装运行依赖；迁移工具包含在同一镜像，供 `migrate` 服务使用。
5. 启动命令不执行迁移。

## 4. 前端镜像

```dockerfile
# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY deploy/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
USER 101:101
EXPOSE 8080
```

说明：`nginx-unprivileged` 默认监听 8080，避免容器内绑定 80 需要 root。静态资源带内容哈希，长缓存；`index.html` 不缓存。

## 5. Compose 服务

```yaml
name: xiangmu

services:
  db:
    image: postgres:17
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres_superuser_password
    secrets:
      - postgres_superuser_password
      - migration_owner_password
      - app_runtime_password
      - backup_operator_password
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./deploy/postgres/init:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres -d ${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 10
    networks: [internal]

  migrate:
    build:
      context: .
      dockerfile: deploy/docker/backend.Dockerfile
    command: ["alembic", "upgrade", "head"]
    restart: "no"
    env_file:
      - .env
    environment:
      DATABASE_URL: ${MIGRATION_DATABASE_URL}
      DB_PASSWORD_FILE: /run/secrets/migration_owner_password
    secrets:
      - migration_owner_password
    depends_on:
      db:
        condition: service_healthy
    networks: [internal]
    read_only: true
    tmpfs: [/tmp]
    security_opt: ["no-new-privileges:true"]

  api:
    build:
      context: .
      dockerfile: deploy/docker/backend.Dockerfile
    restart: unless-stopped
    env_file:
      - .env
    environment:
      DATABASE_URL: ${APP_DATABASE_URL}
      DB_PASSWORD_FILE: /run/secrets/app_runtime_password
      APP_ENV: production
      APP_DEBUG: "false"
      JWT_SECRET_FILE: /run/secrets/jwt_secret
      UPLOAD_ROOT: /data/uploads
      CORS_ORIGINS: ${CORS_ORIGINS}
      ACCESS_TOKEN_TTL_SECONDS: "900"
      REFRESH_TOKEN_TTL_SECONDS: "604800"
    secrets:
      - jwt_secret
      - app_runtime_password
    volumes:
      - uploads:/data/uploads
    depends_on:
      migrate:
        condition: service_completed_successfully
      db:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8000/healthz"]
      interval: 15s
      timeout: 5s
      retries: 5
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    networks: [internal]

  frontend:
    build:
      context: .
      dockerfile: deploy/docker/frontend.Dockerfile
    restart: unless-stopped
    ports:
      - "${HTTP_PORT:-8080}:8080"
    depends_on:
      api:
        condition: service_healthy
    read_only: true
    tmpfs: [/var/cache/nginx, /var/run]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    networks: [internal]

volumes:
  pgdata:
  uploads:

networks:
  internal:
    driver: bridge

secrets:
  postgres_superuser_password:
    file: ./secrets/postgres_superuser_password.txt
  migration_owner_password:
    file: ./secrets/migration_owner_password.txt
  app_runtime_password:
    file: ./secrets/app_runtime_password.txt
  backup_operator_password:
    file: ./secrets/backup_operator_password.txt
  jwt_secret:
    file: ./secrets/jwt_secret.txt
```

说明：

- `migrate` 与 `api` 共用镜像，避免版本漂移。
- `depends_on` 的 `service_completed_successfully` 确保迁移成功后才启动 API。
- 只有 `frontend` 发布端口；db/api 不暴露宿主。
- `read_only` 与 `cap_drop` 降低容器被利用后的影响。
- 若客户要求 TLS 终止在宿主机/负载均衡，保留 8080 明文仅在内网/回环，不直接暴露公网。

## 6. 卷与持久化

| 卷 | 挂载点 | 内容 | 备份 |
| --- | --- | --- | --- |
| `pgdata` | `/var/lib/postgresql/data` | 数据库 | 是（逻辑 + 物理） |
| `uploads` | `/data/uploads` | 文件字节 | 是（文件归档） |
| 备份目录 | 宿主外置路径 | 加密备份 | 异地副本 |
| Nginx 缓存 | tmpfs | 临时 | 否 |

要求：卷权限最小化；`uploads` 属主为 `10001:10001`；备份目录不放在 `uploads` 下；不把 `pgdata` 挂到网络文件系统（除非经过验证）。

## 7. 配置与密钥

### 7.1 非敏感配置（`env_file: .env`）

```dotenv
POSTGRES_DB=xiangmu
HTTP_PORT=8080
CORS_ORIGINS=https://xiangmu.example.com
MIGRATION_DATABASE_URL=postgresql+psycopg://migration_owner@db:5432/xiangmu
APP_DATABASE_URL=postgresql+psycopg://app_runtime@db:5432/xiangmu
```

密码不写在 URL；运行时通过 `PGPASSWORD_FILE`/secret 注入，或在 `.pgpass` 中配置。若驱动不支持密码文件，启动脚本从 `/run/secrets/*` 读取并构造连接串，进程环境不落盘。

### 7.1.1 角色密码初始化

`00_roles.sh` 在数据库首次初始化时创建四个角色并设置密码，密码由 compose 从 `.env` 以环境变量注入（`MIGRATION_OWNER_PASSWORD`、`APP_RUNTIME_PASSWORD`、`BACKUP_OPERATOR_PASSWORD`、`RESTORE_OPERATOR_PASSWORD`），脚本不写死密码。密码不出现在命令行参数；初始化完成后不重复执行。若数据库卷已存在，init 脚本不会重跑，密码轮换走运维 `ALTER ROLE` 流程。

### 7.2 敏感配置（secrets）

| secret | 用途 | 权限 |
| --- | --- | --- |
| `postgres_superuser_password` | 初始化集群 | 仅 db |
| `migration_owner_password` | 迁移 | 仅 migrate |
| `app_runtime_password` | API 运行；初始化时写入角色 | 仅 db/api |
| `backup_operator_password` | 备份账号；初始化时写入角色 | 仅 db/备份机 |
| `jwt_secret` | JWT 签名 | 仅 api |

要求：

1. `secrets/` 目录 `0700`，文件 `0600`，不入 Git（`.gitignore`）。
2. 不把 secret 写入镜像、compose 文件、日志、错误响应。
3. 轮换 JWT 密钥会使现有 access token 失效；需提前通知并安排窗口。
4. 数据库密码轮换后同步更新 secret 并重启对应服务。

## 8. 初始化步骤

```bash
# 1. 准备目录与配置
cp .env.example .env
mkdir -p secrets
chmod 700 secrets
printf '%s' "$(openssl rand -base64 32)" > secrets/postgres_superuser_password.txt
printf '%s' "$(openssl rand -base64 32)" > secrets/migration_owner_password.txt
printf '%s' "$(openssl rand -base64 32)" > secrets/app_runtime_password.txt
printf '%s' "$(openssl rand -base64 48)" > secrets/jwt_secret.txt
chmod 600 secrets/*.txt

# 2. 构建
docker compose build

# 3. 启动数据库并初始化角色
docker compose up -d db
docker compose logs -f db   # 等待 init 脚本完成

# 4. 迁移
docker compose run --rm migrate

# 5. 幂等 seed（可选演示租户与账号）
docker compose run --rm -e SEED_DEMO=1 api python -m app.db.seed

# 6. 启动 API 与前端
docker compose up -d api frontend

# 7. 验证
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8080/readyz
```

`SEED_DEMO=1` 会创建演示租户 `demo` 与两个演示账号（`admin@example.com`、`member@example.com`，初始密码 `Demo12345`）；生产环境不得启用，或启用后立即修改密码。

## 9. Nginx 同源配置

```nginx
server {
    listen 8080;
    server_name _;
    server_tokens off;

    root /usr/share/nginx/html;
    index index.html;

    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Content-Security-Policy "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'" always;

    client_max_body_size 52m;

    location /api/v1/ {
        proxy_pass http://api:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }

    location /healthz { proxy_pass http://api:8000/healthz; }
    location /readyz  { proxy_pass http://api:8000/readyz; }

    location /assets/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location / {
        try_files $uri $uri/ /index.html;
        add_header Cache-Control "no-store";
    }
}
```

TLS：若由本机终止，增加 443 server，挂载证书，HTTP 301 跳转；启用 HSTS 仅在确认全站 HTTPS 后。若由客户负载均衡终止，容器只监听内网 8080。

## 10. 升级

```bash
# 1. 备份（必须先成功）
./scripts/backup.sh

# 2. 记录当前版本
docker compose images
docker compose exec -T api python -c "import app; print(app.__version__)"

# 3. 拉取/构建新镜像
docker compose build

# 4. 迁移
docker compose run --rm migrate

# 5. 滚动替换 API 与前端
docker compose up -d api frontend

# 6. 验证
curl -fsS http://127.0.0.1:8080/readyz
# 抽样登录、项目列表、跨租户拒绝测试
```

升级要求：镜像 digest 记录；迁移 revision 记录；升级窗口内禁止并发迁移；失败时保留旧镜像与备份。

## 11. 回滚

| 场景 | 动作 |
| --- | --- |
| 应用缺陷、schema 未变 | 回滚镜像到上一 digest，重启 api/frontend |
| 迁移可逆且已验证 | 回滚镜像 + `alembic downgrade -1`（仅经批准） |
| 迁移不可逆或数据异常 | 停止写入，恢复备份到新库，切连接 |
| 前端资源问题 | 回滚 frontend 镜像；静态资源带哈希，无缓存污染 |

禁止"只回滚代码、不回滚 schema"导致版本不匹配；readiness 会拦截，但必须在发布记录中说明。

## 12. 端口与网络

| 端口 | 暴露 | 用途 |
| --- | --- | --- |
| 8080 | 宿主（默认） | 前端/同源入口；生产建议仅内网或经 TLS 代理 |
| 443 | 可选 | TLS 终止 |
| 8000 | 否 | API 容器内 |
| 5432 | 否 | 数据库容器内 |
| 55432 | 仅开发 | 临时开发容器，不用于私有化 |

## 13. 非 root 与最小权限

- 后端 `USER 10001`，前端 `USER 101`，数据库官方镜像以 `postgres` 运行。
- `cap_drop: ALL`、`no-new-privileges:true`、`read_only:true`（可写目录用 tmpfs/卷）。
- 数据库角色：`app_runtime` 无 DDL、无 DELETE、无 BYPASSRLS；`migration_owner` 仅迁移容器使用。
- 容器不挂载 Docker socket；不共享宿主网络。
- 文件卷仅应用用户可写；备份目录仅运维可读。
- 不在容器内安装编译器、调试工具、包管理器缓存。

## 14. 健康检查与就绪

| 端点 | 检查 | 失败行为 |
| --- | --- | --- |
| `/healthz` | 进程存活 | 重启容器 |
| `/readyz` | 数据库连接 + `alembic_version` 匹配 + 上传目录可写 | 从负载均衡摘除 |
| `pg_isready` | 数据库可连接 | 阻止 migrate/api 启动 |

readiness 不得只检查进程；必须检查 schema 版本，避免"应用新、库旧"。

## 15. 部署检查清单

- [ ] `.env` 与 `secrets/` 已创建，权限正确，未入 Git。
- [ ] 镜像以非 root 运行，无编译工具。
- [ ] `migrate` 在 `api` 之前成功退出。
- [ ] 数据库端口未暴露公网。
- [ ] 上传目录为卷，未挂到 Nginx 静态根。
- [ ] 健康检查与 readiness 均配置。
- [ ] TLS 证书有效，HTTP 跳转 HTTPS。
- [ ] 备份作业已配置并完成一次校验。
- [ ] 未启用 `SEED_DEMO`，或演示账号密码已修改。
- [ ] 升级/回滚步骤已演练并记录。

## 16. 业务预警自动评估（v0.11.1+，可选）

- `alert-scan` 容器位于 `compose.yaml` 的 `ops` profile，默认 `docker compose up -d` **不会**启动；启用：`docker compose --profile ops up -d alert-scan`。
- 配置：`ALERT_SCAN_ENABLED`（默认 `true`，`false` 关闭自动执行）、`ALERT_SCAN_INTERVAL_SECONDS`（默认 `3600`，必须为 >=1 的整数，非法值容器启动失败）。
- 最小权限：容器只注入 `app_runtime` 数据库连接，清空 migration/backup/restore 密码与 JWT/Redis；只读根文件系统、`cap_drop: ALL`、`no-new-privileges`、不暴露端口；通过 `app_list_active_tenants()`（迁移 0024 + 0025 安全加固）获取活跃租户列表，不使用 BYPASSRLS 连接。
- 调度互斥：PostgreSQL 会话级咨询锁（锁冲突时退出码 0、`status=skipped_lock`）；容器 `SIGTERM` 会转发给当前评估进程并在当前租户事务完成后优雅退出；容器异常退出由 `restart: unless-stopped` 恢复，不影响 `api` 服务。
- 发布/升级后确认迁移已到 `0025_v0111_alert_sched_sec`（或更高）再启动 `alert-scan`；手动触发可使用 `python -m app.cli.business_alerts evaluate [--tenant-id UUID] [--dry-run]`。
- 运行手册（日志字段、故障排查、退出码、租户级重试）：`docs/operations/BUSINESS_ALERT_SCAN.md`。
