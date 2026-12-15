import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { ProjectWorkbenchTab } from '../pages/ProjectWorkbenchTab'
import { renderWithProviders } from './utils'
import { getProjectExecutionWorkbench } from '../api/workbench'

vi.mock('../api/workbench', () => ({
  getProjectExecutionWorkbench: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'

const payload = {
  project: {
    id: projectId,
    code: 'PRJ-1',
    name: '智能化项目',
    status: 'active',
    planned_start: '2026-01-01',
    planned_end: '2026-12-31',
    actual_start: '2026-01-02',
    actual_end: null,
    delay_days: 3,
  },
  wbs: { active_nodes: 5, tasks_without_wbs: 2 },
  tasks: {
    total: 8,
    completed: 3,
    in_progress: 2,
    blocked: 1,
    submitted_for_review: 1,
    overdue: 1,
    completion_rate: 37.5,
  },
  quantities: {
    total: 4,
    approved_quantity: '100.0000',
    completed_quantity: '60.0000',
    completion_rate: 60,
    pending_entries: 1,
    planned_over_approved: false,
  },
  records: { pending: 2, confirmed: 5 },
  issues: { awaiting_rectification: 1, awaiting_reinspection: 2, overdue: 1 },
  my_todos: {
    open_tasks: [{ id: 't1', code: 'T-1', name: '桥架敷设', status: 'in_progress', due_date: '2026-12-01' }],
    pending_quantity_entries: [{ id: 'e1', entry_no: 'QP-1', quantity: '10.0000', submitted_at: '2026-12-10T00:00:00Z' }],
  },
  risks: {
    overdue_tasks: [{ id: 't1', code: 'T-1', name: '桥架敷设', due_date: '2026-12-01' }],
    overdue_issues: 1,
    planned_over_approved: false,
  },
}

describe('ProjectWorkbenchTab', () => {
  it('renders server-aggregated workbench metrics', async () => {
    vi.mocked(getProjectExecutionWorkbench).mockResolvedValue(payload as never)
    renderWithProviders(<ProjectWorkbenchTab projectId={projectId} />)
    await waitFor(() => expect(screen.getByText('任务完成率')).toBeTruthy())
    expect(screen.getByText('37.5%')).toBeTruthy()
    expect(screen.getByText('工程量完成率')).toBeTruthy()
    expect(screen.getByText('60.0%')).toBeTruthy()
    expect(screen.getByText('3 天')).toBeTruthy()
    expect(screen.getByText(/逾期任务 1 项/)).toBeTruthy()
    expect(screen.getByText(/质量问题逾期 1 项/)).toBeTruthy()
    expect(screen.getByText('QP-1')).toBeTruthy()
  })

  it('shows error state with retry and empty risk when no risks', async () => {
    vi.mocked(getProjectExecutionWorkbench).mockRejectedValueOnce(new Error('boom'))
    renderWithProviders(<ProjectWorkbenchTab projectId={projectId} />)
    await waitFor(() => expect(screen.getByText('加载失败')).toBeTruthy())
  })

  it('shows empty todos and no-risk state', async () => {
    vi.mocked(getProjectExecutionWorkbench).mockResolvedValue({
      ...payload,
      my_todos: { open_tasks: [], pending_quantity_entries: [] },
      risks: { overdue_tasks: [], overdue_issues: 0, planned_over_approved: false },
    } as never)
    renderWithProviders(<ProjectWorkbenchTab projectId={projectId} />)
    await waitFor(() => expect(screen.getByText('暂无风险提示')).toBeTruthy())
    expect(screen.getByText('没有待办任务')).toBeTruthy()
    expect(screen.getByText('没有待确认工程量申报')).toBeTruthy()
  })
})
