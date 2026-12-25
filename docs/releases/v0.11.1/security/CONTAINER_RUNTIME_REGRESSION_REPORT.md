# 容器运行时回归报告

- 候选镜像：`xiangmu-api:sec`（`sha256:3b1578230f81288e4d5a7b3a5a6fd702bf5215e682965622b45b7a26298d7fbc`）、`xiangmu-web:sec`（`sha256:0ab19219d71c5caf958206eca99c51b265080abea9a1cbbce034eac50d6ca027`），均从修复后 `deploy/Dockerfile.*` 实际构建（构建 exit 0）。
- API 容器运行：`docker run -p 18000:8000 ... xiangmu-api:sec` → `GET /healthz` HTTP 200；`docker exec id` = `uid=10001(app)`；仅暴露 8000；HEALTHCHECK 存在。
- Web 容器运行：`docker run -p 18080:8080 xiangmu-web:sec` → `/healthz`=200、`/`=200、`/enterprise-workbench`=200；`id`=`uid=101(nginx)`；非 root；端口 8080（基础镜像声明 80/8080，运行 nginx.conf 仅监听 8080）。
- 安全配置：无 privileged、无 Docker socket 挂载、无新增 capabilities、无敏感信息写入镜像层（仅运行期注入测试变量）；`docker compose --profile ops config --quiet` PASS。
- 应用回归（真实 PostgreSQL 17 + Redis）：`ruff check app tests` All checks passed；`mypy app` Success 163 files；`pytest -q` **543 passed**（0 failed / 0 skipped，含认证/租户隔离/RLS/迁移/API/Web 契约）；前端构建成功（Web 候选镜像构建内含 `npm ci && npm run build`）。
