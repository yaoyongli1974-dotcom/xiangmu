import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { ContractDetailPage } from '../pages/ContractDetailPage'
import { ContractsPage } from '../pages/ContractsPage'
import { ApiError } from '../api/client'
import {
  createContract,
  getContract,
  getPaymentSummary,
  listContractChanges,
  listContractVersions,
  listContracts,
  listPaymentPlans,
  listProjectContracts,
  listReceipts,
  registerReceipt,
  reverseReceipt,
  reviewContract,
  reviewContractChange,
  submitContract,
  updateContract,
} from '../api/contracts'
import { listProjects } from '../api/projects'
import type {
  Contract,
  ContractChange,
  ContractPaymentSummary,
  ContractVersion,
  PaymentPlan,
  PaymentReceipt,
  Project,
} from '../api/types'
import { AuthContext } from '../auth/AuthContext'
import { makeAuthValue, renderWithProviders, testTenant } from './utils'

vi.mock('../api/contracts', () => ({
  listContracts: vi.fn(),
  getContract: vi.fn(),
  updateContract: vi.fn(),
  submitContract: vi.fn(),
  reviewContract: vi.fn(),
  listContractVersions: vi.fn(),
  listProjectContracts: vi.fn(),
  createContract: vi.fn(),
  listContractChanges: vi.fn(),
  listGlobalChanges: vi.fn(),
  createContractChange: vi.fn(),
  updateContractChange: vi.fn(),
  submitContractChange: vi.fn(),
  reviewContractChange: vi.fn(),
  listPaymentPlans: vi.fn(),
  createPaymentPlan: vi.fn(),
  updatePaymentPlan: vi.fn(),
  cancelPaymentPlan: vi.fn(),
  listReceipts: vi.fn(),
  registerReceipt: vi.fn(),
  reverseReceipt: vi.fn(),
  getPaymentSummary: vi.fn(),
}))

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
}))

const projectId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const contractId = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'
const receiptId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd'

const project: Project = {
  id: projectId,
  code: 'PRJ-1',
  project_no: 'XE-2026-001',
  name: '滨江综合体',
  status: 'active',
  start_date: null,
  end_date: null,
}

const contract: Contract = {
  id: contractId,
  tenant_id: testTenant.id,
  project_id: projectId,
  contract_no: 'HT-001',
  contract_name: '弱电总包合同',
  contract_type: 'construction',
  counterparty_name: '业主单位',
  counterparty_type: null,
  signed_at: '2026-01-10',
  effective_at: '2026-01-15',
  expired_at: null,
  original_amount: '100000.00',
  current_amount: '100000.00',
  change_amount: '0.00',
  currency: 'CNY',
  status: 'draft',
  description: null,
  created_by: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  received_amount: '0.00',
  outstanding_amount: '100000.00',
}

const paymentSummary: ContractPaymentSummary = {
  contract_id: contractId,
  current_amount: '100000.00',
  planned_amount: '90000.00',
  received_amount: '0.00',
  outstanding_amount: '100000.00',
  currency: 'CNY',
}

const submittedChange: ContractChange = {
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

const plan: PaymentPlan = {
  id: 'plan-1',
  tenant_id: testTenant.id,
  contract_id: contractId,
  plan_no: 'PLAN-0001',
  installment_name: '首付款',
  planned_amount: '60000.00',
  planned_date: '2027-01-15',
  condition_description: null,
  status: 'pending',
  received_amount: '0.00',
  remaining_amount: '60000.00',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const receipt: PaymentReceipt = {
  id: receiptId,
  tenant_id: testTenant.id,
  contract_id: contractId,
  payment_plan_id: null,
  receipt_no: 'SK-001',
  received_amount: '10000.00',
  received_at: '2026-02-10',
  payment_method: 'transfer',
  reference_no: null,
  description: null,
  status: 'active',
  reversed_at: null,
  reversed_by: null,
  reversal_reason: null,
  recorded_by: null,
  created_at: '2026-02-10T00:00:00Z',
}

const version: ContractVersion = {
  id: 'version-1',
  contract_id: contractId,
  version_no: 1,
  change_summary: 'contract activated',
  snapshot: {
    original_amount: '100000.00',
    current_amount: '100000.00',
    status: 'active',
  },
  created_by: null,
  created_at: '2026-01-02T00:00:00Z',
}

function renderContractDetail(auth = makeAuthValue()) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
  const router = createMemoryRouter(
    [{ path: '/contracts/:id', element: <ContractDetailPage /> }],
    { initialEntries: [`/contracts/${contractId}`] },
  )
  return render(
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
      <AntdApp>
        <QueryClientProvider client={queryClient}>
          <AuthContext.Provider value={auth}>
            <RouterProvider router={router} />
          </AuthContext.Provider>
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>,
  )
}

describe('ContractsPage', () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [project],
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
    vi.mocked(createContract).mockResolvedValue(contract)
  })

  it('lists contracts from the API and creates a contract through the modal', async () => {
    renderWithProviders(<ContractsPage />)
    expect(await screen.findByText('弱电总包合同')).toBeInTheDocument()
    expect(listContracts).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, page_size: 20 }),
    )

    fireEvent.click(screen.getByRole('button', { name: /新建合同/ }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()

    fireEvent.mouseDown(screen.getByRole('combobox', { name: '所属项目' }))
    fireEvent.click(await screen.findByTitle('滨江综合体（XE-2026-001）'))
    fireEvent.change(screen.getByPlaceholderText('例如：HT-2026-001'), {
      target: { value: 'HT-002' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：弱电总包合同'), {
      target: { value: '智能化分包合同' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：业主单位'), {
      target: { value: '分包单位' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：100000.00'), {
      target: { value: '120000' },
    })
    fireEvent.click(screen.getByRole('button', { name: '创建合同' }))

    await waitFor(() => {
      expect(createContract).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({
          contract_no: 'HT-002',
          contract_name: '智能化分包合同',
          counterparty_name: '分包单位',
          contract_type: 'construction',
          original_amount: '120000.00',
          currency: 'CNY',
        }),
      )
    })
  })
})

describe('ContractDetailPage', () => {
  beforeEach(() => {
    vi.mocked(getContract).mockResolvedValue(contract)
    vi.mocked(getPaymentSummary).mockResolvedValue(paymentSummary)
    vi.mocked(listContractVersions).mockResolvedValue([version])
    vi.mocked(listContractChanges).mockResolvedValue([])
    vi.mocked(listPaymentPlans).mockResolvedValue([plan])
    vi.mocked(listReceipts).mockResolvedValue([])
    vi.mocked(listProjectContracts).mockResolvedValue({
      items: [contract],
      page: 1,
      page_size: 200,
      total: 1,
    })
    vi.mocked(submitContract).mockResolvedValue({ ...contract, status: 'submitted' })
    vi.mocked(reviewContract).mockResolvedValue({ ...contract, status: 'active' })
    vi.mocked(updateContract).mockResolvedValue(contract)
    vi.mocked(reviewContractChange).mockResolvedValue({
      ...submittedChange,
      status: 'approved',
    })
    vi.mocked(registerReceipt).mockResolvedValue({ ...receipt, receipt_no: 'SK-NEW' })
    vi.mocked(reverseReceipt).mockResolvedValue({ ...receipt, status: 'reversed' })
  })

  it('renders detail, amounts and payment summary, and submits a draft contract after confirmation', async () => {
    renderContractDetail()
    expect(await screen.findByText('收付款汇总')).toBeInTheDocument()
    expect(screen.getAllByText(/100,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/90,000\.00/).length).toBeGreaterThan(0)
    expect(getPaymentSummary).toHaveBeenCalledWith(contractId)

    fireEvent.click(screen.getByRole('button', { name: '提交审核' }))
    expect(await screen.findByText('提交合同审核')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认提交' }))

    await waitFor(() => expect(submitContract).toHaveBeenCalledWith(contractId))
  })

  it('reviews a submitted contract with a comment', async () => {
    vi.mocked(getContract).mockResolvedValue({ ...contract, status: 'submitted' })
    renderContractDetail()
    expect(await screen.findByRole('tab', { name: '合同信息' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '审核通过' }))
    expect(await screen.findByText('审核合同「弱电总包合同」')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('填写审核意见'), {
      target: { value: '同意签订' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认通过' }))

    await waitFor(() =>
      expect(reviewContract).toHaveBeenCalledWith(contractId, {
        approve: true,
        comment: '同意签订',
      }),
    )
  })

  it('approves a submitted contract change from the changes tab', async () => {
    vi.mocked(getContract).mockResolvedValue({ ...contract, status: 'active' })
    vi.mocked(listContractChanges).mockResolvedValue([submittedChange])
    renderContractDetail()
    expect(await screen.findByRole('tab', { name: '合同信息' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /合同变更/ }))
    expect(await screen.findByText('CHG-0001')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: '审核通过' })[0]!)
    expect(await screen.findByText('审核合同变更「CHG-0001」')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('填写审核意见'), {
      target: { value: '确认变更' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认通过' }))

    await waitFor(() =>
      expect(reviewContractChange).toHaveBeenCalledWith('change-1', {
        approve: true,
        comment: '确认变更',
      }),
    )
  })

  it('registers a receipt with an idempotency key and reverses it with a reason', async () => {
    vi.mocked(getContract).mockResolvedValue({ ...contract, status: 'active' })
    vi.mocked(listReceipts).mockResolvedValue([receipt])
    renderContractDetail()
    expect(await screen.findByRole('tab', { name: '合同信息' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /收款记录/ }))
    expect(await screen.findByText('SK-001')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /登记收款/ }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('例如：SK-0001'), {
      target: { value: 'SK-NEW' },
    })
    fireEvent.change(screen.getByLabelText('收款金额（元）'), {
      target: { value: '100' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认登记' }))

    await waitFor(() => {
      expect(registerReceipt).toHaveBeenCalledWith(
        contractId,
        expect.objectContaining({
          receipt_no: 'SK-NEW',
          received_amount: '100.00',
          payment_method: 'transfer',
        }),
        expect.any(String),
      )
    })
    const key = vi.mocked(registerReceipt).mock.calls[0]?.[2]
    expect(key && key.length > 0).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: '冲销' }))
    expect(await screen.findByText('冲销收款记录')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('例如：银行退回、重复登记'), {
      target: { value: '银行退回' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认冲销' }))

    await waitFor(() => expect(reverseReceipt).toHaveBeenCalledWith(receiptId, '银行退回'))
  })

  it('shows a dedicated conflict alert for 409 idempotency_key_conflict and retries with a new key', async () => {
    vi.mocked(getContract).mockResolvedValue({ ...contract, status: 'active' })
    vi.mocked(listReceipts).mockResolvedValue([receipt])
    vi.mocked(registerReceipt).mockRejectedValueOnce(
      new ApiError({
        status: 409,
        code: 'idempotency_key_conflict',
        message: 'Idempotency key already used with a different payload',
        details: {
          reason: 'request_fingerprint_mismatch',
          mismatched_fields: ['received_amount', 'receipt_no'],
          stored_status: 'active',
        },
      }),
    )
    renderContractDetail()
    expect(await screen.findByRole('tab', { name: '合同信息' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /收款记录/ }))
    expect(await screen.findByText('SK-001')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /登记收款/ }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('例如：SK-0001'), {
      target: { value: 'SK-CONFLICT' },
    })
    fireEvent.change(screen.getByLabelText('收款金额（元）'), {
      target: { value: '50' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认登记' }))

    expect(
      await screen.findByText('幂等键冲突：该幂等键已用于不同的收款内容'),
    ).toBeInTheDocument()
    expect(screen.getByText(/不一致字段：收款金额、收据编号/)).toBeInTheDocument()
    expect(screen.getByText(/原收款记录未被修改/)).toBeInTheDocument()
    // The form keeps the user's values so they can confirm and resubmit.
    expect(screen.getByPlaceholderText('例如：SK-0001')).toHaveValue('SK-CONFLICT')

    vi.mocked(registerReceipt).mockResolvedValueOnce({ ...receipt, receipt_no: 'SK-CONFLICT' })
    fireEvent.click(screen.getByRole('button', { name: '确认登记' }))
    await waitFor(() => expect(registerReceipt).toHaveBeenCalledTimes(2))
    const firstKey = vi.mocked(registerReceipt).mock.calls[0]?.[2]
    const secondKey = vi.mocked(registerReceipt).mock.calls[1]?.[2]
    expect(firstKey && firstKey.length > 0).toBe(true)
    expect(secondKey && secondKey.length > 0).toBe(true)
    expect(secondKey).not.toBe(firstKey)
  })

  it('shows 404 state when the contract is not found', async () => {
    vi.mocked(getContract).mockRejectedValue(
      new ApiError({ status: 404, code: 'not_found', message: 'Contract not found' }),
    )
    renderContractDetail()
    expect(await screen.findByText('合同不存在')).toBeInTheDocument()
  })

  it('shows a permission alert and skips fetching without contract.read', async () => {
    const auth = makeAuthValue({
      permissions: [],
      hasPermission: () => false,
    })
    renderContractDetail(auth)
    expect(await screen.findByText('缺少合同查看权限')).toBeInTheDocument()
    expect(getContract).not.toHaveBeenCalled()
  })
})
