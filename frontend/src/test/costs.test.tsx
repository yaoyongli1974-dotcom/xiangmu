import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { CostsPage } from '../pages/CostsPage'
import {
  confirmCostRecord,
  createCostCategory,
  createCostRecord,
  getProjectCostSummary,
  listCostCategories,
  listCostHistory,
  listCostRecords,
  reverseCostRecord,
  submitCostRecord,
  updateCostCategory,
  updateCostRecord,
} from '../api/cost'
import { listProjectContracts } from '../api/contracts'
import { listProjects } from '../api/projects'
import type {
  CostCategory,
  CostHistory,
  CostRecord,
  CostSummary,
  Project,
} from '../api/types'
import { makeAuthValue, renderWithProviders, testTenant } from './utils'

vi.mock('../api/cost', () => ({
  listCostCategories: vi.fn(),
  createCostCategory: vi.fn(),
  updateCostCategory: vi.fn(),
  listCostRecords: vi.fn(),
  getCostRecord: vi.fn(),
  createCostRecord: vi.fn(),
  updateCostRecord: vi.fn(),
  submitCostRecord: vi.fn(),
  confirmCostRecord: vi.fn(),
  reverseCostRecord: vi.fn(),
  listCostHistory: vi.fn(),
  getProjectCostSummary: vi.fn(),
}))

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
}))

vi.mock('../api/contracts', () => ({
  listProjectContracts: vi.fn(),
}))

const projectId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'

const project: Project = {
  id: projectId,
  code: 'PRJ-1',
  project_no: 'XE-2026-001',
  name: '滨江综合体',
  status: 'active',
  start_date: null,
  end_date: null,
}

const categories: CostCategory[] = [
  {
    id: 'cat-1',
    tenant_id: testTenant.id,
    code: 'LABOR',
    name: '人工成本',
    description: null,
    status: 'active',
    sort_no: 1,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
  {
    id: 'cat-2',
    tenant_id: testTenant.id,
    code: 'MATERIAL',
    name: '材料成本',
    description: null,
    status: 'active',
    sort_no: 2,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
]

const summary: CostSummary = {
  project_id: projectId,
  confirmed_cost: '30000.00',
  unconfirmed_cost: '5000.00',
  reversed_cost: '1000.00',
  total_registered_cost: '36000.00',
  by_category: [
    {
      category_id: 'cat-1',
      category_code: 'LABOR',
      category_name: '人工成本',
      confirmed_amount: '20000.00',
      unconfirmed_amount: '1000.00',
    },
    {
      category_id: 'cat-2',
      category_code: 'MATERIAL',
      category_name: '材料成本',
      confirmed_amount: '10000.00',
      unconfirmed_amount: '4000.00',
    },
  ],
  currency: 'CNY',
}

function makeRecord(overrides: Partial<CostRecord> = {}): CostRecord {
  return {
    id: 'record-1',
    tenant_id: testTenant.id,
    project_id: projectId,
    contract_id: null,
    cost_category_id: 'cat-1',
    cost_category_name: '人工成本',
    cost_no: 'COST-0001',
    cost_name: '现场人工费',
    amount: '1200.00',
    currency: 'CNY',
    occurred_at: '2026-02-01',
    source_type: 'manual',
    source_id: null,
    description: null,
    status: 'draft',
    recorded_by: null,
    submitted_by: null,
    submitted_at: null,
    confirmed_by: null,
    confirmed_at: null,
    reversed_by: null,
    reversed_at: null,
    reversal_reason: null,
    created_at: '2026-02-01T00:00:00Z',
    updated_at: '2026-02-01T00:00:00Z',
    ...overrides,
  }
}

const historyItem: CostHistory = {
  id: 'hist-1',
  record_id: 'record-1',
  action: 'created',
  snapshot: { status: 'draft', amount: '1200.00', currency: 'CNY' },
  actor_user_id: 'user-1',
  created_at: '2026-02-01T00:00:00Z',
}

async function selectProject() {
  fireEvent.mouseDown(screen.getByRole('combobox', { name: '选择项目' }))
  fireEvent.click(await screen.findByTitle('滨江综合体（XE-2026-001）'))
}

describe('CostsPage', () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [project],
      page: 1,
      page_size: 200,
      total: 1,
    })
    vi.mocked(listCostCategories).mockResolvedValue(categories)
    vi.mocked(listProjectContracts).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 200,
      total: 0,
    })
    vi.mocked(listCostRecords).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 20,
      total: 0,
    })
    vi.mocked(getProjectCostSummary).mockResolvedValue(summary)
    vi.mocked(listCostHistory).mockResolvedValue([historyItem])
    vi.mocked(createCostRecord).mockResolvedValue(makeRecord())
    vi.mocked(createCostCategory).mockResolvedValue(categories[0]!)
    vi.mocked(updateCostCategory).mockResolvedValue(categories[0]!)
    vi.mocked(updateCostRecord).mockResolvedValue(makeRecord())
    vi.mocked(submitCostRecord).mockResolvedValue(makeRecord({ status: 'submitted' }))
    vi.mocked(confirmCostRecord).mockResolvedValue(makeRecord({ status: 'confirmed' }))
    vi.mocked(reverseCostRecord).mockResolvedValue(makeRecord({ status: 'reversed' }))
  })

  it('loads project cost summary and category breakdown after selecting a project', async () => {
    renderWithProviders(<CostsPage />)
    expect(await screen.findByText('请选择项目查看成本记录与汇总')).toBeInTheDocument()
    await selectProject()

    expect(await screen.findByText('项目成本汇总')).toBeInTheDocument()
    expect(screen.getAllByText(/30,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/5,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/36,000\.00/).length).toBeGreaterThan(0)
    expect(screen.getAllByText('人工成本').length).toBeGreaterThan(0)
    expect(getProjectCostSummary).toHaveBeenCalledWith(projectId, {
      date_from: undefined,
      date_to: undefined,
    })
    expect(listCostRecords).toHaveBeenCalledWith(
      projectId,
      expect.objectContaining({ page: 1, page_size: 20 }),
    )
  })

  it('creates a draft cost record', async () => {
    renderWithProviders(<CostsPage />)
    await screen.findByText('请选择项目查看成本记录与汇总')
    await selectProject()
    await screen.findByText('项目成本汇总')

    fireEvent.click(screen.getByRole('button', { name: /新增成本记录/ }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.mouseDown(screen.getByLabelText('成本类别'))
    fireEvent.click(await screen.findByTitle('人工成本（LABOR）'))
    fireEvent.change(screen.getByPlaceholderText('例如：现场人工费'), {
      target: { value: '现场人工费' },
    })
    fireEvent.change(screen.getByRole('spinbutton', { name: '金额（元）' }), {
      target: { value: '1200' },
    })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(createCostRecord).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({
          cost_category_id: 'cat-1',
          cost_name: '现场人工费',
          amount: '1200.00',
          currency: 'CNY',
          source_type: 'manual',
        }),
      )
    })
  })

  it('submits a draft and confirms a submitted cost record after confirmation', async () => {
    vi.mocked(listCostRecords)
      .mockResolvedValueOnce({
        items: [makeRecord({ id: 'record-draft', status: 'draft' })],
        page: 1,
        page_size: 20,
        total: 1,
      })
      .mockResolvedValue({
        items: [makeRecord({ id: 'record-sub', cost_no: 'COST-0002', status: 'submitted' })],
        page: 1,
        page_size: 20,
        total: 1,
      })
    renderWithProviders(<CostsPage />)
    await screen.findByText('请选择项目查看成本记录与汇总')
    await selectProject()

    expect(await screen.findByText('COST-0001')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '提交' }))
    expect(await screen.findByText('提交成本记录')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认提交' }))
    await waitFor(() => expect(submitCostRecord).toHaveBeenCalledWith('record-draft'))

    expect(await screen.findByText('COST-0002')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认' }))
    expect(await screen.findByText('确认成本记录')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认入账' }))
    await waitFor(() => expect(confirmCostRecord).toHaveBeenCalledWith('record-sub'))
  })

  it('reverses a confirmed cost record with a reason and shows history', async () => {
    vi.mocked(listCostRecords).mockResolvedValue({
      items: [makeRecord({ id: 'record-confirmed', status: 'confirmed' })],
      page: 1,
      page_size: 20,
      total: 1,
    })
    renderWithProviders(<CostsPage />)
    await screen.findByText('请选择项目查看成本记录与汇总')
    await selectProject()
    expect(await screen.findByText('COST-0001')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '冲销' }))
    expect(await screen.findByText('冲销成本记录')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('例如：重复登记、票据作废'), {
      target: { value: '重复登记' },
    })
    fireEvent.click(screen.getByRole('button', { name: '确认冲销' }))
    await waitFor(() =>
      expect(reverseCostRecord).toHaveBeenCalledWith('record-confirmed', '重复登记'),
    )

    fireEvent.click(screen.getByRole('button', { name: '历史' }))
    await waitFor(() => expect(listCostHistory).toHaveBeenCalledWith('record-confirmed'))
    expect(await screen.findByText('创建')).toBeInTheDocument()
  })

  it('manages cost categories from the categories section', async () => {
    renderWithProviders(<CostsPage />)
    expect(await screen.findByText('请选择项目查看成本记录与汇总')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '成本类别' }))
    expect(await screen.findByText('材料成本')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /新增类别/ }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('例如：LABOR'), {
      target: { value: 'MACHINE' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：人工成本'), {
      target: { value: '机械成本' },
    })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() =>
      expect(createCostCategory).toHaveBeenCalledWith(
        expect.objectContaining({
          code: 'MACHINE',
          name: '机械成本',
          sort_no: 0,
        }),
      ),
    )
  })

  it('shows a permission alert and skips fetching without cost.read', async () => {
    renderWithProviders(
      <CostsPage />,
      makeAuthValue({
        permissions: [],
        hasPermission: () => false,
      }),
    )
    expect(await screen.findByText('缺少成本查看权限')).toBeInTheDocument()
    expect(listCostCategories).not.toHaveBeenCalled()
  })
})
