import { expect, test } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/** v0.10.0 前端页面真实栈冒烟：登录后访问新增经营页面，确认不报错且加载真实 API 数据。 */

const API = '/api/v1'

async function api<T>(token: string, method: 'GET' | 'POST', path: string, data?: unknown): Promise<T> {
  const ctx = await newApiContext()
  try {
    const res = method === 'GET' ? await ctx.get(path, { headers: { Authorization: `Bearer ${token}` } }) : await ctx.post(path, { headers: { Authorization: `Bearer ${token}` }, data })
    expect(res.ok(), `${method} ${path} -> ${res.status()}`).toBeTruthy()
    return (await res.json()) as T
  } finally {
    await ctx.dispose()
  }
}

test('v0.10.0 新页面真实数据渲染（预算/采购/材料/应付/对账/四区）', async ({ page }) => {
  const owner = await createTenantUser({ label: 'v010pages' })
  const project = await createProject(owner.token, { name: '页面冒烟项目' })
  const pid = project.id
  for (const s of ['planned', 'active']) {
    await api(owner.token, 'POST', `${API}/projects/${pid}/transition`, { to_status: s })
  }
  const cats = await api<{ id: string; code: string }[]>(owner.token, 'GET', `${API}/cost-categories`)
  const cat = cats.find((c) => c.code === 'MATERIAL')!
  await api(owner.token, 'POST', `${API}/projects/${pid}/budgets/versions`, {
    items: [{ cost_category_id: cat.id, name: '材料预算', quantity: '1', unit_price: '88000.00' }],
  })

  await page.goto('/login')
  await page.getByLabel(/邮箱/).fill(owner.email)
  await page.getByLabel(/密码/).fill(owner.password)
  await page.getByRole('button', { name: /登\s*录/ }).click()
  await page.waitForURL(/dashboard|projects/)

  for (const [path, text] of [
    [`/projects/${pid}/business`, '项目经营分析'],
    [`/projects/${pid}/budget`, '项目预算'],
    [`/projects/${pid}/procurement/orders`, '采购订单'],
    [`/projects/${pid}/materials/stock`, '仓库与库存'],
    [`/projects/${pid}/payables`, '应付款'],
    [`/projects/${pid}/cost/reconciliation`, '成本对账'],
  ] as const) {
    await page.goto(path)
    await expect(page.getByText(text).first()).toBeVisible()
  }
  await page.goto(`/projects/${pid}/budget`)
  await expect(page.getByText('88000.00').first()).toBeVisible()
})
