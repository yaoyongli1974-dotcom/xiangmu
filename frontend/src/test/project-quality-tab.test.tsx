import { describe, expect, it, vi } from 'vitest'
import { configure, fireEvent, screen, waitFor } from '@testing-library/react'
import { ProjectQualityTab } from '../pages/ProjectQualityTab'
import { ApiError } from '../api/client'
import { renderWithProviders, makeAuthValue } from './utils'
import { assignIssue, listIssuesPage, submitReinspection } from '../api/issues'
import { listTenantMemberships } from '../api/members'
import { getProjectExecutionSummary } from '../api/workbench'

// R-02: antd Table + Form first render under parallel Vitest workers can exceed
// Testing Library's 1s default asyncUtilTimeout even though every mock resolves
// immediately. Give this file's async queries deterministic headroom instead of
// relying on the 1s default; testTimeout still caps the whole test.
configure({ asyncUtilTimeout: 10000 })

vi.mock('../api/issues', () => ({
  listIssuesPage: vi.fn(),
  createIssue: vi.fn(),
  assignIssue: vi.fn(),
  startRectification: vi.fn(),
  submitRectification: vi.fn(),
  listRectifications: vi.fn().mockResolvedValue([]),
  submitReinspection: vi.fn(),
  listReinspections: vi.fn().mockResolvedValue([]),
  acceptIssue: vi.fn(),
  reopenIssue: vi.fn(),
  listIssueHistory: vi.fn().mockResolvedValue([]),
}))

vi.mock('../api/members', () => ({
  listTenantMemberships: vi.fn(),
}))

vi.mock('../api/workbench', () => ({
  getProjectExecutionSummary: vi.fn(),
}))

vi.mock('../api/attachments', () => ({
  listAttachments: vi.fn().mockResolvedValue([]),
  createAttachment: vi.fn(),
  deleteAttachment: vi.fn(),
}))

vi.mock('../api/documents', () => ({
  uploadDocument: vi.fn(),
  downloadDocument: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'
const tenantId = '22222222-2222-4222-8222-222222222222'
const adminId = '11111111-1111-4111-8111-111111111111'

const summary = {
  project_id: projectId,
  project_name: '智能化项目',
  project_status: 'active',
  tasks: {
    total: 0,
    pending: 0,
    in_progress: 0,
    submitted_for_review: 0,
    completed: 0,
    cancelled: 0,
    overdue: 0,
  },
  issues: {
    total: 2,
    awaiting_rectification: 1,
    awaiting_reinspection: 1,
    accepted: 0,
    closed: 0,
    overdue_rectification: 0,
  },
  records: { total: 0, confirmed: 0 },
  recent_records: [],
  recent_issues: [],
}

const issue = {
  id: 'issue-1',
  tenant_id: tenantId,
  project_id: projectId,
  code: 'QI-2026-001',
  title: '桥架接地缺失',
  description: '3 层桥架接地未连接',
  kind: 'issue',
  radio: null,
  category: null,
  issue_type: 'installation',
  severity: 'high',
  status: 'open',
  location: 'A 栋 3 层',
  assignee_user_id: null,
  reported_by_user_id: null,
  task_id: null,
  construction_record_id: null,
  discovered_at: null,
  due_date: null,
  rectification_deadline: null,
  resolved_date: null,
  closed_date: null,
  acceptance_result: null,
  solution: null,
  current_rectification_id: null,
  current_reinspection_id: null,
  creator_user_id: null,
  created_at: '2026-02-01T00:00:00Z',
  updated_at: '2026-02-01T00:00:00Z',
}

const issuePage = { items: [issue], page: 1, page_size: 10, total: 1 }

const members = {
  items: [
    {
      id: 'm-1',
      tenant_id: tenantId,
      user_id: adminId,
      status: 'active',
      user: { id: adminId, email: 'admin@example.com', full_name: '测试管理员', is_active: true },
      tenant: null,
      roles: [],
    },
  ],
  page: 1,
  page_size: 200,
  total: 1,
}

describe('ProjectQualityTab', () => {
  it('renders quality issues with status and severity', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listIssuesPage).mockResolvedValue(issuePage as never)
    vi.mocked(listTenantMemberships).mockResolvedValue(members as never)

    renderWithProviders(<ProjectQualityTab projectId={projectId} />)

    expect(await screen.findByText('桥架接地缺失')).toBeInTheDocument()
    expect(screen.getByText('QI-2026-001')).toBeInTheDocument()
    expect(screen.getByText('待复检')).toBeInTheDocument()
  }, 20000)

  it('assigns a rectification owner through the API', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listIssuesPage).mockResolvedValue(issuePage as never)
    vi.mocked(listTenantMemberships).mockResolvedValue(members as never)
    vi.mocked(assignIssue).mockResolvedValue({ ...issue, status: 'assigned' } as never)

    renderWithProviders(<ProjectQualityTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /指派整改/ }))
    const assigneeSelect = await screen.findByLabelText('整改责任人')
    fireEvent.mouseDown(assigneeSelect)
    fireEvent.click(await screen.findByTitle('测试管理员'))
    fireEvent.click(screen.getByRole('button', { name: /确认指派/ }))

    await waitFor(() => {
      expect(assignIssue).toHaveBeenCalledWith(
        'issue-1',
        expect.objectContaining({ assignee_user_id: adminId }),
      )
    })
  }, 20000)

  it('hides reinspection action when user lacks the reinspect permission', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listIssuesPage).mockResolvedValue({
      ...issuePage,
      items: [{ ...issue, status: 'submitted_for_reinspection' }],
    } as never)
    vi.mocked(listTenantMemberships).mockResolvedValue(members as never)

    renderWithProviders(<ProjectQualityTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) => code.endsWith('.read'),
    })

    expect(await screen.findByText('桥架接地缺失')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^复检$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /登记质量问题/ })).not.toBeInTheDocument()
  }, 20000)

  it('reports 409 conflicts from reinspection to the user', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listIssuesPage).mockResolvedValue({
      ...issuePage,
      items: [{ ...issue, status: 'submitted_for_reinspection' }],
    } as never)
    vi.mocked(listTenantMemberships).mockResolvedValue(members as never)
    vi.mocked(submitReinspection).mockRejectedValue(
      new ApiError({ status: 409, code: 'issue_status_conflict', message: '质量问题状态已变更' }),
    )

    renderWithProviders(<ProjectQualityTab projectId={projectId} />)

    // Wait for the mocked issue query to resolve and the row to render before
    // interacting; the reinspection button only exists for that row/status.
    await waitFor(() => expect(listIssuesPage).toHaveBeenCalled())
    expect(await screen.findByText('桥架接地缺失')).toBeInTheDocument()
    const reinspectButton = await screen.findByRole('button', { name: /^复检$/ })
    fireEvent.click(reinspectButton)
    fireEvent.click(await screen.findByRole('button', { name: /提交复检结果/ }))

    expect(await screen.findByText(/质量问题状态已变更/)).toBeInTheDocument()
    expect(submitReinspection).toHaveBeenCalledWith('issue-1', expect.objectContaining({ result: 'passed' }))
  }, 30000)
})
