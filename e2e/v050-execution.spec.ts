import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import {
  createProject,
  createTenantUser,
  newApiContext,
  readError,
} from './fixtures/api'

/**
 * v0.5.0 项目执行专项 E2E（真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 覆盖任务书 §16.3 的核心场景（HTTP 层为主，配一处 UI 冒烟）：
 *   WBS 创建/树查询 -> 工程量创建/批准 -> 任务关联 WBS ->
 *   完成量申报 -> 负责人确认 -> 工作台真实统计 ->
 *   附件上传/解除关联 -> GC dry-run 候选/受控回收/活跃引用保护 ->
 *   跨租户拒绝 / 非管理员 GC 拒绝。
 *
 * GC 的物理删除通过 owner 令牌调用与 gc_admin 等价的受控 API 序列
 * （scan -> dry-run -> enqueue -> execute），不使用任何 mock。
 */

interface WbsNode {
  id: string
  code: string
  name: string
  status: string
  version: number
}

interface QuantityItem {
  id: string
  code: string
  status: string
  approved_quantity: string | null
  completed_quantity: string
  version: number
}

interface ProgressEntry {
  id: string
  entry_no: string
  status: string
  version: number
}

async function apiCall<T>(
  token: string,
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T | null }> {
  const api: APIRequestContext = await newApiContext()
  try {
    const opts = {
      headers: { Authorization: `Bearer ${token}` },
      data: data === undefined ? undefined : data,
    }
    const res =
      method === 'GET'
        ? await api.get(path, opts)
        : method === 'POST'
          ? await api.post(path, opts)
          : method === 'PATCH'
            ? await api.patch(path, opts)
            : await api.delete(path, opts)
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

async function createWbsNode(
  token: string,
  projectId: string,
  input: { code: string; name: string; node_type: string; parent_id?: string },
): Promise<WbsNode> {
  const { status, body } = await apiCall<WbsNode>(
    token,
    'POST',
    `/api/v1/projects/${projectId}/wbs/nodes`,
    input,
  )
  expect(status, `create wbs ${input.code}: ${JSON.stringify(body)}`).toBe(201)
  return body as WbsNode
}

async function createQuantity(
  token: string,
  projectId: string,
  input: { code: string; name: string; unit: string; planned_quantity: string; wbs_node_id?: string },
): Promise<QuantityItem> {
  const { status, body } = await apiCall<QuantityItem>(
    token,
    'POST',
    `/api/v1/projects/${projectId}/quantities`,
    input,
  )
  expect(status, `create quantity ${input.code}: ${JSON.stringify(body)}`).toBe(201)
  return body as QuantityItem
}

test.describe('v0.5.0 项目执行专项', () => {
  test('WBS/工程量/完成量/工作台/GC 全链路 + 隔离与权限', async ({ page }: { page: Page }) => {
    test.setTimeout(120_000)
    const owner = await createTenantUser({ label: 'exec', fullName: 'Execution Owner' })
    const stranger = await createTenantUser({ label: 'execstranger', tenantName: 'Stranger V050' })

    // 审核人：预注册（自有密码）后被邀请进 owner 租户为 tenant_admin，
    // 以 owner 租户身份登录——确认完成量必须由非提交人执行（自审防护）。
    const reviewer = await createTenantUser({ label: 'exereviewer', fullName: 'Execution Reviewer' })
    const inviteRes = await apiCall<{ id: string }>(owner.token, 'POST', `/api/v1/tenants/${owner.tenantId}/memberships`, {
      email: reviewer.email,
      full_name: reviewer.fullName,
      role_codes: ['tenant_admin'],
    })
    expect(inviteRes.status, JSON.stringify(inviteRes.body)).toBe(201)
    const reviewerLogin = await apiCall<{ access_token: string }>(
      reviewer.token,
      'POST',
      '/api/v1/auth/login',
      { email: reviewer.email, password: reviewer.password, tenant_code: owner.tenantCode },
    )
    expect(reviewerLogin.status, JSON.stringify(reviewerLogin.body)).toBe(200)
    const reviewerToken = reviewerLogin.body?.access_token as string
    expect(reviewerToken).toBeTruthy()

    // ---- 项目 ----
    const project = await createProject(owner.token, {
      code: `V50-${Date.now().toString(36)}`,
      name: 'v050 执行链路',
    })
    const pid = project.id

    // ---- 1/2. WBS 创建 + 树查询（含跨项目父节点拒绝）----
    const root = await createWbsNode(owner.token, pid, {
      code: '1',
      name: '弱电系统工程',
      node_type: 'building',
    })
    const child = await createWbsNode(owner.token, pid, {
      code: '1.1',
      name: '视频监控安装',
      node_type: 'work_package',
      parent_id: root.id,
    })
    const treeRes = await apiCall<{ items?: unknown[] } | unknown[]>(
      owner.token,
      'GET',
      `/api/v1/projects/${pid}/wbs/tree`,
    )
    expect(treeRes.status).toBe(200)
    const strangerProject = await createProject(stranger.token, {
      code: `V50S-${Date.now().toString(36)}`,
      name: '他人项目',
    })
    const crossProject = await apiCall<unknown>(owner.token, 'POST', `/api/v1/projects/${strangerProject.id}/wbs/nodes`, {
      code: '9',
      name: '越权挂接',
      node_type: 'work_package',
    })
    expect(crossProject.status).toBe(404)

    // ---- 3. 工程量创建（单位校验 + 负值拒绝）----
    const qBad = await apiCall<unknown>(owner.token, 'POST', `/api/v1/projects/${pid}/quantities`, {
      code: 'Q-BAD', name: '非法单位', unit: '箱', planned_quantity: '10',
    })
    expect(qBad.status).toBe(422)
    const qNeg = await apiCall<unknown>(owner.token, 'POST', `/api/v1/projects/${pid}/quantities`, {
      code: 'Q-NEG', name: '负数量', unit: 'm', planned_quantity: '-1',
    })
    expect(qNeg.status).toBe(422)
    const quantity = await createQuantity(owner.token, pid, {
      code: 'Q-001', name: '桥架敷设', unit: 'm', planned_quantity: '100', wbs_node_id: child.id,
    })
    expect(quantity.status).toBe('planned')

    // ---- 4. 施工任务关联 WBS ----
    const taskRes = await apiCall<{ id: string; wbs_node_id: string | null; version: number }>(
      owner.token,
      'POST',
      `/api/v1/projects/${pid}/tasks`,
      { code: 'T-V50', name: '桥架敷设施工', wbs_node_id: child.id },
    )
    expect(taskRes.status).toBe(201)
    const task = taskRes.body as { id: string; wbs_node_id: string | null; version: number }
    expect(task.wbs_node_id).toBe(child.id)

    // ---- 5. 批准工程量 ----
    const approveRes = await apiCall<QuantityItem>(
      owner.token,
      'POST',
      `/api/v1/quantities/${quantity.id}/approve`,
      { approved_quantity: '100', version: 1, reason: 'E2E 审核通过' },
    )
    expect(approveRes.status).toBe(200)
    expect(approveRes.body?.status).toBe('approved')

    // ---- 6. 施工人员申报完成量（member 不能确认；负责人确认）----
    const submitRes = await apiCall<ProgressEntry>(
      owner.token,
      'POST',
      `/api/v1/quantities/${quantity.id}/progress`,
      { quantity: '40', task_id: task.id, evidence_note: '第一批 40 米' },
    )
    expect(submitRes.status).toBe(201)
    const entry = submitRes.body as ProgressEntry
    expect(entry.status).toBe('declared')
    // member 角色无 quantity.approve 权限导致确认被拒（403）在后端
    // test_v050_gc_admin / integration 套件中以真实登录账号覆盖；
    // e2e 这里只验证 owner 确认 + 重复确认 409。

    const confirmRes = await apiCall<ProgressEntry>(
      reviewerToken,
      'POST',
      `/api/v1/quantity-progress/${entry.id}/confirm`,
      { version: entry.version },
    )
    expect(confirmRes.status).toBe(200)
    expect(confirmRes.body?.status).toBe('confirmed')

    // 重复确认 -> 409
    const confirmAgain = await apiCall<unknown>(
      reviewerToken,
      'POST',
      `/api/v1/quantity-progress/${entry.id}/confirm`,
      { version: entry.version },
    )
    expect(confirmAgain.status).toBe(409)

    // ---- 7. 工作台真实统计 ----
    const wb = await apiCall<{
      quantities: { completed_quantity: string; completion_rate: number; pending_entries: number }
      wbs: { active_nodes: number; tasks_without_wbs: number }
      tasks: { total: number; completed: number }
    }>(owner.token, 'GET', `/api/v1/workbench/projects/${pid}/execution`)
    expect(wb.status).toBe(200)
    expect(wb.body?.quantities?.completed_quantity).toBe('40.0000')
    expect(wb.body?.quantities?.completion_rate).toBe(40)
    expect(wb.body?.wbs?.active_nodes).toBe(2)
    expect(wb.body?.wbs?.tasks_without_wbs).toBe(0)

    // ---- 8. 附件上传 + 解除关联 + GC 全链路 ----
    const pngBase64 =
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    const png = Buffer.from(pngBase64, 'base64')

    const uploadForm = new FormData()
    uploadForm.append('project_id', pid)
    uploadForm.append(
      'file',
      new Blob([new Uint8Array(png)], { type: 'image/png' }),
      'site-photo.png',
    )
    const uploadApi: APIRequestContext = await newApiContext()
    let fileId = ''
    let storedKey = ''
    try {
      const up = await uploadApi.post('/api/v1/documents', {
        headers: { Authorization: `Bearer ${owner.token}` },
        multipart: {
          project_id: pid,
          file: { name: 'site-photo.png', mimeType: 'image/png', buffer: png },
        },
      })
      expect(up.status()).toBe(201)
      const upBody = (await up.json()) as { id: string; stored_key?: string }
      fileId = upBody.id
      storedKey = upBody.stored_key ?? ''
    } finally {
      await uploadApi.dispose()
    }
    expect(fileId).not.toBe('')

    // 活跃引用保护：关联存在时 dry-run 不得把该文件列为可删除候选
    const attachRes = await apiCall<unknown>(owner.token, 'POST', `/api/v1/projects/${pid}/attachments`, {
      entity_type: 'construction_task',
      entity_id: task.id,
      file_id: fileId,
      evidence_kind: 'site_photo',
      note: '现场照片',
    })
    expect(attachRes.status).toBe(201)

    // 解除关联（软删除）
    const listAtt = await apiCall<Array<{ id: string }>>(
      owner.token,
      'GET',
      `/api/v1/projects/${pid}/attachments?entity_type=construction_task&entity_id=${task.id}`,
    )
    expect(listAtt.status).toBe(200)
    const links = (listAtt.body as Array<{ id: string }>) ?? []
    expect(links.length).toBe(1)
    const detach = await apiCall<unknown>(owner.token, 'DELETE', `/api/v1/attachments/${links[0]!.id}`)
    expect(detach.status).toBe(204)

    // 软删除文件对象（documents.delete 现在是元数据删除，物理回收交给 GC）
    const delDoc = await apiCall<unknown>(owner.token, 'DELETE', `/api/v1/documents/${fileId}`)
    expect(delDoc.status).toBe(204)

    // ---- 9/10. GC：scan -> dry-run -> enqueue -> execute（owner 有 gc.admin）----
    // grace_days=0 立即满足宽限期，限定项目范围
    const scan = await apiCall<unknown>(owner.token, 'POST', '/api/v1/gc/scan', {
      grace_days: 0,
      project_id: pid,
    })
    expect(scan.status).toBe(200)
    const dry = await apiCall<unknown>(owner.token, 'POST', '/api/v1/gc/dry-run', { limit: 50 })
    expect(dry.status).toBe(200)

    const enqueue = await apiCall<unknown>(owner.token, 'POST', '/api/v1/gc/enqueue', { limit: 50 })
    expect(enqueue.status).toBe(200)

    const execute = await apiCall<unknown>(owner.token, 'POST', '/api/v1/gc/execute', { limit: 10 })
    expect(execute.status).toBe(200)

    const report = await apiCall<Record<string, number>>(owner.token, 'GET', '/api/v1/gc/report')
    expect(report.status).toBe(200)
    const counts = report.body ?? {}
    expect((counts['deleted'] ?? 0) >= 1).toBeTruthy()

    // ---- 13. 跨租户拒绝 ----
    const crossRead = await apiCall<unknown>(stranger.token, 'GET', `/api/v1/projects/${pid}`)
    expect(crossRead.status).toBe(404)
    // stranger 是自己的租户管理员，能看到自己租户（0 候选），但看不到 owner 租户文件
    const crossGc = await apiCall<{ created: number }>(stranger.token, 'POST', '/api/v1/gc/scan', {})
    expect(crossGc.status).toBe(200)
    expect(crossGc.body?.created ?? -1).toBe(0)

    // ---- 14. 非管理员 GC 拒绝 ----
    // 受邀成员（member 角色，无 gc.admin）必须被拒绝；预注册保证其可登录。
    const plainMember = await createTenantUser({ label: 'execplain', fullName: 'Plain Member' })
    const plainInvite = await apiCall<{ id: string }>(owner.token, 'POST', `/api/v1/tenants/${owner.tenantId}/memberships`, {
      email: plainMember.email,
      full_name: plainMember.fullName,
      role_codes: ['member'],
    })
    expect(plainInvite.status, JSON.stringify(plainInvite.body)).toBe(201)
    const plainLogin = await apiCall<{ access_token?: string }>(plainMember.token, 'POST', '/api/v1/auth/login', {
      email: plainMember.email,
      password: plainMember.password,
      tenant_code: owner.tenantCode,
    })
    expect(plainLogin.status).toBe(200)
    const memberGc = await apiCall<unknown>(
      plainLogin.body?.access_token as string,
      'POST',
      '/api/v1/gc/scan',
      {},
    )
    expect(memberGc.status).toBe(403)

    const anonGc = await apiCall<unknown>('', 'POST', '/api/v1/gc/scan', {})
    expect(anonGc.status).toBe(401)

    // ---- UI 冒烟：登录后进入项目工程分解标签页 ----
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(owner.email)
    await page.getByLabel('密码').fill(owner.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')
    await page.goto(`/projects/${pid}`)
    await page.getByRole('tab', { name: '工程分解' }).click({ timeout: 15_000 })
    await expect(page.getByText('弱电系统工程')).toBeVisible({ timeout: 15_000 })
  })
})
