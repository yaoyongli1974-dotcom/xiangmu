import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { EnterpriseWorkbenchPage } from '../pages/EnterpriseWorkbenchPage'
import { ApiError } from '../api/client'
import { getEnterpriseWorkbench } from '../api/workbench'
import { listProjects } from '../api/projects'
import type { EnterpriseWorkbench } from '../api/types'
import { makeAuthValue, renderWithProviders } from './utils'

vi.mock('../api/workbench', () => ({
  getEnterpriseWorkbench: vi.fn(),
}))

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'
const contractId = '88888888-8888-4888-8888-888888888888'

const enterpriseData: EnterpriseWorkbench = {
  overview: {
    total_projects: 3,
    active_projects: 2,
    completed_projects: 1,
    suspended_projects: 0,
    contract_original_amount: '100000.00',
    contract_change_amount: '20000.00',
    contract_current_amount: '120000.00',
    planned_receipt_amount: '90000.00',
    received_amount: '50000.00',
    outstanding_amount: '70000.00',
    confirmed_cost_amount: '30000.00',
    unconfirmed_cost_amount: '5000.00',
    registered_gross_margin: '90000.00',
    risk_count: 1,
    scope: 'tenant',
    date_from: null,
    date_to: null,
    project_id: null,
    currency: 'CNY',
    metric_note: '登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润',
  },
  projects: [
    {
      id: projectId,
      code: 'PRJ-1',
      name: '示例项目',
      status: 'active',
      project_manager_id: null,
      project_manager_name: '张经理',
      contract_original_amount: '100000.00',
      contract_change_amount: '20000.00',
      current_contract_amount: '120000.00',
      planned_receipt_amount: '90000.00',
      received_amount: '50000.00',
      outstanding_amount: '70000.00',
      confirmed_cost: '30000.00',
      unconfirmed_cost: '5000.00',
      registered_gross_margin: '90000.00',
      risk_status: 'risk',
      risk_count: 1,
      currency: 'CNY',
    },
  ],
  risks: [
    {
      risk_type: 'contract_missing',
      level: 'high',
      project_id: projectId,
      project_name: '示例项目',
      message: '在建项目尚未签订生效合同',
      contract_id: contractId,
    },
  ],
}

describe('EnterpriseWorkbenchPage', () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 200,
      total: 0,
    })
    vi.mocked(getEnterpriseWorkbench).mockResolvedValue(enterpriseData)
  })

  it('renders real API metrics with the gross margin note and links', async () => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [
        {
          id: projectId,
          code: 'PRJ-1',
          name: '示例项目',
          status: 'active',
          start_date: null,
          end_date: null,
        },
      ],
      page: 1,
      page_size: 200,
      total: 1,
    })
    renderWithProviders(<EnterpriseWorkbenchPage />)

    expect(await screen.findByText('项目经营列表')).toBeInTheDocument()
    expect(getEnterpriseWorkbench).toHaveBeenCalledWith({
      project_id: undefined,
      date_from: undefined,
      date_to: undefined,
    })
    expect(screen.getAllByText(/登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润/).length).toBeGreaterThan(0)
    expect(screen.getByText('张经理')).toBeInTheDocument()
    expect(screen.getByText('在建项目尚未签订生效合同')).toBeInTheDocument()
    expect(screen.getAllByText(/120,000\.00/).length).toBeGreaterThan(0)
    const contractLink = screen.getByRole('link', { name: '查看合同' })
    expect(contractLink).toHaveAttribute('href', `/contracts/${contractId}`)
    expect(screen.getAllByRole('link', { name: '示例项目' })[0]).toHaveAttribute(
      'href',
      `/projects/${projectId}`,
    )
  })

  it('shows loading state while the workbench request is pending', () => {
    vi.mocked(getEnterpriseWorkbench).mockImplementation(() => new Promise(() => {}))
    renderWithProviders(<EnterpriseWorkbenchPage />)
    expect(screen.getByText('正在加载经营工作台数据…')).toBeInTheDocument()
  })

  it('shows empty states when there are no projects or risks', async () => {
    vi.mocked(getEnterpriseWorkbench).mockResolvedValue({
      ...enterpriseData,
      overview: {
        ...enterpriseData.overview,
        total_projects: 0,
        active_projects: 0,
        completed_projects: 0,
        suspended_projects: 0,
        risk_count: 0,
      },
      projects: [],
      risks: [],
    })
    renderWithProviders(<EnterpriseWorkbenchPage />)
    expect(await screen.findByText('暂无项目经营数据')).toBeInTheDocument()
    expect(screen.getByText('暂无经营风险')).toBeInTheDocument()
  })

  it('shows an error state with retry when the API fails', async () => {
    vi.mocked(getEnterpriseWorkbench).mockRejectedValueOnce(new Error('boom'))
    renderWithProviders(<EnterpriseWorkbenchPage />)
    expect(await screen.findByText('经营工作台加载失败')).toBeInTheDocument()
    vi.mocked(getEnterpriseWorkbench).mockResolvedValueOnce(enterpriseData)
    fireEvent.click(screen.getByRole('button', { name: /重试/ }))
    await waitFor(() => expect(getEnterpriseWorkbench).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('项目经营列表')).toBeInTheDocument()
  })

  it('shows a permission alert and skips the fetch without business.read', async () => {
    renderWithProviders(
      <EnterpriseWorkbenchPage />,
      makeAuthValue({
        permissions: ['project.read'],
        hasPermission: (code) => code === 'project.read',
      }),
    )
    expect(await screen.findByText('缺少经营工作台权限')).toBeInTheDocument()
    expect(getEnterpriseWorkbench).not.toHaveBeenCalled()
  })

  it('shows a 403 state when the server rejects access', async () => {
    vi.mocked(getEnterpriseWorkbench).mockRejectedValue(
      new ApiError({ status: 403, code: 'forbidden', message: 'Forbidden' }),
    )
    renderWithProviders(<EnterpriseWorkbenchPage />)
    expect(await screen.findByText('无权访问经营工作台')).toBeInTheDocument()
  })
})
