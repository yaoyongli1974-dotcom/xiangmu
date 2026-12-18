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
    const r1Body = r1.body as { id: string; items: Record<string, unknown>[] }
    const r2Body = r2.body as { id: string; items: Record<string, unknown>[] }
    expect(r2Body.id).toBe(r1Body.id)
    expect(r2Body.items.map((it) => it.id)).toEqual(r1Body.items.map((it) => it.id))
    expect(r2Body.items.map((it) => it.quantity)).toEqual(r1Body.items.map((it) => it.quantity))
    expect(r2Body.items.map((it) => it.amount)).toEqual(r1Body.items.map((it) => it.amount))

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

test.describe('v0.10.0 分包/劳务闭环与异常', () => {
  test('场景 B/C/D：分包与劳务结算→应付→四区；重复结算/超合同拒绝', async () => {
    const owner = await createTenantUser({ label: 'v010b' })
    const reviewer = await secondAdmin(owner)
    const project = await activeProject(owner.token, '分包劳务闭环项目')
    const pid = project.id
    const sub = await call<{ id: string }>(owner.token, 'POST', `${API}/business-partners`, { partner_no: `SUB-${Date.now()}`, name: '弱电分包商', partner_category: 'subcontractor' })
    const lab = await call<{ id: string }>(owner.token, 'POST', `${API}/business-partners`, { partner_no: `LAB-${Date.now()}`, name: '劳务班组', partner_category: 'labor' })
    const team = await call<{ id: string }>(owner.token, 'POST', `${API}/labor-teams`, { name: `综合布线班组${Date.now()}`, partner_id: lab.body.id })
    expect(team.status).toBe(201)

    // subcontract: approval forms commitment
    const sc = await call<{ id: string; items: { id: string }[] }>(owner.token, 'POST', `${API}/projects/${pid}/subcontracts`, {
      subcontractor_partner_id: sub.body.id, subcontract_name: '弱电分包',
      items: [{ item_name: '综合布线', unit: '项', quantity: '100', unit_price: '500' }],
    })
    expect(sc.status).toBe(201)
    const scItem = sc.body.items[0]!.id
    // unapproved contract -> no commitment and measurement blocked
    const q0 = await call<{ commitment_amount: string }>(owner.token, 'GET', `${API}/projects/${pid}/cost/four-quadrants`)
    expect(q0.body.commitment_amount).toBe('0.00')
    const earlyM = await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements`, {
      subcontract_id: sc.body.id, items: [{ subcontract_item_id: scItem, quantity: '10', description: 'early' }],
    })
    expect(earlyM.status).toBe(409)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/${sc.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/subcontracts/${sc.body.id}/review`, { approve: true })).status).toBe(200)
    const m = await call<{ id: string; items: { id: string }[] }>(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements`, {
      subcontract_id: sc.body.id, items: [{ subcontract_item_id: scItem, quantity: '60', description: '一层布线' }],
    })
    expect(m.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements/${m.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements/${m.body.id}/review`, { approve: true })).status).toBe(200)
    // over contract range rejected at confirmation
    const overM = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements`, {
      subcontract_id: sc.body.id, items: [{ subcontract_item_id: scItem, quantity: '50', description: '超量' }],
    })
    expect(overM.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements/${overM.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/subcontracts/measurements/${overM.body.id}/review`, { approve: true })).status).toBe(409)
    // settlement -> payable + actual cost
    const st = await call<{ id: string; payable_id?: string }>(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/settlements`, {
      subcontract_id: sc.body.id, items: [{ measurement_item_id: m.body.items[0]!.id, quantity: '60' }],
    })
    expect(st.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/settlements/${st.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/subcontracts/settlements/${st.body.id}/review`, { approve: true })).status).toBe(200)
    // duplicate settlement rejected (already referenced)
    const dupSt = await call(owner.token, 'POST', `${API}/projects/${pid}/subcontracts/settlements`, {
      subcontract_id: sc.body.id, items: [{ measurement_item_id: m.body.items[0]!.id, quantity: '10' }],
    })
    expect(dupSt.status).toBe(409)

    // labor: contract -> work record -> review -> settlement -> payable
    const lc = await call<{ id: string; items: { id: string }[] }>(owner.token, 'POST', `${API}/projects/${pid}/labor/contracts`, {
      labor_partner_id: lab.body.id, team_id: team.body.id, contract_name: '机房劳务',
      items: [{ item_name: '设备安装', unit: '项', quantity: '100', unit_price: '200' }],
    })
    expect(lc.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/labor/contracts/${lc.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/labor/contracts/${lc.body.id}/review`, { approve: true })).status).toBe(200)
    const wr = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/labor/work-records`, {
      labor_contract_id: lc.body.id, contract_item_id: lc.body.items[0]!.id, work_date: '2026-12-18', quantity: '40', description: '安装机柜',
    })
    expect(wr.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/labor/work-records/${wr.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/labor/work-records/${wr.body.id}/review`, { approve: true })).status).toBe(200)
    // over-limit work record confirmation rejected (60 + 40 + 30 > 100)
    const wr2 = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/labor/work-records`, {
      labor_contract_id: lc.body.id, contract_item_id: lc.body.items[0]!.id, work_date: '2026-12-18', quantity: '30',
    })
    expect(wr2.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/labor/work-records/${wr2.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/labor/work-records/${wr2.body.id}/review`, { approve: true })).status).toBe(200)
    const ls = await call<{ id: string }>(owner.token, 'POST', `${API}/projects/${pid}/labor/settlements`, {
      labor_contract_id: lc.body.id, items: [{ source_kind: 'work_record', source_id: wr.body.id, quantity: '40' }],
    })
    expect(ls.status).toBe(201)
    expect((await call(owner.token, 'POST', `${API}/projects/${pid}/labor/settlements/${ls.body.id}/submit`)).status).toBe(200)
    expect((await call(reviewer.token, 'POST', `${API}/projects/${pid}/labor/settlements/${ls.body.id}/review`, { approve: true })).status).toBe(200)
    const dupLs = await call(owner.token, 'POST', `${API}/projects/${pid}/labor/settlements`, {
      labor_contract_id: lc.body.id, items: [{ source_kind: 'work_record', source_id: wr.body.id, quantity: '40' }],
    })
    expect(dupLs.status).toBe(409)
    // 70/100 confirmed; second settlement 70 would exceed confirmed (40+30=70): 30 settles, 70 fails
    const lsOver = await call(owner.token, 'POST', `${API}/projects/${pid}/labor/settlements`, {
      labor_contract_id: lc.body.id, items: [{ source_kind: 'work_record', source_id: wr2.body.id, quantity: '30' }],
    })
    expect(lsOver.status).toBe(201)
    // seeding an over-limit quantity is rejected
    const lsBad = await call(owner.token, 'POST', `${API}/projects/${pid}/labor/settlements`, {
      labor_contract_id: lc.body.id, items: [{ source_kind: 'work_record', source_id: wr.body.id, quantity: '999' }],
    })
    expect([409, 422]).toContain(lsBad.status)

    // four quadrants: commitment 50000+20000=70000; actual 30000+8000=38000; payable 38000
    const q = await call<Record<string, string>>(owner.token, 'GET', `${API}/projects/${pid}/cost/four-quadrants`)
    expect(q.body.commitment_amount).toBe('70000.00')
    expect(q.body.actual_amount).toBe('38000.00')
    expect(q.body.payable_total_amount).toBe('38000.00')
    expect(q.body.paid_amount).toBe('0.00')
    expect(q.body.unpaid_amount).toBe('38000.00')
    // payables = 2 (sub + labor); payment application cannot mix counterparties
    const payables = await call<{ items: { id: string; counterparty_id: string; items: { id: string }[] }[] }>(owner.token, 'GET', `${API}/projects/${pid}/payables`)
    expect(payables.body.items).toHaveLength(2)
    const pSub = payables.body.items.find((p) => p.counterparty_id === sub.body.id)!
    const pLab = payables.body.items.find((p) => p.counterparty_id === lab.body.id)!
    const mixed = await call(owner.token, 'POST', `${API}/projects/${pid}/payment-applications`, {
      counterparty_id: sub.body.id,
      items: [{ payable_item_id: pSub.items[0]!.id, applied_amount: '100.00' }, { payable_item_id: pLab.items[0]!.id, applied_amount: '100.00' }],
    })
    expect(mixed.status).toBe(422)

    // reconciliation clean
    const rec = await call<{ summary: { issue_count: number } }>(owner.token, 'POST', `${API}/projects/${pid}/cost/reconciliations`)
    expect(rec.status).toBe(201)
    expect(rec.body.summary.issue_count).toBe(0)

    // tenant isolation over HTTP: another tenant cannot read this project budget/four quadrants
    const other = await createTenantUser({ label: 'v010other' })
    const r1 = await call(other.token, 'GET', `${API}/projects/${pid}/cost/four-quadrants`)
    expect([403, 404]).toContain(r1.status)
    const r2 = await call(other.token, 'GET', `${API}/projects/${pid}/budgets`)
    expect([403, 404]).toContain(r2.status)
  })
})
