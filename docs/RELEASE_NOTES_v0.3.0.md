# 发布说明 — v0.3.0（工程数据底座：系统 · 设备 · 点位 · 施工记录）

> 版本状态：**已发布（Released）**。基线：v0.2.0（tag `v0.2.0`，main `41fcc3c`）。
> 合并提交（main）：`1743d92`；Tag：`v0.3.0`；GitHub Release：已发布。
> 本文档与真实实现、真实测试、真实 Git 证据一致。

## 一、版本信息

- 分支：`feature/v0.3.0-engineering-equipment`
- 基线 Commit：`41fcc3c`（v0.2.0 合并后 main）
- 迁移 head：`0009_v030_engineering_equipment`
- 工作树：干净

## 二、核心能力

弱电智能化/建筑智能化施工的专业数据底座：

1. **工程系统树**：项目内多级系统/子系统（`EngineeringSystem`），路径唯一、防删除有子节点的节点。
2. **设备台账**：`Equipment`，类别/规格/型号/品牌/单位/数量（NUMERIC）/状态，支持批量导入（全有或全无）。
3. **点位**：`LocationPoint`，楼层/区域/房间/位置/状态，支持批量导入。
4. **设备-点位绑定**：`EquipmentPointBinding`，同项目校验、防重复绑定。
5. **施工记录**：`ConstructionRecord`，安装/定位/布线/测试，进度 0–100，可关联点位/设备/任务。

## 三、数据库与安全

- 迁移 `0009_v030_engineering_equipment`：新增 5 张租户表，全部 FORCE RLS + 租户隔离策略 + tenant_id 不可变触发器。
- 新增 10 个权限码（共 44）；`project_manager` 获得工程数据协作权限；`tenant_owner/admin` 全量。
- 审计动作：engineering.system.*/equipment.*/equipment.point.*/equipment.binding.*/construction.record.*。

## 四、前端

项目详情新增「工程系统」标签页：工程系统树 + 设备台账 + 点位 + 施工记录，真实 API、加载/空/错误状态与权限 gating。

## 五、测试与质量

- 后端：160 通过（含 8 工程集成 + 7 跨租户安全），ruff clean，mypy strict clean。
- 前端：24 通过，typecheck + lint + build clean。
- E2E：新增 `engineering-workflow.spec.ts`（系统→设备→点位→施工记录 + 隔离 + 审计）。

## 六、文档

新增 `docs/ENGINEERING_DATA_FOUNDATION.md`；更新 `docs/RBAC_MATRIX.md`（44 权限）与 `docs/roadmap/RELEASE_ROADMAP.md`（交付现状校准，WBS/甘特图顺延 v0.4）。

## 七、后续（P2 / 技术债务登记）

- WBS 计划 / 甘特图（原 v0.2 路线图主题，顺延 v0.4）
- 设备批量导入文件上传（当前 JSON 行导入）
- BuildOrder 正式集成、商业计费
