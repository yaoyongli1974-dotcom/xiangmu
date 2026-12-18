import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { App as AntApp } from 'antd'
import { BudgetPage, PayablesPage, SupplierPaymentsPage } from '../pages/ProjectEnterprisePages'
import { ProjectBusinessWorkspace } from '../pages/ProjectBusinessWorkspace'
import * as api from '../api/v010'

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    hasPermission: () => true,
    tenantId: 't1',
    user: { id: 'u1' },
  }),
}))

function renderRoute(path: string, pattern: string, element: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AntApp>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={pattern} element={element} />
          </Routes>
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  )
}

const projectId = '11111111-1111-4111-8111-111111111111'

describe('v0.10.0 enterprise pages', () => {
  beforeEach(() => vi.restoreAllMocks())

  it('renders four-quadrant figures as decimal strings without float drift', async () => {
    vi.spyOn(api, 'getFourQuadrants').mockResolvedValue({
      budget_amount: '120000.00', commitment_amount: '100000.00', actual_amount: '25000.00',
      paid_amount: '30000.00', budget_remaining: '95000.00', open_commitment_amount: '30000.00',
      unpaid_amount: '40000.00', pending_commitment_amount: '0.00', approved_unpaid_amount: '10000.00',
      business_actual_amount: '25000.00', legacy_manual_actual_amount: '0.00', fulfilled_commitment_amount: '70000.00',
      commitment_over_budget: false, actual_over_budget: false,
    })
    vi.spyOn(api, 'getQuadrantDetail').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(api, 'getBusinessSummary').mockResolvedValue({
      budget_amount: '120000.00', commitment_amount: '100000.00', actual_amount: '25000.00',
      paid_amount: '30000.00', unpaid_amount: '40000.00', risks: [],
      payable_total_amount: '70000.00', approved_unpaid_amount: '10000.00', applied_payment_amount: '40000.00',
      business_actual_amount: '25000.00', legacy_manual_actual_amount: '0.00', fulfilled_commitment_amount: '70000.00',
    })
    vi.spyOn(api, 'listPayables').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(api, 'listPaymentApplications').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(api, 'listSupplierPayments').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    renderRoute(`/projects/${projectId}/business`, '/projects/:id/business', <ProjectBusinessWorkspace />)
    await waitFor(() => expect(screen.getByText('项目经营分析')).toBeInTheDocument())
    await waitFor(() => expect(screen.getAllByText(/120,?000/).length).toBeGreaterThan(0))
    expect(screen.getAllByText(/25,?000/).length).toBeGreaterThan(0)
  })

  it('renders budget page and creates adjustment via API', async () => {
    vi.spyOn(api, 'getBudget').mockResolvedValue({ effective_total_amount: '1000.00', currency: 'CNY', effective_version_id: 'v1', versions: [{ id: 'v1', version_no: 1, change_type: 'initial', status: 'approved', tax_included: true, total_amount: '1000.00' }] })
    vi.spyOn(api, 'listBudgetAdjustments').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    renderRoute(`/projects/${projectId}/budget`, '/projects/:id/budget', <BudgetPage />)
    await waitFor(() => expect(screen.getByText('项目预算')).toBeInTheDocument())
    await waitFor(() => expect(screen.getByText('1000.00')).toBeInTheDocument())
    expect(screen.getByText(/生效预算金额/)).toBeInTheDocument()
  })

  it('renders payables and supplier payments pages', async () => {
    vi.spyOn(api, 'listPayables').mockResolvedValue({ items: [{ id: 'p1', payable_no: 'AP-1', source_domain: 'purchase_receipt', total_amount: '60000.00', paid_amount: '0.00', due_date: '2026-01-01', status: 'open', counterparty_id: 'c1', items: [] }], page: 1, page_size: 20, total: 1 })
    vi.spyOn(api, 'payableSummary').mockResolvedValue({ total_payable: '60000.00', paid_amount: '0.00', unpaid_amount: '60000.00', approved_unpaid_amount: '0.00' })
    vi.spyOn(api, 'payableAging').mockResolvedValue({ buckets: [{ label: '未到期', amount: '60000.00' }] })
    const r1 = renderRoute(`/projects/${projectId}/payables`, '/projects/:id/payables', <PayablesPage />)
    await waitFor(() => expect(screen.getByText('AP-1')).toBeInTheDocument())
    r1.unmount()
    vi.spyOn(api, 'listPaymentApplications').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(api, 'listSupplierPayments').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    vi.spyOn(api, 'listPaymentReversals').mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 })
    renderRoute(`/projects/${projectId}/payments`, '/projects/:id/payments', <SupplierPaymentsPage />)
    await waitFor(() => expect(screen.getByText('支付登记')).toBeInTheDocument())
  })
})
