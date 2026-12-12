import { expect, test } from '@playwright/test'
import {
  API_ROOT,
  createTenantUser,
  newApiContext,
  readError,
} from './fixtures/api'

test.describe('auth: login page + unified errors', () => {
  test('login form validates required fields client-side (no request sent)', async ({ page }) => {
    await page.goto('/login')

    let loginCalls = 0
    page.on('request', (req) => {
      if (req.url().includes('/api/v1/auth/login')) loginCalls += 1
    })

    await page.getByRole('button', { name: '登录', exact: true }).click()

    // Ant Design Form surfaces required-field errors inline.
    await expect(page.getByText('请输入邮箱')).toBeVisible()
    await expect(page.getByText('请输入密码')).toBeVisible()
    // Invalid email format is rejected before any network call.
    await page.getByLabel('邮箱').fill('not-an-email')
    await page.getByLabel('密码').fill('whatever-123')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.getByText('请输入有效的邮箱地址')).toBeVisible()

    expect(loginCalls, 'validation failures must not reach the backend').toBe(0)
  })

  test('wrong password shows the unified error and stays on /login', async ({ page }) => {
    const user = await createTenantUser({ label: 'wrongpw' })

    // The backend returns a uniform error payload; capture the real response.
    const loginResponse = page.waitForResponse(
      (res) => res.url().includes('/api/v1/auth/login') && res.request().method() === 'POST',
    )
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill('definitely-the-wrong-password')
    await page.getByRole('button', { name: '登录', exact: true }).click()

    const res = await loginResponse
    expect(res.status()).toBe(401)
    const error = await readError(res)
    // Wrong credentials use the unified unauthorized code, not a leaked detail.
    expect(['unauthorized', 'invalid_credentials']).toContain(error.code)
    expect(error.request_id, 'error payload must carry a request id').toBeTruthy()

    await expect(page.getByRole('alert').filter({ hasText: '登录失败' })).toBeVisible()
    expect(page.url()).toContain('/login')
    // No session cookie should be minted for a failed login.
    const cookies = await page.context().cookies()
    expect(cookies.find((c) => c.name === 'xiangmu_refresh')).toBeUndefined()
  })

  test('login success lands on the dashboard with a real /auth/me', async ({ page }) => {
    const user = await createTenantUser({ label: 'loginok', fullName: '登录成功用户' })

    const meResponse = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/auth/me') && res.status() === 200,
    )
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill(user.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    const me = await meResponse
    const meBody = (await me.json()) as { email: string; tenant_id: string }
    expect(meBody.email).toBe(user.email)
    expect(meBody.tenant_id).toBe(user.tenantId)

    // The dashboard heading is derived from /auth/me tenant name.
    await expect(page.getByRole('heading', { level: 3 })).toContainText('工作台')
    await expect(page.getByRole('button', { name: '打开用户菜单' })).toBeVisible()
  })

  test('logout returns to /login and clears the session', async ({ page }) => {
    const user = await createTenantUser({ label: 'logout' })

    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill(user.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    const logoutResponse = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/auth/logout') && res.request().method() === 'POST',
    )
    await page.getByRole('button', { name: '打开用户菜单' }).click()
    await page.getByRole('menuitem', { name: '退出登录' }).click()

    const res = await logoutResponse
    expect(res.status()).toBe(204)
    await page.waitForURL('**/login')
    await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible()

    // Reloading /dashboard must bounce back to /login (refresh cookie revoked).
    await page.goto('/dashboard')
    await page.waitForURL('**/login')
  })

  test('unauthenticated API returns the unified 401 shape with request id', async () => {
    const api = await newApiContext()
    try {
      const res = await api.get('/api/v1/projects')
      expect(res.status()).toBe(401)
      const err = await readError(res)
      // Missing bearer -> 401 unauthorized-family code, never a 200.
      expect(['missing_token', 'unauthorized']).toContain(err.code)
      expect(err.request_id).toBeTruthy()

      // A garbage token must also be rejected, not silently accepted.
      const bad = await api.get('/api/v1/auth/me', {
        headers: { Authorization: 'Bearer not-a-real-token' },
      })
      expect(bad.status()).toBe(401)
      const badErr = await readError(bad)
      expect(badErr.code).toBeTruthy()
      expect(API_ROOT).toContain('/api/v1')
    } finally {
      await api.dispose()
    }
  })
})
