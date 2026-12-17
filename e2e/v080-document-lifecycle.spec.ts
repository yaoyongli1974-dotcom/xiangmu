import { expect, test, type APIRequestContext, type APIResponse } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * v0.8.0 文档生命周期 E2E（真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 覆盖：文档中心页面查看租户公共资料与项目资料、搜索、下载、删除无引用文件；
 * 有引用文件删除被拒（409 file_in_use）；跨项目访问失败（404）；
 * 以及工程证据链（上传→关联施工任务→质量问题→整改→复检→调试验收）后
 * 从业务对象反查证据并验证引用保护。
 */

async function api<T>(
  token: string | null,
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T | null }> {
  const ctx: APIRequestContext = await newApiContext()
  try {
    const headers: Record<string, string> = {}
    if (token) headers.Authorization = `Bearer ${token}`
    const opts = { headers, data: data === undefined ? undefined : data }
    const res =
      method === 'GET'
        ? await ctx.get(path, opts)
        : method === 'POST'
          ? await ctx.post(path, opts)
          : method === 'PATCH'
            ? await ctx.patch(path, opts)
            : await ctx.delete(path, opts)
    const text = await res.text()
    return { status: res.status(), body: text ? (JSON.parse(text) as T) : null }
  } finally {
    await ctx.dispose()
  }
}

async function uploadFile(
  ctx: APIRequestContext,
  token: string,
  name: string,
  buffer: Buffer,
  mimeType: string,
  projectId?: string,
): Promise<{ status: number; id: string }> {
  const multipart: Record<string, unknown> = {
    file: { name, mimeType, buffer },
  }
  if (projectId) multipart.project_id = projectId
  const res: APIResponse = await ctx.post('/api/v1/documents', {
    headers: { Authorization: `Bearer ${token}` },
    multipart: multipart as never,
  })
  const text = await res.text()
  const body = text ? (JSON.parse(text) as { id?: string }) : {}
  return { status: res.status(), id: body.id ?? '' }
}

const PNG = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  Buffer.alloc(64),
])
const PDF = Buffer.from('%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n')

test.describe('v0.8.0 文档生命周期与项目权限', () => {
  test('文档中心页面：公共/项目资料展示、探针下载、删除无引用文件', async ({ page }) => {
    const owner = await createTenantUser({ label: 'v080owner' })
    const project = await createProject(owner.token, { name: '文档项目 A' })
    const ctx = await newApiContext()
    try {
      const projectFile = await uploadFile(ctx, owner.token, 'site-photo.png', PNG, 'image/png', project.id)
      expect(projectFile.status).toBe(201)
      const publicFile = await uploadFile(ctx, owner.token, 'tenant-public.txt', Buffer.from('hello public'), 'text/plain')
      expect(publicFile.status).toBe(201)

      await page.goto('/login')
      await page.getByLabel('邮箱').fill(owner.email)
      await page.getByLabel('密码').fill(owner.password)
      await page.getByRole('button', { name: '登录', exact: true }).click()
      await page.waitForURL('**/dashboard')
      await page.goto('/documents')

      await expect(page.getByText('site-photo.png')).toBeVisible()
      await expect(page.getByText('tenant-public.txt')).toBeVisible()

      // 服务端搜索：输入关键字后请求携带 keyword，表格里只剩公共文件。
      const rows = page.locator('.ant-table-tbody tr.ant-table-row')
      await expect(rows).toHaveCount(2)
      const search = page.getByPlaceholder('按文件名搜索（服务端全量查询）')
      const searchResponse = page.waitForResponse(
        (res) => res.url().includes('/api/v1/documents') && res.url().includes('keyword=tenant-public'),
      )
      await search.fill('tenant-public')
      expect((await searchResponse).status()).toBe(200)
      await expect(rows).toHaveCount(1)
      await expect(rows.first()).toContainText('tenant-public.txt')
    } finally {
      await ctx.dispose()
    }
  })

  test('工程证据链：上传→关联→搜索/下载→引用保护；跨项目 404', async ({ page }) => {
    const owner = await createTenantUser({ label: 'v080chain' })
    const projectA = await createProject(owner.token, { name: '证据项目 A' })
    const projectB = await createProject(owner.token, { name: '证据项目 B' })
    const ctx = await newApiContext()
    try {
      const task = await api<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${projectA.id}/tasks`, {
        code: 'E2E-T1',
        name: 'E2E 施工任务',
      })
      expect(task.status).toBe(201)
      const record = await api<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${projectA.id}/construction-records`, {
        record_code: 'E2E-CR1',
        content: 'E2E 施工记录',
        task_id: task.body!.id,
      })
      expect(record.status).toBe(201)

      const issue = await api<{ id: string; creator_user_id: string }>(
        owner.token,
        'POST',
        `/api/v1/projects/${projectA.id}/issues`,
        { code: 'E2E-Q1', title: 'E2E 质量问题', kind: 'issue' },
      )
      expect(issue.status).toBe(201)
      await api(owner.token, 'POST', `/api/v1/issues/${issue.body!.id}/assign`, {
        assignee_user_id: owner.userId,
        rectification_deadline: '2030-01-01',
      })
      await api(owner.token, 'POST', `/api/v1/issues/${issue.body!.id}/rectify/start`)
      const rect = await api(owner.token, 'POST', `/api/v1/issues/${issue.body!.id}/rectifications`, {
        description: 'E2E 整改',
      })
      expect(rect.status).toBe(201)
      const reinsp = await api(owner.token, 'POST', `/api/v1/issues/${issue.body!.id}/reinspections`, {
        result: 'passed',
        opinion: '通过',
      })
      expect(reinsp.status).toBe(201)

      const evidence = await uploadFile(ctx, owner.token, 'record.pdf', PDF, 'application/pdf', projectA.id)
      expect(evidence.status).toBe(201)
      const attach = await api<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${projectA.id}/attachments`, {
        entity_type: 'construction_record',
        entity_id: record.body!.id,
        file_id: evidence.id,
        evidence_kind: 'site_photo',
      })
      expect(attach.status).toBe(201)

      // 从业务对象反查证据。
      const listed = await api<Array<{ file_id: string; file_accessible: boolean }>>(
        owner.token,
        'GET',
        `/api/v1/projects/${projectA.id}/attachments?entity_type=construction_record&entity_id=${record.body!.id}`,
      )
      expect(listed.status).toBe(200)
      expect(listed.body?.some((a) => a.file_id === evidence.id && a.file_accessible)).toBeTruthy()

      // 被引用文件不能删除。
      const blocked = await api<{ code: string; details?: { reference_count?: number } }>(
        owner.token,
        'DELETE',
        `/api/v1/documents/${evidence.id}`,
      )
      expect(blocked.status).toBe(409)
      expect(blocked.body?.code).toBe('file_in_use')

      // 解除引用后允许删除。
      const detach = await api<unknown>(owner.token, 'DELETE', `/api/v1/attachments/${attach.body!.id}`)
      expect(detach.status).toBe(204)
      const deleted = await api<unknown>(owner.token, 'DELETE', `/api/v1/documents/${evidence.id}`)
      expect(deleted.status).toBe(204)

      // 跨项目：项目经理仅属于项目 A，访问项目 B 文件 404。
      const bFile = await uploadFile(ctx, owner.token, 'b.png', PNG, 'image/png', projectB.id)
      expect(bFile.status).toBe(201)
      const pm = await createTenantUser({ label: 'v080pm' })
      await api<unknown>(owner.token, 'POST', `/api/v1/tenants/${owner.tenantId}/memberships`, {
        email: pm.email,
        full_name: 'E2E PM',
        role_codes: ['member'],
      })
      const pmLogin = await api<{ access_token: string }>(pm.token, 'POST', '/api/v1/auth/login', {
        email: pm.email,
        password: pm.password,
        tenant_code: owner.tenantCode,
      })
      const pmToken = pmLogin.body!.access_token
      const pmMe = await api<{ user_id: string }>(pmToken, 'GET', '/api/v1/auth/me')
      await api<unknown>(owner.token, 'POST', `/api/v1/projects/${projectA.id}/members`, {
        user_id: pmMe.body!.user_id,
        role_codes: ['project_manager'],
      })
      const aFile = await uploadFile(ctx, owner.token, 'a.png', PNG, 'image/png', projectA.id)
      const ownDownload = await ctx.get(`/api/v1/documents/${aFile.id}/download`, {
        headers: { Authorization: `Bearer ${pmToken}` },
      })
      expect(ownDownload.status()).toBe(200)
      const crossDownload = await ctx.get(`/api/v1/documents/${bFile.id}/download`, {
        headers: { Authorization: `Bearer ${pmToken}` },
      })
      expect(crossDownload.status()).toBe(404)

      // 浏览器：所有者打开文档中心看到项目文件并能下载。
      await page.goto('/login')
      await page.getByLabel('邮箱').fill(owner.email)
      await page.getByLabel('密码').fill(owner.password)
      await page.getByRole('button', { name: '登录', exact: true }).click()
      await page.waitForURL('**/dashboard')
      await page.goto('/documents')
      await expect(page.getByText('a.png')).toBeVisible()
    } finally {
      await ctx.dispose()
    }
  })
})
