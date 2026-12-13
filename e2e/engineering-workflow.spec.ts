import { expect, test, type Page } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * End-to-end engineering data foundation for v0.3.0: engineering system tree,
 * equipment ledger, location points and construction records, driven through
 * the real UI on the project detail 工程系统 tab, plus cross-tenant rejection
 * and audit evidence replayed against the real API.
 */
async function login(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.waitForURL('**/dashboard')
}

test.describe('engineering data foundation (v0.3.0)', () => {
  test('system -> equipment -> point -> record through the UI, audit + isolation', async ({ page }) => {
    const owner = await createTenantUser({ label: 'eng-owner', fullName: 'Eng Owner' })
    const project = await createProject(owner.token, { name: 'E2E 弱电项目' })

    const ts = Date.now().toString(36)
    const systemName = `视频监控系统 ${ts}`
    const systemCode = `CCTV-${ts}`
    const equipmentName = `网络摄像机 ${ts}`
    const equipmentCode = `CAM-${ts}`
    const pointName = `前端点位 ${ts}`
    const pointCode = `PT-${ts}`

    await login(page, owner.email, owner.password)

    // ---- 1. Open project detail -> 工程系统 tab ----
    await page.goto(`/projects/${project.id}`)
    await page.getByRole('tab', { name: /工程系统/ }).click()
    await expect(page.getByText('弱电智能化专业数据底座')).toBeVisible()

    // ---- 2. Create an engineering system via UI ----
    await page.getByRole('button', { name: '新建系统' }).click()
    const systemModal = page.getByRole('dialog', { name: '新建工程系统' })
    await expect(systemModal).toBeVisible()
    const systemResponse = page.waitForResponse(
      (res) => res.url().endsWith(`/api/v1/projects/${project.id}/systems`) && res.request().method() === 'POST',
    )
    await systemModal.getByLabel('系统名称').fill(systemName)
    await systemModal.getByLabel('编号').fill(systemCode)
    await systemModal.getByRole('button', { name: '创建' }).click()
    expect((await systemResponse).status()).toBe(201)
    await expect(page.getByText(systemName)).toBeVisible()

    // ---- 3. Register equipment via UI ----
    await page.getByRole('tab', { name: /设备台账/ }).click()
    await page.getByRole('button', { name: '登记设备' }).click()
    const equipModal = page.getByRole('dialog', { name: '登记设备' })
    await expect(equipModal).toBeVisible()
    const equipResponse = page.waitForResponse(
      (res) => res.url().endsWith(`/api/v1/projects/${project.id}/equipment`) && res.request().method() === 'POST',
    )
    await equipModal.getByLabel('设备名称').fill(equipmentName)
    await equipModal.getByLabel('设备编号').fill(equipmentCode)
    await equipModal.getByRole('button', { name: '登记' }).click()
    expect((await equipResponse).status()).toBe(201)
    await expect(page.getByText(equipmentCode)).toBeVisible()

    // ---- 4. Create a location point via UI ----
    await page.getByRole('tab', { name: /点位/ }).click()
    await page.getByRole('button', { name: '新建点位' }).click()
    const pointModal = page.getByRole('dialog', { name: '新建点位' })
    await expect(pointModal).toBeVisible()
    const pointResponse = page.waitForResponse(
      (res) => res.url().endsWith(`/api/v1/projects/${project.id}/points`) && res.request().method() === 'POST',
    )
    await pointModal.getByLabel('点位名称').fill(pointName)
    await pointModal.getByLabel('点位编号').fill(pointCode)
    await pointModal.getByRole('button', { name: '创建' }).click()
    expect((await pointResponse).status()).toBe(201)
    await expect(page.getByText(pointCode)).toBeVisible()

    // ---- 5. Submit a construction record via UI ----
    await page.getByRole('tab', { name: /施工记录/ }).click()
    await page.getByRole('button', { name: '提交记录' }).click()
    const recordModal = page.getByRole('dialog', { name: '提交施工记录' })
    await expect(recordModal).toBeVisible()
    const recordResponse = page.waitForResponse(
      (res) => res.url().endsWith(`/api/v1/projects/${project.id}/construction-records`) && res.request().method() === 'POST',
    )
    await recordModal.getByLabel('内容').fill('完成前端摄像机安装定位')
    await recordModal.getByRole('button', { name: '提交' }).click()
    expect((await recordResponse).status()).toBe(201)

    // ---- 6. Cross-tenant isolation: a stranger cannot read this project's systems/equipment ----
    const stranger = await createTenantUser({ label: 'eng-stranger' })
    const api = await newApiContext()
    try {
      const systemsRes = await api.get(`/api/v1/projects/${project.id}/systems`, {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      expect([403, 404]).toContain(systemsRes.status())
      const equipmentRes = await api.get(`/api/v1/projects/${project.id}/equipment`, {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      expect([403, 404]).toContain(equipmentRes.status())
    } finally {
      await api.dispose()
    }

    // ---- 7. Audit page records engineering.system.create + equipment.create ----
    await page.goto('/settings/audit')
    await expect(page.getByRole('table')).toBeVisible()
    const filterResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/audit') && res.url().includes('action=equipment.create'),
    )
    await page.getByPlaceholder('例如 project.create').fill('equipment.create')
    await page.getByRole('button', { name: '查询' }).click()
    const filtered = await filterResponse
    expect(filtered.status()).toBe(200)
    const payload = (await filtered.json()) as { items: Array<{ action: string }>; total: number }
    expect(payload.total).toBeGreaterThanOrEqual(1)
    expect(payload.items.every((e) => e.action === 'equipment.create')).toBe(true)
  })
})
