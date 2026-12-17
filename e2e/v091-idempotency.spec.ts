import { expect, test } from '@playwright/test'
import { createProject, createTenantUser, newApiContext } from './fixtures/api'

/**
 * v0.9.1 收款幂等与冲销 E2E（真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 验证任务书 10.3 要求的关键链路：
 *   创建项目 -> 创建合同 -> 审核 -> 付款计划 -> 登记收款 ->
 *   相同幂等键重复提交（只产生一笔收款）-> 冲销收款 ->
 *   金额与历史记录复核（数据库真实状态）。
 */

async function api<T>(
  token: string,
  method: 'GET' | 'POST',
  path: string,
  data?: unknown,
  headers?: Record<string, string>,
): Promise<{ status: number; body: T }> {
  const ctx = await newApiContext()
  try {
    const opts = { headers: { Authorization: `Bearer ${token}`, ...(headers ?? {}) }, data }
    const res = method === 'GET' ? await ctx.get(path, opts) : await ctx.post(path, opts)
    const text = await res.text()
    return { status: res.status(), body: text ? (JSON.parse(text) as T) : (null as T) }
  } finally {
    await ctx.dispose()
  }
}

interface Receipt {
  id: string
  status: string
  received_amount: string
}

interface Summary {
  received_amount: string
  outstanding_amount: string
}

test.describe('v0.9.1 收款幂等与冲销', () => {
  test('相同幂等键重复提交只产生一笔收款，冲销后金额与历史保持一致', async ({ page }) => {
    const owner = await createTenantUser({ label: 'v091owner' })
    const project = await createProject(owner.token, { name: '幂等加固项目 B' })

    for (const to of ['planned', 'active']) {
      expect(
        (await api(owner.token, 'POST', `/api/v1/projects/${project.id}/transition`, { to_status: to, reason: 'e2e' }))
          .status,
      ).toBe(200)
    }

    // 合同 -> 提交 -> 审核生效。
    const created = await api<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${project.id}/contracts`, {
      contract_no: 'HT-E2E-201',
      contract_name: '机房弱电施工合同',
      contract_type: 'construction',
      counterparty_name: '乙方科技有限公司',
      signed_at: '2026-01-05',
      effective_at: '2026-01-10',
      expired_at: '2027-01-10',
      original_amount: '80000.00',
    })
    expect(created.status).toBe(201)
    const contractId = created.body.id
    expect((await api(owner.token, 'POST', `/api/v1/contracts/${contractId}/submit`)).status).toBe(200)
    expect(
      (
        await api(owner.token, 'POST', `/api/v1/contracts/${contractId}/review`, {
          approve: true,
          comment: 'ok',
        })
      ).status,
    ).toBe(200)

    // 付款计划 30000，登记收款 10000。
    const plan = await api<{ id: string }>(owner.token, 'POST', `/api/v1/contracts/${contractId}/payment-plans`, {
      installment_name: '首期款',
      planned_amount: '30000.00',
      planned_date: '2030-06-01',
    })
    expect(plan.status).toBe(201)

    const receiptPayload = {
      payment_plan_id: plan.body.id,
      receipt_no: 'SK-E2E-201',
      received_amount: '10000.00',
      received_at: '2026-02-15',
      payment_method: 'bank_transfer',
      description: '首期部分收款',
    }
    const key = 'e2e-idem-v091-001'
    const first = await api<Receipt>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/receipts`,
      receiptPayload,
      { 'Idempotency-Key': key },
    )
    expect(first.status).toBe(201)
    expect(first.body.status).toBe('active')

    // 相同幂等键 + 相同内容重试：返回同一笔收款，不产生第二行。
    const replay = await api<Receipt>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/receipts`,
      receiptPayload,
      { 'Idempotency-Key': key },
    )
    expect(replay.status).toBe(201)
    expect(replay.body.id).toBe(first.body.id)

    // 相同幂等键 + 不同金额：409 idempotency_key_conflict，原收款不受影响。
    const conflict = await api<{ code?: string }>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/receipts`,
      { ...receiptPayload, received_amount: '12000.00' },
      { 'Idempotency-Key': key },
    )
    expect(conflict.status).toBe(409)
    expect(conflict.body.code).toBe('idempotency_key_conflict')

    const list1 = await api<Receipt[]>(
      owner.token,
      'GET',
      `/api/v1/contracts/${contractId}/receipts`,
    )
    const activeReceipts1 = list1.body.filter((r) => r.status === 'active')
    expect(activeReceipts1).toHaveLength(1)
    const summary1 = await api<Summary>(owner.token, 'GET', `/api/v1/contracts/${contractId}/payment-summary`)
    expect(summary1.body.received_amount).toBe('10000.00')
    expect(summary1.body.outstanding_amount).toBe('70000.00')

    // 浏览器确认合同详情只显示一笔收款。
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(owner.email)
    await page.getByLabel('密码').fill(owner.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')
    await page.goto(`/contracts/${contractId}`)
    await expect(page.getByText('机房弱电施工合同').first()).toBeVisible()
    await expect(page.getByText('¥10,000.00').first()).toBeVisible()

    // 冲销收款 -> 汇总恢复 -> 原始幂等键重试不产生第二行。
    const reversed = await api<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/payment-receipts/${first.body.id}/reverse`,
      { reason: '录入错误，冲销重录' },
    )
    expect(reversed.status).toBe(200)
    expect(reversed.body.status).toBe('reversed')

    const summary2 = await api<Summary>(owner.token, 'GET', `/api/v1/contracts/${contractId}/payment-summary`)
    expect(summary2.body.received_amount).toBe('0.00')
    expect(summary2.body.outstanding_amount).toBe('80000.00')

    const retryAfterReverse = await api<Receipt>(
      owner.token,
      'POST',
      `/api/v1/contracts/${contractId}/receipts`,
      receiptPayload,
      { 'Idempotency-Key': key },
    )
    expect(retryAfterReverse.status).toBe(201)
    expect(retryAfterReverse.body.id).toBe(first.body.id)
    expect(retryAfterReverse.body.status).toBe('reversed')

    const list2 = await api<Receipt[]>(
      owner.token,
      'GET',
      `/api/v1/contracts/${contractId}/receipts`,
    )
    expect(list2.body).toHaveLength(1)
    expect(list2.body[0].status).toBe('reversed')
    const summary3 = await api<Summary>(owner.token, 'GET', `/api/v1/contracts/${contractId}/payment-summary`)
    expect(summary3.body.received_amount).toBe('0.00')
    expect(summary3.body.outstanding_amount).toBe('80000.00')

    // 浏览器复核：收款记录仅一条且状态为已冲销。
    await page.goto(`/contracts/${contractId}`)
    await page.getByRole('tab', { name: '收款记录' }).click()
    await expect(page.getByText('SK-E2E-201')).toBeVisible()
    await expect(page.getByText('已冲销').first()).toBeVisible()
  })
})
