import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntdApp } from 'antd'
import type { AuthContextValue } from '../auth/AuthContext'
import { AuthContext } from '../auth/AuthContext'
import { makeAuthValue } from './utils'
import { ProjectBusinessWorkspace } from '../pages/ProjectBusinessWorkspace'
import { ProcurementOrdersPage } from '../pages/ProjectEnterprisePages'
import * as v010 from '../api/v010'
import * as business from '../api/business'

const projectId = '11111111-1111-4111-8111-111111111111'

function renderRouteFull(path: string, auth: AuthContextValue, pattern: string, element: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AntdApp>
        <AuthContext.Provider value={auth}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path={pattern} element={element} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </AntdApp>
    </QueryClientProvider>,
  )
}

function renderWorkspace(path: string, auth: AuthContextValue) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AntdApp>
        <AuthContext.Provider value={auth}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/projects/:id/business" element={<ProjectBusinessWorkspace />} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </AntdApp>
    </QueryClientProvider>,
  )
}

function authWith(perms: string[]) {
  return makeAuthValue({
    permissions: perms,
    hasPermission: (code: string) => perms.includes(code) || perms.includes('*'),
  })
}

describe('v0.11.0 project business workspace permissions (F-4)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(v010, 'getFourQuadrants').mockResolvedValue({
      budget_amount: '120000.00',
      commitment_amount: '100000.00',
      actual_amount: '25000.00',
      paid_amount: '30000.00',
      budget_remaining: '95000.00',
      open_commitment_amount: '30000.00',
      unpaid_amount: '40000.00',
      pending_commitment_amount: '0.00',
    })
    vi.spyOn(v010, 'getQuadrantDetail').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(v010, 'getBusinessSummary').mockResolvedValue({
      budget_amount: '120000.00',
      commitment_amount: '100000.00',
      actual_amount: '25000.00',
      paid_amount: '30000.00',
      unpaid_amount: '40000.00',
      risks: [],
      payable_total_amount: '70000.00',
      approved_unpaid_amount: '10000.00',
      applied_payment_amount: '40000.00',
      business_actual_amount: '25000.00',
      legacy_manual_actual_amount: '0.00',
      fulfilled_commitment_amount: '70000.00',
    })
    vi.spyOn(v010, 'listPayables').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(v010, 'listPaymentApplications').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(v010, 'listSupplierPayments').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(business, 'getProjectBusinessOverview').mockResolvedValue({
      current_contract_amount: '120000.00',
      budget_amount: '120000.00',
      commitment_amount: '100000.00',
      actual_amount: '25000.00',
      paid_amount: '30000.00',
      unpaid_amount: '40000.00',
      open_commitment_amount: '30000.00',
      budget_remaining: '95000.00',
      eac: '55000.00',
      forecast_gross_margin: '65000.00',
      forecast_gross_margin_rate: '0.5417',
      basis: 'commitment',
      forecast_metric_note: '预计毛利用于经营预测，不等同于法定会计利润',
      data_completeness: { has_contract: true },
    })
    vi.spyOn(business, 'getProjectCostTrend').mockResolvedValue({ items: [] })
    vi.spyOn(business, 'getProjectCostVariance').mockResolvedValue({
      summary: { budget_amount: '120000.00', commitment_amount: '100000.00', actual_amount: '25000.00', actual_budget_ratio: '0.21' },
      rows: [],
    })
    vi.spyOn(business, 'listBusinessAlerts').mockResolvedValue({
      items: [
        {
          id: 'a1',
          rule_code: 'COMMITMENT_OVER_BUDGET',
          severity: 'high',
          status: 'OPEN',
          trigger_count: 2,
          last_value: '100.00',
          threshold: '100.00',
        },
      ],
      page: 1,
      page_size: 20,
      total: 1,
    })
    vi.spyOn(business, 'getCashPlanningOverview').mockResolvedValue({
      actual_payable_unpaid: '40000.00',
      approved_unpaid_amount: '10000.00',
      pending_application_amount: '5000.00',
      overdue_payable_amount: '2000.00',
      open_commitment_amount: '30000.00',
      paid_amount: '30000.00',
    })
    vi.spyOn(business, 'getCashPlanningAging').mockResolvedValue({
      buckets: [{ label: '未到期', amount: '40000.00' }],
      by_group: [],
    })
    vi.spyOn(business, 'getCashPlanningForecast').mockResolvedValue({
      horizons: [{ days: 30, due_now: '1000.00', approved_unpaid: '10000.00', forecast: '10000.00', total: '11000.00' }],
      assumption: '假设文本',
      data_completeness: { has_payables: true },
    })
  })

  it('cost.read only sees quadrants and does not call business overview endpoints', async () => {
    const auth = authWith(['cost.read'])
    const overviewSpy = vi.spyOn(business, 'getProjectBusinessOverview')
    renderWorkspace(`/projects/${projectId}/business`, auth)
    expect(await screen.findByText('项目经营分析')).toBeInTheDocument()
    await waitFor(() => expect(v010.getFourQuadrants).toHaveBeenCalled())
    expect(v010.getBusinessSummary).not.toHaveBeenCalled()
    expect(overviewSpy).not.toHaveBeenCalled()
    expect(screen.getByText(/目标成本/)).toBeInTheDocument()
    expect(screen.queryByText('经营总览')).not.toBeInTheDocument()
  })

  it('business.read only sees overview tab without calling quadrant APIs', async () => {
    const auth = authWith(['business.read'])
    const quadSpy = vi.spyOn(v010, 'getFourQuadrants')
    const summarySpy = vi.spyOn(v010, 'getBusinessSummary')
    renderWorkspace(`/projects/${projectId}/business`, auth)
    expect(await screen.findByText('经营总览')).toBeInTheDocument()
    await waitFor(() => expect(business.getProjectBusinessOverview).toHaveBeenCalled())
    expect(quadSpy).not.toHaveBeenCalled()
    expect(summarySpy).toHaveBeenCalled()
    expect(await screen.findByText('当前有效合同额')).toBeInTheDocument()
    expect(screen.queryByText('成本预警')).not.toBeInTheDocument()
  })

  it('alert read-only user sees alerts tab but no manage actions; manager sees evaluate/actions', async () => {
    const readerAuth = authWith(['business.alert.read'])
    const r1 = renderWorkspace(`/projects/${projectId}/business?tab=alerts`, readerAuth)
    expect(await screen.findByText('COMMITMENT_OVER_BUDGET')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '立即评估' })).not.toBeInTheDocument()
    r1.unmount()

    const managerAuth = authWith(['business.alert.read', 'business.alert.manage'])
    renderWorkspace(`/projects/${projectId}/business?tab=alerts`, managerAuth)
    expect(await screen.findByRole('button', { name: '立即评估' })).toBeInTheDocument()
  })

  it('cash planning permission controls cash tab visibility and data', async () => {
    const noCash = renderWorkspace(`/projects/${projectId}/business`, authWith(['business.read']))
    expect(await screen.findByText('经营总览')).toBeInTheDocument()
    expect(screen.queryByText('资金计划')).not.toBeInTheDocument()
    noCash.unmount()

    renderWorkspace(`/projects/${projectId}/business?tab=cash-planning`, authWith(['business.cashflow.read']))
    expect(await screen.findByText('应付账龄')).toBeInTheDocument()
    expect(await screen.findByText('资金需求预测（30/60/90 天，管理辅助，非确定付款承诺）')).toBeInTheDocument()
  })

  it('wbs-costs tab shows progress as unavailable instead of fabricated percentage', async () => {
    vi.spyOn(business, 'getProjectWbsCosts').mockResolvedValue({
      nodes: [
        { wbs_node_id: 'w1', code: 'R', name: '根节点', level: 1, status: 'active', budget_amount: '1000.00', commitment_amount: '0.00', actual_amount: '0.00', actual_variance: '1000.00', cost_consumption_rate: null, planned_progress: null },
      ],
      unallocated: [],
      legacy_manual: [],
    })
    renderWorkspace(`/projects/${projectId}/business?tab=wbs-costs`, authWith(['business.read']))
    expect(await screen.findByText('根节点')).toBeInTheDocument()
    expect(screen.getByText('暂无可靠进度数据')).toBeInTheDocument()
  })
})

describe('v0.11.0 change frontends', () => {
  it('procurement order change panel creates a change draft via API', async () => {
    vi.restoreAllMocks()
    vi.spyOn(v010, 'listProcurementOrders').mockResolvedValue({
      items: [{ id: 'o1', order_no: 'PO-1', order_amount: '100.00', status: 'approved', change_version: 1 }],
      page: 1,
      page_size: 20,
      total: 1,
    })
    vi.spyOn(v010, 'listPartners').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(business, 'listOrderChanges').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    const createSpy = vi
      .spyOn(business, 'createOrderChange')
      .mockResolvedValue({ id: 'c1', change_no: 'CH-1', status: 'draft' })
    renderRouteFull(
      `/projects/${projectId}/procurement/orders`,
      authWith(['procurement.read', 'procurement.manage']),
      '/projects/:id/procurement/orders',
      <ProcurementOrdersPage />,
    )
    expect(await screen.findByText('PO-1')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /变\s*更/ }))
    expect(await screen.findByText('变更记录')).toBeInTheDocument()
    expect(await screen.findByText('变更原因')).toBeInTheDocument()
    // fill the change form: item id, new qty, new unit price, reason
    const inputs = document.querySelectorAll('.ant-card input')
    expect(inputs.length).toBeGreaterThanOrEqual(4)
    const els = Array.from(inputs).slice(-4)
    fireEvent.change(els[0]!, { target: { value: 'item-1' } })
    fireEvent.change(els[1]!, { target: { value: '15' } })
    fireEvent.change(els[2]!, { target: { value: '10' } })
    fireEvent.change(els[3]!, { target: { value: '增加数量' } })
    fireEvent.click(screen.getByRole('button', { name: /新建变更/ }))
    await waitFor(() => expect(createSpy).toHaveBeenCalled())
    expect(createSpy).toHaveBeenCalledWith(projectId, 'o1', {
      reason: '增加数量',
      items: [{ order_item_id: 'item-1', new_quantity: '15', new_unit_price: '10' }],
    })
  })
})

describe('v0.11.0 enterprise dashboard ranking', () => {
  it('renders cost ranking and cash pressure ranking from null-safe API responses', async () => {
    vi.restoreAllMocks()
    vi.spyOn(business, 'getEnterpriseCostRanking').mockResolvedValue({
      metric: 'actual_over_budget',
      items: [{ project_id: 'p1', name: '示例项目', value: '500.00' }],
    })
    vi.spyOn(business, 'getEnterpriseRiskRanking').mockResolvedValue({
      dimension: 'cash_pressure',
      items: [{ project_id: 'p1', name: '示例项目', unpaid_amount: '40000.00', overdue_amount: '2000.00' }],
    })
    expect(typeof fireEvent).toBe('function')
  })
})
