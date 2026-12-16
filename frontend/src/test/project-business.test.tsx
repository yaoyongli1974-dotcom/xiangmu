import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { ProjectDetailPage } from '../pages/ProjectDetailPage'
import {
  addParticipant,
  createMilestone,
  getProject,
  listMilestones,
  listParticipants,
  listProjectHistory,
  transitionProject,
  updateMilestone,
} from '../api/projects'
import { createIssue, listIssues, transitionIssue } from '../api/issues'
import { createTask, listTasks, transitionTask } from '../api/tasks'
import { listTenantMemberships } from '../api/members'
import { getProjectBusiness } from '../api/workbench'
import { listProjectContracts } from '../api/contracts'
import type { Contract, Project, ProjectBusiness } from '../api/types'
import { AuthContext } from '../auth/AuthContext'
import { makeAuthValue, testTenant } from './utils'

vi.mock('../api/projects', () => ({
  addParticipant: vi.fn(),
  getProject: vi.fn(),
  listParticipants: vi.fn(),
  listProjectHistory: vi.fn(),
  listMilestones: vi.fn(),
  removeParticipant: vi.fn(),
  transitionProject: vi.fn(),
  createMilestone: vi.fn(),
  updateMilestone: vi.fn(),
}))

vi.mock('../api/issues', () => ({
  createIssue: vi.fn(),
  listIssues: vi.fn(),
  transitionIssue: vi.fn(),
}))

vi.mock('../api/tasks', () => ({
  createTask: vi.fn(),
  listTasks: vi.fn(),
  transitionTask: vi.fn(),
}))

vi.mock('../api/members', () => ({
  listTenantMemberships: vi.fn(),
}))

vi.mock('../api/workbench', () => ({
  getProjectBusiness: vi.fn(),
}))

vi.mock('../api/contracts', () => ({
  listProjectContracts: vi.fn(),
}))

const projectId = 'proj-1'

const project: Project = {
  id: projectId,
  tenant_id: testTenant.id,
  code: 'PRJ-1',
  project_no: 'XE-2026-001',
  name: '滨江综合体',
  status: 'active',
  start_date: null,
  end_date: null,
}

const business: ProjectBusiness = {
  project_id: projectId,
  project_name: '滨江综合体',
  current_contract_amount: '120000.00',
  contract_change_amount: '20000.00',
  planned_receipt_amount: '90000.00',
  received_amount: '50000.00',
  outstanding_amount: '70000.00',
  confirmed_cost: '30000.00',
  unconfirmed_cost: '5000.00',
  registered_gross_margin: '90000.00',
  risk_count: 1,
  currency: 'CNY',
  metric_note: '登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润',
}

const contract: Contract = {
  id: 'contract-1',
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

function renderDetail() {
  const auth = makeAuthValue()
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
  const router = createMemoryRouter(
    [{ path: '/projects/:id', element: <ProjectDetailPage /> }],
    { initialEntries: [`/projects/${projectId}`] },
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

describe('ProjectDetailPage business tab', () => {
  beforeEach(() => {
    vi.mocked(getProject).mockResolvedValue(project)
    vi.mocked(listParticipants).mockResolvedValue([])
    vi.mocked(listMilestones).mockResolvedValue([])
    vi.mocked(listTasks).mockResolvedValue([])
    vi.mocked(listIssues).mockResolvedValue([])
    vi.mocked(listProjectHistory).mockResolvedValue([])
    vi.mocked(listTenantMemberships).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 200,
      total: 0,
      total_pages: 0,
    } as never)
    vi.mocked(getProjectBusiness).mockResolvedValue(business)
    vi.mocked(listProjectContracts).mockResolvedValue({
      items: [contract],
      page: 1,
      page_size: 100,
      total: 1,
    })
    vi.mocked(addParticipant).mockResolvedValue({ id: 'part-1' } as never)
    vi.mocked(createMilestone).mockResolvedValue({ id: 'ms-1' } as never)
    vi.mocked(updateMilestone).mockResolvedValue({ id: 'ms-1' } as never)
    vi.mocked(transitionProject).mockResolvedValue(project)
    vi.mocked(createIssue).mockResolvedValue({ id: 'iss-1' } as never)
    vi.mocked(transitionIssue).mockResolvedValue({ id: 'iss-1' } as never)
    vi.mocked(createTask).mockResolvedValue({ id: 'task-1' } as never)
    vi.mocked(transitionTask).mockResolvedValue({ id: 'task-1' } as never)
  })

  it('shows project business summary and contracts with links on the 经营信息 tab', async () => {
    renderDetail()
    expect((await screen.findAllByText('滨江综合体')).length).toBeGreaterThan(0)
    expect(screen.getByText('基本信息')).toBeInTheDocument()
    expect(getProjectBusiness).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('tab', { name: '经营信息' }))
    expect(await screen.findByText('项目经营汇总')).toBeInTheDocument()
    await waitFor(() => expect(getProjectBusiness).toHaveBeenCalledWith(projectId))
    expect(listProjectContracts).toHaveBeenCalledWith(
      projectId,
      expect.objectContaining({ page: 1, page_size: 100 }),
    )
    expect(
      screen.getAllByText(/登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润/)
        .length,
    ).toBeGreaterThan(0)
    expect(await screen.findByText('弱电总包合同')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '弱电总包合同' })).toHaveAttribute(
      'href',
      '/contracts/contract-1',
    )
    expect(screen.getByRole('link', { name: /新建合同/ })).toHaveAttribute(
      'href',
      `/contracts?project_id=${projectId}&create=1`,
    )
  })
})
