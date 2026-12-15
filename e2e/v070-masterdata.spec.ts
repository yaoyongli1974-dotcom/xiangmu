import { expect, test, type APIRequestContext } from '@playwright/test'
import {
  createProject,
  createTenantUser,
  inviteTenantMember,
  newApiContext,
} from './fixtures/api'

/**
 * v0.7.0 项目级角色权限 + 设备型号/位置层级主数据 E2E
 * （真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 正向：project-scope 角色（project_manager）在**自己是成员的项目**内
 *       创建设备型号、位置树、引用型号的设备、挂接位置的点位，
 *       并验证移动位置节点后物化路径同步重算。
 * 负向：非成员项目 403、资源 id 路由跨项目 403、跨项目引用 422、
 *       被引用型号 409、有子/被引用位置 409、移除成员后立即 403、匿名 401。
 *
 * 全部断言通过真实 HTTP API 完成，无 Mock。
 */

interface ModelObj {
  id: string
  code: string
  status: string
  path?: string
}
interface LocationObj {
  id: string
  code: string
  path: string
  parent_id: string | null
}
interface EquipmentObj {
  id: string
  model_id: string | null
}
interface PointObj {
  id: string
  location_id: string | null
}
interface PageBody<T> {
  items: T[]
  total: number
}
interface MeBody {
  user_id: string
  permissions: string[]
}

async function apiCall<T>(
  token: string | null,
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T | null }> {
  const api: APIRequestContext = await newApiContext()
  try {
    // explicit Record so the anonymous case does not widen to a union type
    // that playwright's options type rejects (same fix as v060 spec)
    const headers: Record<string, string> = {}
    if (token) headers.Authorization = `Bearer ${token}`
    const opts = {
      headers,
      data: data === undefined ? undefined : data,
    }
    let res
    if (method === 'GET') res = await api.get(path, opts)
    else if (method === 'POST') res = await api.post(path, opts)
    else if (method === 'PATCH') res = await api.patch(path, opts)
    else res = await api.delete(path, opts)
    let body: unknown = null
    const text = await res.text()
    if (text) {
      try {
        body = JSON.parse(text)
      } catch {
        body = text
      }
    }
    return { status: res.status(), body: body as T | null }
  } finally {
    await api.dispose()
  }
}

/**
 * Register a user in their own tenant, invite them into `owner`'s tenant as a
 * plain tenant `member`, log them in against the owner's tenant, then grant
 * them `roleCodes` on `projectId` via the project membership endpoint.
 *
 * This mirrors the supported two-step path: invite accepts tenant-scope roles
 * only (GAP-070-005), project-scope roles are attached afterwards.
 */
async function projectMember(
  label: string,
  owner: { token: string; tenantId: string; tenantCode: string },
  projectId: string,
  roleCodes: string[],
): Promise<{ token: string; userId: string }> {
  const user = await createTenantUser({ label })
  const invite = await apiCall<{ id: string }>(
    owner.token,
    'POST',
    `/api/v1/tenants/${owner.tenantId}/memberships`,
    { email: user.email, full_name: `E2E ${label}`, role_codes: ['member'] },
  )
  expect(invite.status, JSON.stringify(invite.body)).toBe(201)

  const login = await apiCall<{ access_token: string }>(
    user.token,
    'POST',
    '/api/v1/auth/login',
    { email: user.email, password: user.password, tenant_code: owner.tenantCode },
  )
  expect(login.status, JSON.stringify(login.body)).toBe(200)
  const token = login.body?.access_token as string

  const me = await apiCall<MeBody>(token, 'GET', '/api/v1/auth/me')
  expect(me.status, JSON.stringify(me.body)).toBe(200)
  const userId = me.body?.user_id as string

  const added = await apiCall<unknown>(
    owner.token,
    'POST',
    `/api/v1/projects/${projectId}/members`,
    { user_id: userId, role_codes: roleCodes },
  )
  expect(added.status, JSON.stringify(added.body)).toBe(201)

  return { token, userId }
}

test.describe('v0.7.0 项目级角色权限与主数据专项', () => {
  test('项目级角色在本项目内管理型号与位置，跨项目/跨租户被拒', async () => {
    const owner = await createTenantUser({ label: 'v070owner' })
    const projectA = await createProject(owner.token, { name: '主数据项目 A' })
    const projectB = await createProject(owner.token, { name: '主数据项目 B' })
    const pidA = projectA.id
    const pidB = projectB.id

    // ---- 1. 建立 project-scope 角色成员 ----------------------------------
    const pm = await projectMember('v070pm', owner, pidA, ['project_manager'])

    // the project grant is NOT part of the tenant-level principal
    const pmMe = await apiCall<MeBody>(pm.token, 'GET', '/api/v1/auth/me')
    expect(pmMe.status).toBe(200)
    expect(pmMe.body?.permissions ?? []).not.toContain('equipment.model.manage')
    expect(pmMe.body?.permissions ?? []).not.toContain('location.manage')
    // ... but the tenant-scope `member` grant is still there (additive model)
    expect(pmMe.body?.permissions ?? []).toContain('project.read')

    // ---- 2. 型号主数据：本项目 201，非成员项目 403 -----------------------
    const model = await apiCall<ModelObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/equipment-models`,
      {
        code: 'MDL-CAM-001',
        name: '200 万星光枪机',
        manufacturer: '海康威视',
        model_code: 'DS-2CD3T46',
        category: 'equipment',
        spec: '1/2.8" CMOS',
        spec_version: 'V1.0',
      },
    )
    expect(model.status, JSON.stringify(model.body)).toBe(201)
    expect(model.body?.status).toBe('active')
    expect(model.body?.code).toBe('MDL-CAM-001')

    const dupModel = await apiCall<{ code: string }>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/equipment-models`,
      { code: 'MDL-CAM-001', name: '重复编码' },
    )
    expect(dupModel.status).toBe(409)
    expect(dupModel.body?.code).toBe('equipment_model_code_exists')

    // project_manager is NOT a member of project B -> 403 on the same endpoint
    const otherProject = await apiCall<{ code: string }>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidB}/equipment-models`,
      { code: 'MDL-X', name: '越权' },
    )
    expect(otherProject.status).toBe(403)
    expect(otherProject.body?.code).toBe('permission_denied')

    // ---- 3. 位置树：path 随层级自动计算 ---------------------------------
    const b2 = await apiCall<LocationObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/locations`,
      { code: 'B2', name: '2 号楼', location_type: 'building' },
    )
    expect(b2.status, JSON.stringify(b2.body)).toBe(201)
    expect(b2.body?.path).toBe('B2')

    const b1 = await apiCall<LocationObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/locations`,
      { code: 'B1', name: '1 号楼', location_type: 'building' },
    )
    expect(b1.status, JSON.stringify(b1.body)).toBe(201)
    expect(b1.body?.path).toBe('B1')

    const floor = await apiCall<LocationObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/locations`,
      {
        code: 'F1',
        name: '一层',
        location_type: 'floor',
        parent_id: b1.body?.id,
      },
    )
    expect(floor.status, JSON.stringify(floor.body)).toBe(201)
    expect(floor.body?.path).toBe('B1/F1')

    const room = await apiCall<LocationObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/locations`,
      {
        code: 'R101',
        name: '101 室',
        location_type: 'room',
        parent_id: floor.body?.id,
      },
    )
    expect(room.status, JSON.stringify(room.body)).toBe(201)
    expect(room.body?.path).toBe('B1/F1/R101')

    const selfParent = await apiCall<{ code: string }>(
      pm.token,
      'PATCH',
      `/api/v1/locations/${b1.body?.id}`,
      { parent_id: b1.body?.id },
    )
    expect(selfParent.status).toBe(422)
    expect(selfParent.body?.code).toBe('location_parent_invalid')

    const cycle = await apiCall<{ code: string }>(
      pm.token,
      'PATCH',
      `/api/v1/locations/${b1.body?.id}`,
      { parent_id: room.body?.id },
    )
    expect(cycle.status).toBe(422)
    expect(cycle.body?.code).toBe('location_parent_invalid')

    // ---- 4. 实例引用定义：设备带 model_id、点位带 location_id ------------
    const eq = await apiCall<EquipmentObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/equipment`,
      { code: 'EQ-070-1', name: '东门枪机', model_id: model.body?.id },
    )
    expect(eq.status, JSON.stringify(eq.body)).toBe(201)
    expect(eq.body?.model_id).toBe(model.body?.id)

    const pt = await apiCall<PointObj>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/points`,
      { code: 'PT-070-1', name: '东门点位', location_id: room.body?.id },
    )
    expect(pt.status, JSON.stringify(pt.body)).toBe(201)
    expect(pt.body?.location_id).toBe(room.body?.id)

    // 跨项目引用在 DB 层被复合外键拒绝（服务端先返回 422）
    const foreignModel = await apiCall<ModelObj>(
      owner.token,
      'POST',
      `/api/v1/projects/${pidB}/equipment-models`,
      { code: 'MDL-B-001', name: 'B 项目型号' },
    )
    expect(foreignModel.status).toBe(201)
    const crossRef = await apiCall<{ code: string }>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/equipment`,
      { code: 'EQ-070-X', name: '跨项目引用', model_id: foreignModel.body?.id },
    )
    expect(crossRef.status).toBe(422)
    expect(crossRef.body?.code).toBe('model_project_mismatch')

    // ---- 5. 行级（资源 id）路由同样按项目合并权限 ------------------------
    const readOwn = await apiCall<ModelObj>(
      pm.token,
      'GET',
      `/api/v1/equipment-models/${model.body?.id}`,
    )
    expect(readOwn.status, JSON.stringify(readOwn.body)).toBe(200)
    expect(readOwn.body?.code).toBe('MDL-CAM-001')

    const readForeign = await apiCall<{ code: string }>(
      pm.token,
      'GET',
      `/api/v1/equipment-models/${foreignModel.body?.id}`,
    )
    expect(readForeign.status).toBe(403)
    expect(readForeign.body?.code).toBe('permission_denied')

    // ---- 6. 删除保护 -----------------------------------------------------
    const delInUse = await apiCall<{ code: string }>(
      pm.token,
      'DELETE',
      `/api/v1/equipment-models/${model.body?.id}`,
    )
    expect(delInUse.status).toBe(409)
    expect(delInUse.body?.code).toBe('equipment_model_in_use')

    const delParent = await apiCall<{ code: string }>(
      pm.token,
      'DELETE',
      `/api/v1/locations/${floor.body?.id}`,
    )
    expect(delParent.status).toBe(409)
    expect(delParent.body?.code).toBe('location_has_children')

    const delUsed = await apiCall<{ code: string }>(
      pm.token,
      'DELETE',
      `/api/v1/locations/${room.body?.id}`,
    )
    expect(delUsed.status).toBe(409)
    expect(delUsed.body?.code).toBe('location_in_use')

    // ---- 7. 移动节点：自身与全部后代 path 同事务重算 ---------------------
    const moved = await apiCall<LocationObj>(
      pm.token,
      'PATCH',
      `/api/v1/locations/${floor.body?.id}`,
      { parent_id: b2.body?.id },
    )
    expect(moved.status, JSON.stringify(moved.body)).toBe(200)
    expect(moved.body?.path).toBe('B2/F1')

    const movedChild = await apiCall<LocationObj>(
      pm.token,
      'GET',
      `/api/v1/locations/${room.body?.id}`,
    )
    expect(movedChild.status).toBe(200)
    expect(movedChild.body?.path).toBe('B2/F1/R101')

    // ---- 8. 列表：分页 + path 排序 --------------------------------------
    const listModels = await apiCall<PageBody<ModelObj>>(
      pm.token,
      'GET',
      `/api/v1/projects/${pidA}/equipment-models?page=1&page_size=50`,
    )
    expect(listModels.status).toBe(200)
    expect(listModels.body?.total).toBeGreaterThanOrEqual(1)
    expect(listModels.body?.items.some((m) => m.code === 'MDL-CAM-001')).toBe(true)

    const listLocations = await apiCall<PageBody<LocationObj>>(
      pm.token,
      'GET',
      `/api/v1/projects/${pidA}/locations?page=1&page_size=50`,
    )
    expect(listLocations.status).toBe(200)
    const paths = (listLocations.body?.items ?? []).map((l) => l.path)
    expect(paths).toContain('B1')
    expect(paths).toContain('B2/F1')
    expect(paths).toContain('B2/F1/R101')

    // ---- 9. 移除项目成员后，项目权限立即失效 ----------------------------
    const removed = await apiCall<unknown>(
      owner.token,
      'DELETE',
      `/api/v1/projects/${pidA}/members/${pm.userId}`,
    )
    expect(removed.status, JSON.stringify(removed.body)).toBe(204)

    const afterRemoval = await apiCall<{ code: string }>(
      pm.token,
      'POST',
      `/api/v1/projects/${pidA}/locations`,
      { code: 'B3', name: '3 号楼', location_type: 'building' },
    )
    expect(afterRemoval.status).toBe(403)
    expect(afterRemoval.body?.code).toBe('permission_denied')

    // ---- 10. 匿名访问 ----------------------------------------------------
    const anon = await apiCall<{ code: string }>(
      null,
      'GET',
      `/api/v1/projects/${pidA}/locations`,
    )
    expect(anon.status).toBe(401)
    expect(anon.body?.code).toBe('missing_token')
  })
})
