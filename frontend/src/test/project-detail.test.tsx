import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { ProjectDetailPage } from '../pages/ProjectDetailPage'
import { AuthContext } from '../auth/AuthContext'
import { makeAuthValue, testUser, testTenant } from './utils'
import {
  addParticipant,
  createMilestone,
  getProject,
  listParticipants,
  listProjectHistory,
  listMilestones,
  transitionProject,
} from '../api/projects'
import { createIssue, listIssues } from '../api/issues'
import { createTask, listTasks } from '../api/tasks'
import { listTenantMemberships } from '../api/members'
import type { Project } from '../api/types'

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

const project: Project = {
  id: 'proj-1',
  tenant_id: testTenant.id,
  code: 'PRJ-1',
  project_no: 'XE-2026-001',
  name: '滨江综合体',
  status: 'draft',
  project_type: '弱电工程',
  engineering_category: '智能化集成',
  construction_unit: null,
  design_unit: null,
  supervision_unit: null,
  general_contractor: null,
  project_manager_id: null,
  address: null,
  contract_amount: null,
  start_date: null,
  end_date: null,
  planned_start_date: null,
  planned_end_date: null,
  actual_start_date: null,
  actual_end_date: null,
  description: null,
  creator_user_id: testUser.id,
  created_at: '2026-10-01T00:00:00Z',
  updated_at: '2026-10-01T00:00:00Z',
}

function renderDetail() {
  const auth = makeAuthValue()
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0 },
      mutations: { retry: false },
    },
  })
  const router = createMemoryRouter(
    [{ path: '/projects/:id', element: <ProjectDetailPage /> }],
    { initialEntries: ['/projects/proj-1'] },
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

describe('ProjectDetailPage', () => {
  beforeEach(() => {
    vi.mocked(getProject).mockResolvedValue(project)
    vi.mocked(listParticipants).mockResolvedValue([])
    vi.mocked(listMilestones).mockResolvedValue([])
    vi.mocked(listTasks).mockResolvedValue([])
    vi.mocked(listIssues).mockResolvedValue([])
    vi.mocked(listProjectHistory).mockResolvedValue([])
    vi.mocked(listTenantMemberships).mockResolvedValue({ items: [], page: 1, page_size: 200, total: 0, total_pages: 0 } as never)
    vi.mocked(createTask).mockResolvedValue({ id: 'task-1' } as never)
    vi.mocked(createIssue).mockResolvedValue({ id: 'iss-1' } as never)
    vi.mocked(transitionProject).mockResolvedValue({ ...project, status: 'planned' })
    vi.mocked(createMilestone).mockResolvedValue({ id: 'ms-1' } as never)
    vi.mocked(addParticipant).mockResolvedValue({ id: 'part-1' } as never)
  })

  it('renders the project overview with basic information', async () => {
    renderDetail()

    expect((await screen.findAllByText('滨江综合体')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('XE-2026-001').length).toBeGreaterThan(0)
    expect(screen.getByText('基本信息')).toBeInTheDocument()
    expect(screen.getByText('弱电工程')).toBeInTheDocument()
  }, 20000)

  it('creates a task from the task tab', async () => {
    renderDetail()

    fireEvent.click(await screen.findByRole('tab', { name: /任务/ }))
    fireEvent.click(await screen.findByRole('button', { name: /新建任务/ }))

    fireEvent.change(await screen.findByPlaceholderText('例如：综合布线施工'), {
      target: { value: '综合布线施工' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：T-001'), {
      target: { value: 'T-001' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith(
        'proj-1',
        expect.objectContaining({ code: 'T-001', name: '综合布线施工' }),
      )
    })
  }, 20000)

  it('registers an issue from the issues tab', async () => {
    renderDetail()

    fireEvent.click(await screen.findByRole('tab', { name: /问题风险/ }))
    fireEvent.click(await screen.findByRole('button', { name: /登记问题/ }))

    fireEvent.change(await screen.findByPlaceholderText('例如：现场弱电管线与图纸不符'), {
      target: { value: '管线与图纸不符' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：IS-001'), {
      target: { value: 'IS-001' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^登记$/ }))

    await waitFor(() => {
      expect(createIssue).toHaveBeenCalledWith(
        'proj-1',
        expect.objectContaining({ code: 'IS-001', title: '管线与图纸不符' }),
      )
    })
  }, 20000)

  it('transitions the project status through the domain workflow', async () => {
    renderDetail()

    fireEvent.click(await screen.findByRole('button', { name: /状态变更/ }))
    expect(await screen.findByText('项目状态变更')).toBeInTheDocument()

    fireEvent.mouseDown(screen.getByRole('combobox'))
    fireEvent.click(await screen.findByText('已计划'))
    fireEvent.click(screen.getByRole('button', { name: /确认变更/ }))

    await waitFor(() => {
      expect(transitionProject).toHaveBeenCalledWith(
        'proj-1',
        expect.objectContaining({ to_status: 'planned' }),
      )
    })
  }, 20000)
})
