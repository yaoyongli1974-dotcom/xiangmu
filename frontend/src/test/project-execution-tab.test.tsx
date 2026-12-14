import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ProjectExecutionTab } from '../pages/ProjectExecutionTab'
import { renderWithProviders, makeAuthValue } from './utils'
import { createRecord, listRecords, submitRecord } from '../api/equipment'
import { listTasks } from '../api/tasks'
import { getProjectExecutionSummary } from '../api/workbench'

vi.mock('../api/equipment', () => ({
  listRecords: vi.fn(),
  createRecord: vi.fn(),
  updateRecord: vi.fn(),
  submitRecord: vi.fn(),
  confirmRecord: vi.fn(),
  rejectRecord: vi.fn(),
}))

vi.mock('../api/tasks', () => ({
  listTasks: vi.fn(),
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

const summary = {
  project_id: projectId,
  project_name: '智能化项目',
  project_status: 'active',
  tasks: {
    total: 7,
    pending: 3,
    in_progress: 2,
    submitted_for_review: 1,
    completed: 1,
    cancelled: 0,
    overdue: 2,
  },
  issues: {
    total: 4,
    awaiting_rectification: 2,
    awaiting_reinspection: 1,
    accepted: 0,
    closed: 1,
    overdue_rectification: 1,
  },
  records: { total: 9, confirmed: 4 },
  recent_records: [],
  recent_issues: [],
}

const recordPage = {
  items: [
    {
      id: 'rec-1',
      tenant_id: tenantId,
      project_id: projectId,
      point_id: null,
      equipment_id: null,
      task_id: null,
      record_code: 'SR-2026-001',
      record_date: '2026-02-01',
      construction_location: 'A 栋 3 层',
      content: '桥架安装',
      work_quantity: '10',
      quantity_unit: '米',
      personnel_summary: null,
      equipment_summary: null,
      weather: null,
      notes: null,
      record_type: 'install',
      progress: 40,
      status: 'draft',
      submitted_by_user_id: null,
      submitted_at: null,
      reviewed_by_user_id: null,
      reviewed_at: null,
      version: 1,
      recorded_by: null,
      recorded_at: '2026-02-01T00:00:00Z',
      created_at: '2026-02-01T00:00:00Z',
      updated_at: '2026-02-01T00:00:00Z',
    },
  ],
  page: 1,
  page_size: 10,
  total: 1,
}

const emptyPage = { items: [], page: 1, page_size: 10, total: 0 }

describe('ProjectExecutionTab', () => {
  it('renders real project statistics from the summary API', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listRecords).mockResolvedValue(recordPage as never)
    vi.mocked(listTasks).mockResolvedValue([] as never)

    renderWithProviders(<ProjectExecutionTab projectId={projectId} />)

    expect(await screen.findByText('逾期任务')).toBeInTheDocument()
    expect(screen.getByText('施工记录总数')).toBeInTheDocument()
    expect(await screen.findByText('SR-2026-001')).toBeInTheDocument()
    expect(screen.getByText('A 栋 3 层')).toBeInTheDocument()
  }, 20000)

  it('creates a construction record and submits it for review via asDraft flag', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listRecords).mockResolvedValue(emptyPage as never)
    vi.mocked(listTasks).mockResolvedValue([] as never)
    vi.mocked(createRecord).mockResolvedValue(recordPage.items[0] as never)

    renderWithProviders(<ProjectExecutionTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /新建施工记录/ }))
    fireEvent.change(await screen.findByPlaceholderText('如 SR-2026-001'), {
      target: { value: 'SR-2026-002' },
    })
    const dateInput = screen.getByPlaceholderText('请选择日期')
    fireEvent.mouseDown(dateInput)
    fireEvent.change(dateInput, { target: { value: '2026-02-02' } })
    fireEvent.keyDown(dateInput, { key: 'Enter', code: 'Enter' })
    fireEvent.change(screen.getByLabelText('施工内容'), {
      target: { value: '配管穿线' },
    })
    fireEvent.click(screen.getByRole('button', { name: /创建并提交/ }))

    await waitFor(() => {
      expect(createRecord).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({ record_code: 'SR-2026-002', content: '配管穿线' }),
        false,
      )
    })
  }, 20000)

  it('hides create and submit actions when the user can only read', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listRecords).mockResolvedValue(recordPage as never)
    vi.mocked(listTasks).mockResolvedValue([] as never)

    renderWithProviders(<ProjectExecutionTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) => code.endsWith('.read'),
    })

    expect(await screen.findByText('SR-2026-001')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建施工记录/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^提交$/ })).not.toBeInTheDocument()
  }, 20000)

  it('surfaces submission failures to the user', async () => {
    vi.mocked(getProjectExecutionSummary).mockResolvedValue(summary as never)
    vi.mocked(listRecords).mockResolvedValue(recordPage as never)
    vi.mocked(listTasks).mockResolvedValue([] as never)
    vi.mocked(submitRecord).mockRejectedValue(new Error('网络错误'))

    renderWithProviders(<ProjectExecutionTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /^提交$/ }))
    expect(await screen.findByText(/网络错误/)).toBeInTheDocument()
  }, 20000)
})
