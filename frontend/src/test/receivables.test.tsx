import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { ReceivablesPage } from '../pages/ReceivablesPage'
import { listContracts, listGlobalChanges } from '../api/contracts'
import { listProjects } from '../api/projects'
import type { Contract, ContractChange } from '../api/types'
import { makeAuthValue, renderWithProviders, testTenant } from './utils'

vi.mock('../api/contracts', () => ({
  listContracts: vi.fn(),
  listGlobalChanges: vi.fn(),
}))

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
}))

const projectId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const contractId = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'

const contract: Contract = {
  id: contractId,
  tenant_id: testTenant.id,
  project_id: projectId,
  contract_no: 'HT-001',
  contract_name: '弱电总包合同',
  contract_type: 'construction',
  counterparty_name: '业主单位',
  counterparty_type: null,
  signed_at: null,
  effective_at: null,
  expired_at: null,
  original_amount: '100000.00',
  current_amount: '120000.00',
  change_amount: '20000.00',
  currency: 'CNY',
  status: 'active',
  description: null,
  created_by: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  received_amount: '50000.00',
  outstanding_amount: '70000.00',
}

const change: ContractChange = {
  id: 'change-1',
  tenant_id: testTenant.id,
  contract_id: contractId,
  change_no: 'CHG-0001',
  change_type: 'amount',
  change_reason: '增加工程量',
  amount_delta: '20000.00',
  proposed_amount: '120000.00',
  status: 'submitted',
  submitted_by: null,
  submitted_at: '2026-02-01T00:00:00Z',
  reviewed_by: null,
  reviewed_at: null,
  review_comment: null,
  effective_at: null,
  created_by: null,
  created_at: '2026-02-01T00:00:00Z',
  updated_at: '2026-02-01T00:00:00Z',
}

describe('ReceivablesPage', () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [
        {
          id: projectId,
          code: 'PRJ-1',
          name: '滨江综合体',
          status: 'active',
          start_date: null,
          end_date: null,
        },
      ],
      page: 1,
      page_size: 200,
      total: 1,
    })
    vi.mocked(listContracts).mockResolvedValue({
      items: [contract],
      page: 1,
      page_size: 20,
      total: 1,
    })
    vi.mocked(listGlobalChanges).mockResolvedValue({
      items: [change],
      page: 1,
      page_size: 5,
      total: 1,
    })
  })

  it('summarises contract receivables with links to plans, receipts and pending changes', async () => {
    renderWithProviders(<ReceivablesPage />)
    expect(await screen.findByText('弱电总包合同')).toBeInTheDocument()
    expect(listContracts).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, page_size: 20 }),
    )
    expect(listGlobalChanges).toHaveBeenCalledWith({
      page: 1,
      page_size: 5,
      status: 'submitted',
    })
    expect(screen.getAllByText(/120,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/50,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/70,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getByText('滨江综合体')).toBeInTheDocument()

    const plansLink = screen.getByRole('link', { name: '付款计划' })
    expect(plansLink).toHaveAttribute('href', `/contracts/${contractId}?tab=plans`)
    const receiptsLink = screen.getByRole('link', { name: '收款记录' })
    expect(receiptsLink).toHaveAttribute('href', `/contracts/${contractId}?tab=receipts`)
    expect(await screen.findByText('增加工程量')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '审核变更' })).toHaveAttribute(
      'href',
      `/contracts/${contractId}?tab=changes`,
    )
  })

  it('shows empty states when no contracts or pending changes exist', async () => {
    vi.mocked(listContracts).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 20,
      total: 0,
    })
    vi.mocked(listGlobalChanges).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 5,
      total: 0,
    })
    renderWithProviders(<ReceivablesPage />)
    expect(await screen.findByText('暂无可查看的合同收款数据')).toBeInTheDocument()
    expect(screen.getByText('暂无待审核合同变更')).toBeInTheDocument()
  })

  it('shows permission alerts and skips fetching without payment.read or contract.read', async () => {
    const { unmount } = renderWithProviders(
      <ReceivablesPage />,
      makeAuthValue({
        permissions: ['contract.read'],
        hasPermission: (code) => code === 'contract.read',
      }),
    )
    expect(await screen.findByText('缺少收款管理权限')).toBeInTheDocument()
    expect(listContracts).not.toHaveBeenCalled()
    unmount()

    renderWithProviders(
      <ReceivablesPage />,
      makeAuthValue({
        permissions: ['payment.read'],
        hasPermission: (code) => code === 'payment.read',
      }),
    )
    expect(await screen.findByText('缺少合同查看权限')).toBeInTheDocument()
    expect(listContracts).not.toHaveBeenCalled()
  })
})
