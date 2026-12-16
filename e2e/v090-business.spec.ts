import { expect, test, type APIRequestContext } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * v0.9.0 经营业务闭环 E2E（真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 覆盖完整业务链：项目 -> 合同创建/提交/审核生效 -> 付款计划 -> 收款登记 ->
 * 合同变更提交/审核（金额更新） -> 成本登记/确认 -> 企业经营工作台汇总 ->
 * 项目经营详情页面。所有数据来自真实 API 与数据库，不使用 Mock。
 */

async function api<T>(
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

test.describe('v0.9.0 企业经营业务闭环', () => {
  test('合同/变更/收款/成本真实数据驱动经营工作台与项目详情', async ({ page }) => {
    const owner = await createTenantUser({ label: 'v090owner' })
    const project = await createProject(owner.token, { name: '经营闭环项目 A' })

    // 项目转为 active（草稿/计划 -> 计划 -> 在建）。
    const step1 = await api<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${project.id}/transition`,
      { to_status: 'planned', reason: 'e2e start' },
    )
    expect(step1.status).toBe(200)
    const step2 = await api<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${project.id}/transition`,
      { to_status: 'active', reason: 'e2e active' },
    )
    expect(step2.status).toBe(200)

    // 1. 创建合同 -> 提交 -> 审核通过生效。
    const created = await api<{ id: string; status: string; current_amount: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${project.id}/contracts`,
      {
        contract_no: 'HT-E2E-001',
        contract_name: '弱电智能化施工合同',
        contract_type: 'construction',
        counterparty_name: '甲方建设有限公司',
        signed_at: '2026-01-10',
        effective_at: '2026-01-15',
        expired_at: '2027-01-15',
        original_amount: '100000.00',
      },
    )
    expect(created.status).toBe(201)
    expect(created.body.status).toBe('draft')
    const contractId = created.body.id

    expect(
      (await api(owner.token, 'POST', `/api/v1/contracts/${contractId}/submit`)).status,
    ).toBe(200)
    const reviewed = await api<{ status: string; current_amount: string }>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/review`,
      { approve: true, comment: '审核通过' },
    )
    expect(reviewed.status).toBe(200)
    expect(reviewed.body.status).toBe('active')
    expect(reviewed.body.current_amount).toBe('100000.00')

    // 2. 付款计划 + 收款登记。
    const plan = await api<{ id: string }>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/payment-plans`,
      {
        installment_name: '首期款',
        planned_amount: '40000.00',
        planned_date: '2030-01-01',
      },
    )
    expect(plan.status).toBe(201)
    const receipt = await api<{ id: string; status: string }>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/receipts`,
      {
        payment_plan_id: plan.body.id,
        receipt_no: 'SK-E2E-001',
        received_amount: '20000.00',
        received_at: '2026-02-01',
        payment_method: 'bank_transfer',
        description: '首期收款',
      },
      { 'Idempotency-Key': 'e2e-receipt-001' },
    )
    expect(receipt.status).toBe(201)
    expect(receipt.body.status).toBe('active')

    // 3. 合同变更 + 审核通过，当前合同金额 100000 -> 110000。
    const change = await api<{ id: string; status: string; proposed_amount: string }>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/changes`,
      {
        change_type: 'amount',
        change_reason: '增加施工范围',
        amount_delta: '10000.00',
      },
    )
    expect(change.status).toBe(201)
    expect(change.body.status).toBe('draft')
    expect(change.body.proposed_amount).toBe('110000.00')
    expect(
      (await api(owner.token, 'POST', `/api/v1/contract-changes/${change.body.id}/submit`)).status,
    ).toBe(200)
    const changeReviewed = await api<{ status: string; effective_at: string | null }>(
      owner.token,
      'POST',
      `/api/v1/contract-changes/${change.body.id}/review`,
      { approve: true, comment: '同意变更' },
    )
    expect(changeReviewed.status).toBe(200)
    expect(changeReviewed.body.status).toBe('approved')
    const contractAfter = await api<{ current_amount: string }>(
      owner.token,
      'GET',
      `/api/v1/contracts/${contractId}`,
    )
    expect(contractAfter.body.current_amount).toBe('110000.00')

    // 4. 成本登记 -> 提交 -> 确认。
    const cost = await api<{ id: string; status: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${project.id}/cost-records`,
      {
        contract_id: contractId,
        cost_category_code: 'LABOR',
        cost_name: '现场人工费',
        amount: '30000.00',
        occurred_at: '2026-02-10',
        description: '人工成本',
      },
    )
    expect(cost.status).toBe(201)
    expect(cost.body.status).toBe('draft')
    expect((await api(owner.token, 'POST', `/api/v1/cost-records/${cost.body.id}/submit`)).status).toBe(
      200,
    )
    const confirmed = await api<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/cost-records/${cost.body.id}/confirm`,
    )
    expect(confirmed.status).toBe(200)
    expect(confirmed.body.status).toBe('confirmed')

    // 5. 企业经营工作台聚合校验（真实数据库计算）。
    const enterprise = await api<{
      overview: Record<string, string | number>
      projects: Array<{ id: string }>
      risks: Array<{ risk_type: string }>
    }>(owner.token, 'GET', '/api/v1/workbench/enterprise')
    expect(enterprise.status).toBe(200)
    expect(Number(enterprise.body.overview.contract_current_amount)).toBe(110000)
    expect(Number(enterprise.body.overview.received_amount)).toBe(20000)
    expect(Number(enterprise.body.overview.outstanding_amount)).toBe(90000)
    expect(Number(enterprise.body.overview.confirmed_cost_amount)).toBe(30000)
    expect(Number(enterprise.body.overview.registered_gross_margin)).toBe(80000)
    expect(enterprise.body.projects.some((p) => p.id === project.id)).toBeTruthy()

    // 6. 浏览器：经营工作台与项目详情经营信息展示真实数据。
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(owner.email)
    await page.getByLabel('密码').fill(owner.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')

    await page.goto('/enterprise-workbench')
    await expect(page.getByRole('heading', { name: '经营工作台' }).first()).toBeVisible()
    await expect(page.getByText('经营闭环项目 A').first()).toBeVisible()
    await expect(page.getByText('¥110,000.00').first()).toBeVisible()
    await expect(page.getByText('¥80,000.00').first()).toBeVisible()

    await page.goto(`/contracts/${contractId}`)
    await expect(page.getByText('弱电智能化施工合同').first()).toBeVisible()
    await expect(page.getByText('¥110,000.00').first()).toBeVisible()
    await expect(page.getByText('¥20,000.00').first()).toBeVisible()

    await page.goto(`/projects/${project.id}`)
    await page.getByRole('tab', { name: '经营信息' }).click()
    await expect(page.getByText('项目经营汇总').first()).toBeVisible()
    await expect(page.getByText('弱电智能化施工合同').first()).toBeVisible()
  })
})
