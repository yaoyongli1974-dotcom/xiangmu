import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { DashboardPage } from '../pages/DashboardPage'
import { getWorkbenchSummary } from '../api/workbench'
import { renderWithProviders, makeAuthValue } from './utils'
import type { WorkbenchSummary } from '../api/types'

vi.mock('../api/workbench', () => ({
  getWorkbenchSummary: vi.fn(),
}))

const summary: WorkbenchSummary = {
  total_projects: 5,
  active_projects: 2,
  completed_projects: 1,
  planned_projects: 1,
  draft_projects: 1,
  overdue_tasks: 3,
  my_open_tasks: 4,
  pending_issues: 2,
  my_open_issues: 1,
  overdue_issues: 0,
  upcoming_milestones: 1,
  upcoming_milestone_list: [
    {
      id: 'ms-1',
      name: '主体结构封顶',
      project_id: 'proj-1',
      project_name: '滨江综合体',
      target_date: '2026-12-01',
    },
  ],
  recent_projects: [
    { id: 'proj-1', code: 'PRJ-1', name: '滨江综合体', status: 'active', updated_at: '2026-11-01T00:00:00Z' },
  ],
}

describe('DashboardPage', () => {
  it('renders real statistics from the workbench summary', async () => {
    vi.mocked(getWorkbenchSummary).mockResolvedValue(summary)

    renderWithProviders(<DashboardPage />)

    expect(await screen.findByText('项目总数')).toBeInTheDocument()
    expect(screen.getByText('滨江综合体')).toBeInTheDocument()
    expect(screen.getByText('主体结构封顶')).toBeInTheDocument()
    expect(getWorkbenchSummary).toHaveBeenCalled()
  })

  it('renders an empty state when the tenant has no project data', async () => {
    vi.mocked(getWorkbenchSummary).mockResolvedValue({
      ...summary,
      total_projects: 0,
      recent_projects: [],
    })

    renderWithProviders(<DashboardPage />)

    expect(await screen.findByText('当前租户还没有项目数据')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /创建项目/ })).toBeInTheDocument()
  })

  it('shows a permission alert and skips the fetch when the user lacks workbench.read', async () => {
    vi.mocked(getWorkbenchSummary).mockResolvedValue(summary)

    renderWithProviders(<DashboardPage />, makeAuthValue({ permissions: [], hasPermission: () => false }))

    expect(await screen.findByText('缺少工作台权限')).toBeInTheDocument()
    expect(getWorkbenchSummary).not.toHaveBeenCalled()
  })
})
