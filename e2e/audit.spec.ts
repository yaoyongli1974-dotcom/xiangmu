import { expect, test } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * Audit page: the table renders real server rows, the action filter is applied
 * by the server (asserted via the request URL and the returned payload), and
 * pagination requests the correct page from the backend.
 */
test.describe('audit page', () => {
  test('renders, filters server-side by action, and paginates', async ({ page }) => {
    const user = await createTenantUser({ label: 'audit' })

    // Generate plenty of project.create events (> one page) for this tenant so
    // pagination is meaningful. Each is a real 201 on the real API.
    const api = await newApiContext()
    try {
      for (let i = 0; i < 23; i += 1) {
        const project = await createProject(user.token, {
          api,
          code: `AUD-${Date.now().toString(36)}-${i}`,
          name: `Audit Project ${i}`,
        })
        expect(project.id).toBeTruthy()
      }
    } finally {
      await api.dispose()
    }

    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill(user.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    // --- Table renders server data. ---
    await page.goto('/settings/audit')
    await expect(page.getByRole('table')).toBeVisible()
    await expect(page.getByText(/共 \d+ 条事件/)).toBeVisible()

    // --- Server-side action filter. ---
    const filterResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/audit') && res.url().includes('action=project.create'),
    )
    await page.getByPlaceholder('例如 project.create').fill('project.create')
    await page.getByRole('button', { name: '查询' }).click()
    const filtered = await filterResponse
    expect(filtered.status()).toBe(200)
    const filterUrl = new URL(filtered.url())
    expect(filterUrl.searchParams.get('action')).toBe('project.create')
    expect(filterUrl.searchParams.get('page')).toBe('1')
    const filteredBody = (await filtered.json()) as {
      items: Array<{ action: string; result: string }>
      total: number
      page: number
      page_size: number
    }
    // Every row returned by the server is the filtered action (truly
    // server-side, not ghost rows that the UI hides).
    expect(filteredBody.total).toBeGreaterThanOrEqual(23)
    expect(filteredBody.items.length).toBeGreaterThan(0)
    expect(filteredBody.items.every((e) => e.action === 'project.create')).toBe(true)
    expect(filteredBody.items.every((e) => e.result === 'success')).toBe(true)
    // The rendered table only shows project.create values.
    const actionCells = page.locator('table code')
    await expect(actionCells.first()).toHaveText('project.create')

    // --- Pagination: switch page size to 10, then go to page 2. ---
    const sizeResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/audit') && res.url().includes('page_size=10'),
    )
    await page.getByTitle('20 条/页').click()
    await page.getByRole('option', { name: '10 条/页' }).click()
    const sized = await sizeResponse
    expect(sized.status()).toBe(200)
    const sizedBody = (await sized.json()) as { page: number; page_size: number; items: unknown[] }
    expect(sizedBody.page_size).toBe(10)
    expect(sizedBody.items.length).toBe(10)

    const page2Response = page.waitForResponse(
      (res) =>
        res.url().includes('/api/v1/audit') &&
        res.url().includes('page_size=10') &&
        res.url().includes('page=2'),
    )
    await page.getByTitle('2', { exact: true }).click()
    const page2 = await page2Response
    expect(page2.status()).toBe(200)
    const page2Body = (await page2.json()) as { page: number; page_size: number; items: Array<{ action: string }> }
    expect(page2Body.page).toBe(2)
    expect(page2Body.items.length).toBeGreaterThan(0)
    expect(page2Body.items.every((e) => e.action === 'project.create')).toBe(true)
  })
})
