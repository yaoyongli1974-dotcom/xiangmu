import { expect, test } from '@playwright/test'
import {
  createProject,
  createTenantUser,
  newApiContext,
  readError,
} from './fixtures/api'

/**
 * Two independent tenants, each owned by a different user. Tenant isolation is
 * asserted at the HTTP layer (status + no leaked body) and in the UI (no B data
 * rendered), never by checking that a menu entry happens to be hidden.
 */
test.describe('tenant isolation', () => {
  test('A sees only its own tenant; cannot read or switch to B', async ({ page }) => {
    const userA = await createTenantUser({ label: 'isoA', tenantName: 'Isolation Tenant A' })
    const userB = await createTenantUser({ label: 'isoB', tenantName: 'Isolation Tenant B' })
    const projectB = await createProject(userB.token, { name: 'Tenant B Secret Project' })

    // Sanity: A and B really are different tenants.
    expect(userA.tenantId).not.toBe(userB.tenantId)

    // Remaining HTTP-level checks use A's own authenticated token.
    const api = await newApiContext()
    try {
      const memberships = await api.get('/api/v1/auth/memberships', {
        headers: { Authorization: `Bearer ${userA.token}` },
      })
      expect(memberships.status()).toBe(200)
      const list = (await memberships.json()) as Array<{ tenant_id: string }>
      expect(list.map((m) => m.tenant_id)).toEqual([userA.tenantId])
      expect(list.some((m) => m.tenant_id === userB.tenantId)).toBe(false)

      // A cannot switch into B: server must reject with tenant_forbidden (403).
      const switchRes = await api.post('/api/v1/auth/switch-tenant', {
        headers: { Authorization: `Bearer ${userA.token}` },
        data: { tenant_id: userB.tenantId },
      })
      expect(switchRes.status()).toBe(403)
      const switchErr = await readError(switchRes)
      expect(switchErr.code).toBe('tenant_forbidden')

      // A requesting B's project id is a 404 and must not echo B's data.
      const projectRes = await api.get(`/api/v1/projects/${projectB.id}`, {
        headers: { Authorization: `Bearer ${userA.token}` },
      })
      expect(projectRes.status()).toBe(404)
      const projectBodyText = await projectRes.text()
      expect(projectBodyText).not.toContain(projectB.name)
      expect(projectBodyText).not.toContain(userB.tenantId)
      expect(projectBodyText).not.toContain('Tenant B Secret Project')

      // B's project never appears in A's project list either.
      const listRes = await api.get('/api/v1/projects?page_size=100', {
        headers: { Authorization: `Bearer ${userA.token}` },
      })
      expect(listRes.status()).toBe(200)
      const projects = (await listRes.json()) as { items: Array<{ id: string }> }
      expect(projects.items.some((p) => p.id === projectB.id)).toBe(false)
    } finally {
      await api.dispose()
    }

    // --- Browser: log in as A and verify the UI only ever shows Tenant A. ---
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(userA.email)
    await page.getByLabel('密码').fill(userA.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    // With a single membership the shell shows a static tenant tag, not a
    // switcher. Its name must be Tenant A and never B.
    await expect(page.getByText('Isolation Tenant A').first()).toBeVisible()
    await expect(page.getByText('Isolation Tenant B')).toHaveCount(0)

    // The "my tenants" page lists only A, marked as the current one.
    await page.goto('/tenants')
    await expect(page.getByText('Isolation Tenant A').first()).toBeVisible()
    await expect(page.getByText('正在使用').first()).toBeVisible()
    await expect(page.getByText('Isolation Tenant B')).toHaveCount(0)
    // No row offers a switch button because there is nothing else to switch to.
    await expect(page.getByRole('button', { name: '切换到此租户' })).toHaveCount(0)

    // Navigating to B's project id directly renders "project not found" and
    // must not render any of B's project data.
    const statusProbe = page.waitForResponse(
      (res) => res.url().endsWith(`/api/v1/projects/${projectB.id}`),
    )
    await page.goto(`/projects/${projectB.id}`)
    const probe = await statusProbe
    expect(probe.status(), 'cross-tenant project fetch must be 404').toBe(404)

    await expect(page.getByText('项目不存在')).toBeVisible()
    await expect(page.getByText('Tenant B Secret Project')).toHaveCount(0)
    await expect(page.getByText(projectB.code)).toHaveCount(0)
    await expect(page.getByText(userB.tenantId)).toHaveCount(0)

    // And the page.request channel agrees on the status/detail (no B data).
    const direct = await page.request.get(`/api/v1/projects/${projectB.id}`, {
      headers: { Authorization: `Bearer ${userA.token}` },
    })
    expect(direct.status()).toBe(404)
    expect(await direct.text()).not.toContain('Tenant B Secret Project')
  })

  test('A cannot read B tenant memberships via the path-tenant endpoint', async () => {
    const userA = await createTenantUser({ label: 'isoA2' })
    const userB = await createTenantUser({ label: 'isoB2' })

    const api = await newApiContext()
    try {
      const res = await api.get(`/api/v1/tenants/${userB.tenantId}/memberships`, {
        headers: { Authorization: `Bearer ${userA.token}` },
      })
      // path_tenant_access verifies membership under the caller's own identity:
      // a non-member gets 403 tenant_forbidden, never B's member list.
      expect(res.status()).toBe(403)
      const err = await readError(res)
      expect(err.code).toBe('tenant_forbidden')
      expect(await res.text()).not.toContain(userB.email)
    } finally {
      await api.dispose()
    }
  })
})
