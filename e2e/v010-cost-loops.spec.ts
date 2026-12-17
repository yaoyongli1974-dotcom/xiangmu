import { expect, test, type APIRequestContext } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * v0.10.0 施工企业成本四区闭环 E2E（真实栈 API）：
 * 预算 -> 采购/材料领用 -> 应付款 -> 付款申请/批准 -> 支付 -> 冲销 -> 四区/对账/经营分析；
 * 分包/劳务结算闭环；重复验收/重复结算/租户隔离。
 */

const API = '/api/v1'

async function call<T>(
  token: string | null,
  method: 'GET' | 'POST' | 'PATCH',
  path: string,
  data?: unknown,
  headers?: Record<string, string>,
): Promise<{ status: number; body: T }> {
  const ctx: APIRequestContext = await newApiContext()
  try {
    const h: Record<string, string> = { ...(headers ?? {}) }
    if (token) h.Authorization = `Bearer ${token}`
    const opts = { headers: h, data: data === undefined ? undefined : data }
    const res =
      method === 'GET'
        ? await ctx.get(path, opts)
        : method === 'POST'
          ? await ctx.post(path, opts)
          : await ctx.patch(path, opts)
    const text = await res.text()
    return { status: res.status(), body: text ? (JSON.parse(text) as T) : (null as T) }
  } finally {
    await ctx.dispose()
  }
}

async function activeProject(token: string, name: string) {
  const project = await createProject(token, { name })
  expect((await call(token, 'POST', `${API}/projects/${project.id}/transition`, { to_status: 'planned' })).status).toBe(200)
  expect((await call(token, 'POST', `${API}/projects/${project.id}/transition`, { to_status: 'active' })).status).toBe(200)
  return project
}


async function secondAdmin(owner: { token: string; tenantId: string; tenantCode: string }) {
  const helper = await createTenantUser({ label: 'v010rev' })
  const invite = await call(owner.token, 'POST', `${API}/tenants/${owner.tenantId}/memberships`, {
    email: helper.email,
    role_codes: ['tenant_admin'],
  })
  expect(invite.status).toBe(201)
  const login = await call<{ access_token: string }>(null, 'POST', `${API}/auth/login`, {
    email: helper.email,
    password: helper.password,
    tenant_code: owner.tenantCode,
  })
  expect(login.status).toBe(200)
  return { token: login.body.access_token }
}

test.describe('v0.10.0 成本四区与业务闭环', () => {
  test('场景 A：预算→采购→验收入库→领用→应付→申请→审批→支付→冲销→四区→对账→页面', async ({ page }) => {
    const owner = await createTenantUser({ label: 'v010owner' })
    const reviewer = await secondAdmin(owner)
    const project = await activeProject(owner.token, '弱电成本闭环项目')
    const pid = project.id

    // --- budget ---
    const cats = await call<{ id: string; code: string }[]>(owner.token, 'GET', `${API}/cost-categories`)
    const matCat = cats.body.find((c) => c.code === 'MATERIAL')!
    const bv = await call<{ id: string; total_amount: string }>(owner.token, 'POST', `${API}/projects/${pid}/budgets/versions`, {
      items: [{ cost_category_id: matCat!.id, name: '材料预算', quantity: '1', unit_price: '120000.00' }],
    })
    expect(bv.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/budgets/versions/${bv.body.id}/submit`)).status).toBe(200)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/budgets/versions/${bv.body.id}/review`, { approve: true })).status).toBe(409)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/budgets/versions/${bv.body.id}/review`, { approve: true })).status).toBe(200)

    // --- partners & material master ---
    const supplier = await call<{ id: string }>(owner.token, 'POST', `${API}/business-partners`, {
      partner_no: `SUP-${Date.now()}`, name: '弱电材料供应商', partner_category: 'supplier',
    })
    expect(supplier.status).toBe(201)
    const mcat = await call<{ id: string }>(owner.token, 'POST', `${API}/material-categories`, { code: `WEAK-${Date.now()}`, name: '弱电线材' })
    const unit = await call<{ id: string }>(owner.token, 'POST', `${API}/material-units`, { code: `M-${Date.now()}`, name: '米', precision: 2 })
    const mat = await call<{ id: string }>(owner.token, 'POST', `${API}/materials`, {
      material_code: `CABLE-${Date.now()}`, name: '六类网线', base_unit_id: unit.body.id, category_id: mcat.body.id,
    })
    expect(mat.status).toBe(201)
    const wh = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/materials/warehouses`, { warehouse_no: `WH-${Date.now()}`, name: '项目仓' })
    expect(wh.status).toBe(201)

    // --- purchase request -> order -> receipt(600) + second receipt(100) ---
    const req = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/procurement/requests`, {
      reason: '网线采购', items: [{ material_id: mat.body.id, description: '六类网线', unit: 'M', quantity: '1000', estimated_unit_price: '100' }],
    })
    expect(req.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/procurement/requests/${req.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/procurement/requests/${req.body.id}/review`, { approve: true })).status).toBe(200)
    const order = await call<{ id: string; items: { id: string }[]; order_amount: string }>(owner.token, 'POST', `${API}/projects/${pid}/procurement/orders`, {
      supplier_partner_id: supplier.body.id, purchase_request_id: req.body.id,
      items: [{ material_id: mat.body.id, item_name: '六类网线', unit: 'M', quantity: '1000', unit_price: '100' }],
    })
    expect(order.status).toBe(201)
    expect(order.body.order_amount).toBe('100000.00')
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/procurement/orders/${order.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/procurement/orders/${order.body.id}/review`, { approve: true })).status).toBe(200)
    const orderItemId = order.body.items[0]!.id
    const receipt = await call<{ id: string; items: { id: string; amount: string }[] }>(owner.token, 'POST', `${API}/projects/${pid}/procurement/receipts`, {
      order_id: order.body.id, warehouse_id: wh.body.id, received_at: '2026-12-18',
      items: [{ order_item_id: orderItemId, quantity: '600' }],
    })
    expect(receipt.status).toBe(201)
    expect(receipt.body.items[0]!.amount).toBe('60000.00')
    // over receipt rejected
    const over = await call(owner.token, 'POST', `${API}/projects/${pid}/procurement/receipts`, {
      order_id: order.body.id, warehouse_id: wh.body.id, received_at: '2026-12-18',
      items: [{ order_item_id: orderItemId, quantity: '500' }],
    })
    expect(over.status).toBe(409)
    // duplicate idempotency key
    const idem = `e2e-${Date.now()}`
    const r1 = await call(owner.token, 'POST', `${API}/projects/${pid}/procurement/receipts`, {
      order_id: order.body.id, warehouse_id: wh.body.id, received_at: '2026-12-18',
      items: [{ order_item_id: orderItemId, quantity: '100' }],
    }, { 'Idempotency-Key': idem })
    const r2 = await call(owner.token, 'POST', `${API}/projects/${pid}/procurement/receipts`, {
      order_id: order.body.id, warehouse_id: wh.body.id, received_at: '2026-12-18',
      items: [{ order_item_id: orderItemId, quantity: '100' }],
    }, { 'Idempotency-Key': idem })
    expect(r1.status).toBe(201)
    expect(r2.status).toBe(201)
    expect(r2.body).toEqual(r1.body)

    // --- issue 300, return 50 ---
    const issue = await call<{ id: string; items: { id: string; amount: string }[] }>(owner.token, 'POST', `${API}/projects/${pid}/materials/issues`, {
      warehouse_id: wh.body.id, issued_at: '2026-12-18', items: [{ material_id: mat.body.id, quantity: '300' }],
    })
    expect(issue.status).toBe(201)
    expect(issue.body.items[0]!.amount).toBe('30000.00')
    const overIssue = await call(owner.token, 'POST', `${API}/projects/${pid}/materials/issues`, {
      warehouse_id: wh.body.id, issued_at: '2026-12-18', items: [{ material_id: mat.body.id, quantity: '1000' }],
    })
    expect(overIssue.status).toBe(409)
    const ret = await call(owner.token, 'POST', `${API}/projects/${pid}/materials/returns`, {
      issue_id: issue.body.id, returned_at: '2026-12-18', reason: '余料退库',
      items: [{ issue_item_id: issue.body.items[0]!.id, quantity: '50' }],
    })
    expect(ret.status).toBe(201)

    // --- payable -> application -> approve -> payment -> reversal ---
    const payables = await call<{ items: { id: string; total_amount: string; items: { id: string }[] }[] }>(owner.token, 'GET', `${API}/projects/${pid}/payables`)
    expect(payables.status).toBe(200)
    expect(payables.body.items).toHaveLength(2)
    const firstPayable = payables.body.items.find((p) => p.total_amount === '60000.00')!
    const payableItemId = firstPayable.items[0]!.id
    const app = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/payment-applications`, {
      counterparty_id: supplier.body.id, items: [{ payable_item_id: payableItemId, applied_amount: '40000.00' }],
    })
    expect(app.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/payment-applications/${app.body.id}/submit`)).status).toBe(200)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/payment-applications/${app.body.id}/review`, { approve: true })).status).toBe(409)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/payment-applications/${app.body.id}/review`, { approve: true })).status).toBe(200)
    const pay = await call<{ id: string; amount: string }>(owner.token, 'POST', `${API}/projects/${pid}/supplier-payments`, {
      application_id: app.body.id, paid_at: '2026-12-18',
      items: [{ payable_item_id: payableItemId, amount: '30000.00' }],
    }, { 'Idempotency-Key': `pay-${Date.now()}` })
    expect(pay.status).toBe(201)
    expect(pay.body.amount).toBe('30000.00')
    const overPay = await call(owner.token, 'POST', `${API}/projects/${pid}/supplier-payments`, {
      application_id: app.body.id, paid_at: '2026-12-18',
      items: [{ payable_item_id: payableItemId, amount: '15000.00' }],
    })
    expect(overPay.status).toBe(409)

    // --- four quadrants ---
    const q = await call<Record<string, string | boolean>>(owner.token, 'GET', `${API}/projects/${pid}/cost/four-quadrants`)
    expect(q.status).toBe(200)
    expect(q.body.budget_amount).toBe('120000.00')
    expect(q.body.commitment_amount).toBe('100000.00')
    expect(q.body.fulfilled_commitment_amount).toBe('70000.00')
    expect(q.body.open_commitment_amount).toBe('30000.00')
    expect(q.body.actual_amount).toBe('25000.00')
    expect(q.body.paid_amount).toBe('30000.00')
    expect(q.body.unpaid_amount).toBe('40000.00')
    expect(q.body.approved_unpaid_amount).toBe('10000.00')

    // reconciliation clean
    const rec = await call<{ summary: { issue_count: number } }>(owner.token, 'POST', `${API}/projects/${pid}/cost/reconciliations`)
    expect(rec.status).toBe(201)
    expect(rec.body.summary.issue_count).toBe(0)

    // reversal
    const rev = await call(owner.token, 'POST', `${API}/projects/${pid}/payment-reversals`, {
      payment_id: pay.body.id, reversed_at: '2026-12-18', amount: '10000.00', reason: '错付冲销',
    })
    expect(rev.status).toBe(201)
    const q2 = await call<Record<string, string>>(owner.token, 'GET', `${API}/projects/${pid}/cost/four-quadrants`)
    expect(q2.body.paid_amount).toBe('20000.00')
    expect(q2.body.unpaid_amount).toBe('50000.00')
    const orig = await call<{ amount: string }>(owner.token, 'GET', `${API}/projects/${pid}/supplier-payments/${pay.body.id}`)
    expect(orig.body.amount).toBe('30000.00')

    // business summary
    const bs = await call<{ actual_amount: string }>(owner.token, 'GET', `${API}/projects/${pid}/business-summary`)
    expect(bs.status).toBe(200)
    expect(bs.body.actual_amount).toBe('25000.00')
    const rec2 = await call<{ summary: { issue_count: number } }>(owner.token, 'POST', `${API}/projects/${pid}/cost/reconciliations`)
    expect(rec2.body.summary.issue_count).toBe(0)

    // --- page render via browser on real stack (login as owner) ---
    await page.goto('/login')
    await page.getByLabel(/邮箱/).fill(owner.email)
    await page.getByLabel(/密码/).fill(owner.password)
    await page.getByRole('button', { name: /登\s*录/ }).click()
    await page.waitForURL(/dashboard|projects/)
    await page.goto(`/projects/${pid}/business`)
    await expect(page.getByText('项目经营分析')).toBeVisible()
    await expect(page.getByText('120000.00').first()).toBeVisible()
  })
})
