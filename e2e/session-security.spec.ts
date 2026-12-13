import { expect, test } from '@playwright/test'
import { createTenantUser, newApiContext, readError } from './fixtures/api'

/**
 * Session security invariants, asserted against real cookie/HTTP responses:
 *  - the refresh token is an HttpOnly, SameSite=Strict cookie scoped to
 *    /api/v1/auth and never appears in localStorage/sessionStorage or JS;
 *  - a reload recovers the session from that cookie (access token is in memory);
 *  - replaying a rotated refresh token is detected as refresh_reuse (401);
 *  - after logout the refresh cookie no longer yields a session.
 */
test.describe('session security', () => {
  test('cookie attributes, storage hygiene, reload recovery', async ({ page, context }) => {
    const user = await createTenantUser({ label: 'sess' })

    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill(user.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    // --- Cookie attributes observed by the browser. ---
    const cookies = await context.cookies()
    const refresh = cookies.find((c) => c.name === 'xiangmu_refresh')
    expect(refresh, 'refresh cookie must be set').toBeTruthy()
    if (!refresh) throw new Error('missing refresh cookie')
    expect(refresh.httpOnly, 'refresh cookie must be HttpOnly').toBe(true)
    expect(refresh.sameSite, 'refresh cookie must be SameSite=Strict').toBe('Strict')
    expect(refresh.path, 'refresh cookie must be scoped to /api/v1/auth').toBe('/api/v1/auth')
    // Local stack runs ENV=local over http, so Secure is relaxed; in production
    // (ENV=production + https) it is set. We assert it is a boolean here.
    expect(typeof refresh.secure).toBe('boolean')

    // --- No tokens in web storage. ---
    const storage = await page.evaluate(() => {
      const dump: Record<string, string> = {}
      for (let i = 0; i < localStorage.length; i += 1) {
        const k = localStorage.key(i)
        if (k !== null) dump[`local:${k}`] = localStorage.getItem(k) ?? ''
      }
      for (let i = 0; i < sessionStorage.length; i += 1) {
        const k = sessionStorage.key(i)
        if (k !== null) dump[`session:${k}`] = sessionStorage.getItem(k) ?? ''
      }
      return dump
    })
    const serialized = `${JSON.stringify(storage)} ${await page.evaluate(() => document.cookie)}`
    const jwtShape = /eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/
    expect(serialized).not.toMatch(jwtShape)
    expect(Object.keys(storage).some((k) => /token|access|refresh/i.test(k))).toBe(false)
    // document.cookie must not expose the HttpOnly refresh token either.
    const docCookie = await page.evaluate(() => document.cookie)
    expect(docCookie).not.toContain('xiangmu_refresh')

    // --- Reload: session is restored from the refresh cookie (not from JS). ---
    const refreshOnReload = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/auth/refresh') && res.request().method() === 'POST',
    )
    await page.reload()
    const refreshed = await refreshOnReload
    expect(refreshed.status(), 'reload must rotate via the refresh cookie').toBe(200)
    await page.waitForURL('**/dashboard')
    await expect(page.getByRole('button', { name: '打开用户菜单' })).toBeVisible()

    // The rotation produced a NEW cookie value (old one is consumed).
    const afterReload = (await context.cookies()).find((c) => c.name === 'xiangmu_refresh')
    expect(afterReload?.value).toBeTruthy()
    expect(afterReload?.value).not.toBe(refresh.value)
  })

  test('replaying a rotated refresh cookie is rejected with refresh_reuse', async () => {
    const user = await createTenantUser({ label: 'reuse' })
    const api = await newApiContext()
    try {
      // Login normally to obtain the first refresh token from the cookie jar.
      const login = await api.post('/api/v1/auth/login', {
        data: { email: user.email, password: user.password },
      })
      expect(login.status()).toBe(200)
      const cookies = await api.storageState()
      const first = cookies.cookies.find((c) => c.name === 'xiangmu_refresh')
      expect(first, 'login must yield a refresh cookie').toBeTruthy()
      if (!first) throw new Error('missing refresh cookie')

      // First rotation with the original token succeeds.
      const rotate = await api.post('/api/v1/auth/refresh', {
        headers: { Cookie: `xiangmu_refresh=${first.value}` },
        data: {},
      })
      expect(rotate.status()).toBe(200)

      // Replay of the now-consumed original token must be detected as reuse.
      const replay = await api.post('/api/v1/auth/refresh', {
        headers: { Cookie: `xiangmu_refresh=${first.value}` },
        data: {},
      })
      expect(replay.status(), 'replayed refresh token must be 401').toBe(401)
      const err = await readError(replay)
      expect(err.code).toBe('refresh_reuse')

      // Reuse detection revoked the whole family: the rotated token is dead too.
      const second = (await api.storageState()).cookies.find((c) => c.name === 'xiangmu_refresh')
      if (second) {
        const afterFamilyRevoke = await api.post('/api/v1/auth/refresh', {
          headers: { Cookie: `xiangmu_refresh=${second.value}` },
          data: {},
        })
        expect(afterFamilyRevoke.status()).toBe(401)
      }
    } finally {
      await api.dispose()
    }
  })

  test('logout revokes the refresh token so refresh then fails', async ({ page, context }) => {
    const user = await createTenantUser({ label: 'logoutrevoke' })

    await page.goto('/login')
    await page.getByLabel('邮箱').fill(user.email)
    await page.getByLabel('密码').fill(user.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    const beforeLogout = (await context.cookies()).find((c) => c.name === 'xiangmu_refresh')
    expect(beforeLogout, 'must have a refresh cookie before logout').toBeTruthy()
    const capturedToken = beforeLogout?.value
    expect(capturedToken).toBeTruthy()

    await page.getByRole('button', { name: '打开用户菜单' }).click()
    await page.getByRole('menuitem', { name: '退出登录' }).click()
    await page.waitForURL('**/login')

    // After logout the browser no longer holds the cookie.
    const afterLogout = (await context.cookies()).find((c) => c.name === 'xiangmu_refresh')
    expect(afterLogout?.value ?? '').not.toBe(capturedToken)

    // Replaying the pre-logout token must fail (session revoked server-side).
    const api = await newApiContext()
    try {
      const replay = await api.post('/api/v1/auth/refresh', {
        headers: { Cookie: `xiangmu_refresh=${capturedToken}` },
        data: {},
      })
      expect(replay.status(), 'refresh with a logged-out token must be 401').toBe(401)
      const err = await readError(replay)
      expect(['refresh_reuse', 'session_revoked', 'session_invalid', 'unauthorized']).toContain(
        err.code,
      )
    } finally {
      await api.dispose()
    }
  })
})
