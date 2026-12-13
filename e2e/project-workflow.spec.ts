import { expect, test, type Page } from '@playwright/test'
import { createTenantUser, inviteTenantMember, newApiContext } from './fixtures/api'

/**
 * End-to-end project lifecycle driven through the real UI where the UI supports
 * it: the owner creates a project (UI), a second tenant member is added to the
 * project with a project role (API — the UI picker needs an existing member),
 * then the project detail members tab and the audit page are asserted in the
 * browser against real server data.
 */
async function login(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.waitForURL('**/dashboard')
}

test.describe('project workflow + audit trail', () => {
  test('org -> project -> member -> audit entries', async ({ page }) => {
    const owner = await createTenantUser({ label: 'owner', fullName: 'Owner Zhang' })
    const member = await inviteTenantMember(owner.token, owner.tenantId, {
      label: 'Zhang San',
      roleCodes: ['member'],
    })

    const ts = Date.now().toString(36)
    const orgCode = `ORG-${ts}`
    const orgName = `E2E 组织 ${ts}`
    const projectCode = `PRJ-${ts}`
    const projectName = `E2E 项目 ${ts}`

    // ---- 1. Create an organization through the API (org tree is verified on
    //         the organizations page below), asserting the real 201. ----
    const api = await newApiContext()
    try {
      const orgRes = await api.post('/api/v1/organizations', {
        headers: { Authorization: `Bearer ${owner.token}` },
        data: { code: orgCode, name: orgName, node_type: 'department' },
      })
      expect(orgRes.status()).toBe(201)
    } finally {
      await api.dispose()
    }

    await login(page, owner.email, owner.password)

    // ---- 2. Create the project through the UI. ----
    await page.goto('/projects')
    await page.getByRole('button', { name: '新建项目' }).first().click()
    const createModal = page.getByRole('dialog', { name: '新建项目' })
    await expect(createModal).toBeVisible()

    const createResponse = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/projects') && res.request().method() === 'POST',
    )
    await createModal.getByLabel('项目名称').fill(projectName)
    await createModal.getByLabel('项目编号').fill(projectCode)
    await createModal.getByRole('button', { name: '创建项目' }).click()

    const created = await createResponse
    expect(created.status()).toBe(201)
    const createdBody = (await created.json()) as { id: string }
    expect(createdBody.id).toBeTruthy()

    // Creation navigates straight to the new project detail page.
    await page.waitForURL(`**/projects/${createdBody.id}`)
    await expect(page.getByRole('heading', { level: 3 })).toContainText(projectName)

    // ---- 3. Add the second tenant member as a project participant (manager) via API. ----
    const addApi = await newApiContext()
    try {
      const addRes = await addApi.post(`/api/v1/projects/${createdBody.id}/participants`, {
        headers: { Authorization: `Bearer ${owner.token}` },
        data: { user_id: member.userId, role: 'manager' },
      })
      expect(addRes.status()).toBe(201)
      const memberBody = (await addRes.json()) as { role: string }
      expect(memberBody.role).toBe('manager')
    } finally {
      await addApi.dispose()
    }

    // ---- 4. Open the team tab and verify the participant row is rendered. ----
    await page.reload()
    await page.getByRole('tab', { name: /^团队/ }).click()
    // The participant table renders the member's full_name (label), not the email.
    const memberRow = page.getByRole('row').filter({ hasText: 'Zhang San' })
    await expect(memberRow).toBeVisible()
    await expect(memberRow.getByText('项目负责人')).toBeVisible()

    // ---- 5. Verify the organization node shows up on the organizations page. ----
    await page.goto('/organizations')
    await expect(page.getByText(orgName)).toBeVisible()

    // ---- 6. Audit page lists the actions we just performed for this tenant. ----
    await page.goto('/settings/audit')
    await expect(page.getByRole('table')).toBeVisible()

    // Filter server-side by the org.create action; only matching events remain.
    const orgFilterResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/audit') && res.url().includes('action=org.create'),
    )
    await page.getByPlaceholder('例如 project.create').fill('org.create')
    await page.getByRole('button', { name: '查询' }).click()
    const orgFiltered = await orgFilterResponse
    expect(orgFiltered.status()).toBe(200)
    const orgPayload = (await orgFiltered.json()) as {
      items: Array<{ action: string }>
      total: number
    }
    // The endpoint filters server-side: every returned item is org.create.
    expect(orgPayload.total).toBeGreaterThanOrEqual(1)
    expect(orgPayload.items.every((e) => e.action === 'org.create')).toBe(true)
    await expect(page.getByText('org.create').first()).toBeVisible()

    // Reset, then filter by project.create to confirm that event is present.
    await page.getByRole('button', { name: '重置筛选' }).click()
    await page.getByPlaceholder('例如 project.create').fill('project.create')
    const projectFilterResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/audit') && res.url().includes('action=project.create'),
    )
    await page.getByRole('button', { name: '查询' }).click()
    const projectFiltered = await projectFilterResponse
    expect(projectFiltered.status()).toBe(200)
    const projectPayload = (await projectFiltered.json()) as {
      items: Array<{ action: string; resource_type: string }>
    }
    expect(projectPayload.items.some((e) => e.action === 'project.create')).toBe(true)
  })
})
