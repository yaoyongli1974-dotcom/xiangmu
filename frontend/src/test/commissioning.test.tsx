import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ProjectCommissioningTab } from '../pages/ProjectCommissioningTab'
import { ApiError } from '../api/client'
import { renderWithProviders, makeAuthValue } from './utils'
import {
  decideAcceptance,
  executeCommissioningTask,
  getCommissioningHistory,
  getProjectCompliance,
  listAcceptances,
  listCommissioningTasks,
  submitAcceptance,
} from '../api/commissioning'
import { listSystems } from '../api/engineering'
import { listEquipment, listPoints } from '../api/equipment'
import { listIssues } from '../api/issues'
import { listTenantMemberships } from '../api/members'
import type * as CommissioningApi from '../api/commissioning'

vi.mock('../api/commissioning', async (importOriginal) => {
  const actual = await importOriginal<typeof CommissioningApi>()
  return {
    ...actual,
    getProjectCompliance: vi.fn(),
    listCommissioningTasks: vi.fn(),
    listAcceptances: vi.fn(),
    createCommissioningTask: vi.fn(),
    executeCommissioningTask: vi.fn(),
    cancelCommissioningTask: vi.fn(),
    retestCommissioningTask: vi.fn(),
    getCommissioningHistory: vi.fn(),
    createAcceptance: vi.fn(),
    submitAcceptance: vi.fn(),
    decideAcceptance: vi.fn(),
  }
})

vi.mock('../api/engineering', () => ({
  listSystems: vi.fn(),
  createSystem: vi.fn(),
  updateSystem: vi.fn(),
  deleteSystem: vi.fn(),
}))

vi.mock('../api/equipment', () => ({
  listEquipment: vi.fn(),
  listPoints: vi.fn(),
  listRecords: vi.fn(),
  addBinding: vi.fn(),
  removeBinding: vi.fn(),
  listBindings: vi.fn(),
  createEquipment: vi.fn(),
  createPoint: vi.fn(),
  createRecord: vi.fn(),
  updateRecord: vi.fn(),
  transitionRecord: vi.fn(),
}))

vi.mock('../api/issues', () => ({
  listIssues: vi.fn(),
  createIssue: vi.fn(),
  listIssuesPage: vi.fn(),
  assignIssue: vi.fn(),
  startRectification: vi.fn(),
  submitRectification: vi.fn(),
  listRectifications: vi.fn(),
  submitReinspection: vi.fn(),
  listReinspections: vi.fn(),
  acceptIssue: vi.fn(),
  reopenIssue: vi.fn(),
  listIssueHistory: vi.fn(),
  transitionIssue: vi.fn(),
}))

vi.mock('../api/members', () => ({
  listTenantMemberships: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'
const tenantId = '22222222-2222-4222-8222-222222222222'

const compliance = {
  project_id: projectId,
  generated_at: '2026-03-01T00:00:00Z',
  points_total: 4,
  points_tested: 3,
  points_failed: 1,
  devices_total: 0,
  devices_tested: 0,
  devices_failed: 0,
  construction_records_total: 9,
  construction_records_confirmed: 4,
  tasks_total: 5,
  tasks_completed: 3,
  task_completion_rate: 0.6,
  commissioning_tasks_total: 4,
  commissioning_tasks_passed: 3,
  commissioning_tasks_failed: 1,
  commissioning_tasks_open: 0,
  commissioning_test_pass_rate: 0.75,
  issues_total: 2,
  issues_open: 1,
  issues_closed: 1,
  issue_closure_rate: 0.5,
  acceptances_total: 0,
  acceptances_passed: 0,
  acceptance_pass_rate: null,
  systems: [],
}

const plannedTask = {
  id: 'task-1',
  tenant_id: tenantId,
  project_id: projectId,
  system_id: 'sys-1',
  point_id: 'pt-1',
  equipment_id: null,
  wbs_node_id: null,
  construction_task_id: null,
  task_code: 'CT-2026-001',
  name: '视频监控点位调试',
  description: null,
  planned_date: '2026-03-05',
  executed_by_user_id: null,
  executed_at: null,
  status: 'planned',
  result: null,
  issue_id: null,
  result_note: null,
  version: 1,
  created_at: '2026-03-01T00:00:00Z',
  updated_at: '2026-03-01T00:00:00Z',
  items: [
    {
      id: 'item-1',
      tenant_id: tenantId,
      project_id: projectId,
      task_id: 'task-1',
      seq: 1,
      name: '通电自检',
      required: true,
      result: null,
      executed_at: null,
      note: null,
    },
  ],
}

const failedTask = {
  ...plannedTask,
  id: 'task-2',
  task_code: 'CT-2026-002',
  name: '门禁控制器调试',
  status: 'failed',
  result: 'fail',
  version: 2,
  items: [],
}

const taskPage = {
  items: [plannedTask, failedTask],
  page: 1,
  page_size: 10,
  total: 2,
}

const draftAcceptance = {
  id: 'acc-1',
  tenant_id: tenantId,
  project_id: projectId,
  acceptance_code: 'AC-2026-001',
  name: '三层监控点位验收',
  system_id: 'sys-1',
  point_id: 'pt-1',
  equipment_id: null,
  wbs_node_id: null,
  scope_note: null,
  acceptance_date: '2026-03-10',
  status: 'draft',
  conclusion: null,
  reject_reason: null,
  submitted_by_user_id: null,
  submitted_at: null,
  decided_by_user_id: null,
  decided_at: null,
  version: 1,
  created_at: '2026-03-01T00:00:00Z',
  updated_at: '2026-03-01T00:00:00Z',
}

const submittedAcceptance = {
  ...draftAcceptance,
  id: 'acc-2',
  acceptance_code: 'AC-2026-002',
  status: 'submitted',
  submitted_by_user_id: '11111111-1111-4111-8111-111111111111',
  submitted_at: '2026-03-02T00:00:00Z',
  version: 2,
}

const acceptancePage = {
  items: [draftAcceptance, submittedAcceptance],
  page: 1,
  page_size: 10,
  total: 2,
}

const emptyPage = { items: [], page: 1, page_size: 10, total: 0 }

async function selectOption(combo: HTMLElement, optionTitle: string): Promise<void> {
  fireEvent.mouseDown(combo)
  fireEvent.click(await screen.findByTitle(optionTitle))
}

describe('ProjectCommissioningTab', () => {
  beforeEach(() => {
    vi.mocked(getProjectCompliance).mockResolvedValue(compliance as never)
    vi.mocked(listCommissioningTasks).mockResolvedValue(taskPage as never)
    vi.mocked(listAcceptances).mockResolvedValue(acceptancePage as never)
    vi.mocked(getCommissioningHistory).mockResolvedValue([] as never)
    vi.mocked(listIssues).mockResolvedValue([] as never)
    vi.mocked(listTenantMemberships).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 200,
      total: 0,
    } as never)
    vi.mocked(listSystems).mockResolvedValue([
      {
        id: 'sys-1',
        tenant_id: tenantId,
        project_id: projectId,
        parent_id: null,
        code: 'ELV',
        name: '弱电系统',
        category: 'subsystem',
        path: 'ELV',
        sort_no: 0,
        description: null,
        status: 'active',
        created_at: '2026-01-01T00:00:00Z',
        children: [],
      },
    ] as never)
    vi.mocked(listPoints).mockResolvedValue({
      items: [
        {
          id: 'pt-1',
          tenant_id: tenantId,
          project_id: projectId,
          system_id: 'sys-1',
          code: 'P-101',
          name: '三层摄像机点位',
          floor: '3F',
          area: null,
          room: null,
          location: null,
          status: 'tested',
          remark: null,
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
      page: 1,
      page_size: 1000,
      total: 1,
    } as never)
    vi.mocked(listEquipment).mockResolvedValue(emptyPage as never)
  })

  it('renders independent fulfilment metrics and shows — for a zero denominator', async () => {
    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />)

    // Each metric stays independent — never blended into one score.
    expect(await screen.findByText('点位测试率')).toBeInTheDocument()
    expect(screen.getByText('设备测试率')).toBeInTheDocument()
    expect(screen.getByText('调试通过率')).toBeInTheDocument()
    expect(screen.getByText('问题关闭率')).toBeInTheDocument()
    expect(screen.getByText('验收通过率')).toBeInTheDocument()
    expect(screen.getByText('施工记录确认数')).toBeInTheDocument()

    const pointCard = screen.getByText('点位测试率').closest('.ant-statistic') as HTMLElement
    expect(within(pointCard).getByText('75%')).toBeInTheDocument()
    expect(within(pointCard).getByText('3/4')).toBeInTheDocument()

    const passCard = screen.getByText('调试通过率').closest('.ant-statistic') as HTMLElement
    expect(within(passCard).getByText('75%')).toBeInTheDocument()

    const closureCard = screen.getByText('问题关闭率').closest('.ant-statistic') as HTMLElement
    expect(within(closureCard).getByText('50%')).toBeInTheDocument()

    // devices_total = 0 and acceptances_total = 0 → `—`, not 0%.
    const deviceCard = screen.getByText('设备测试率').closest('.ant-statistic') as HTMLElement
    expect(within(deviceCard).getByText('—')).toBeInTheDocument()
    expect(within(deviceCard).getByText('0/0')).toBeInTheDocument()

    const acceptanceCard = screen.getByText('验收通过率').closest('.ant-statistic') as HTMLElement
    expect(within(acceptanceCard).getByText('—')).toBeInTheDocument()

    //施工记录确认数 is a plain count, shown separately from every ratio.
    const recordCard = screen.getByText('施工记录确认数').closest('.ant-statistic') as HTMLElement
    expect(within(recordCard).getByText('4')).toBeInTheDocument()
    expect(within(recordCard).getByText('/9')).toBeInTheDocument()
  }, 20000)

  it('renders commissioning tasks with status tags', async () => {
    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />)

    expect(await screen.findByText('CT-2026-001')).toBeInTheDocument()
    expect(screen.getByText('视频监控点位调试')).toBeInTheDocument()
    expect(screen.getByText('已计划')).toBeInTheDocument()
    expect(screen.getByText('CT-2026-002')).toBeInTheDocument()
    expect(screen.getAllByText('失败').length).toBeGreaterThan(0)
    expect(await screen.findByText('AC-2026-001')).toBeInTheDocument()
    expect(screen.getByText('草稿')).toBeInTheDocument()
    expect(screen.getByText('待签署')).toBeInTheDocument()
  }, 20000)

  it('blocks a failing execution without an issue, then submits the right payload', async () => {
    vi.mocked(executeCommissioningTask).mockResolvedValue({
      ...plannedTask,
      status: 'failed',
      result: 'fail',
      version: 2,
    } as never)

    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /^执行$/ }))
    const dialog = await screen.findByRole('dialog')

    // Pick a failing check item inside the execute modal.
    const itemLabel = within(dialog).getByText('通电自检（必检）')
    const itemFormItem = itemLabel.closest('.ant-form-item') as HTMLElement
    await selectOption(within(itemFormItem).getByRole('combobox'), '失败')

    // Submitting without an issue must be stopped on the client.
    fireEvent.click(within(dialog).getByRole('button', { name: /^执行$/ }))
    expect(await within(dialog).findByText(/失败结果必须关联质量问题/)).toBeInTheDocument()
    expect(executeCommissioningTask).not.toHaveBeenCalled()

    // Supply the new-issue reference, then confirm the submission.
    fireEvent.change(await within(dialog).findByPlaceholderText('如 QI-2026-001'), {
      target: { value: 'QI-2026-001' },
    })
    fireEvent.change(within(dialog).getByPlaceholderText('如 接地电阻超标'), {
      target: { value: '接地电阻超标' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: /^执行$/ }))
    expect(await within(dialog).findByText('确认提交执行结果')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: /确认执行/ }))

    await waitFor(() => {
      expect(executeCommissioningTask).toHaveBeenCalledWith('task-1', {
        items: [{ item_id: 'item-1', result: 'fail', note: null }],
        result: null,
        result_note: null,
        issue: {
          issue_code: 'QI-2026-001',
          issue_title: '接地电阻超标',
          severity: 'medium',
        },
      })
    })
  }, 30000)

  it('lists every acceptance precondition failure after a 422 on submit', async () => {
    vi.mocked(submitAcceptance).mockRejectedValue(
      new ApiError({
        status: 422,
        code: 'acceptance_preconditions_unmet',
        message: 'Acceptance preconditions are not met',
        details: {
          failures: [
            {
              code: 'points_not_tested',
              message: '2 point(s) are not in the tested state',
              object_type: 'system',
            },
            {
              code: 'issues_open',
              message: '1 issue(s) is still open',
              object_type: 'system',
            },
          ],
        },
      }),
    )

    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /^提交$/ }))

    expect(await screen.findByText('2 point(s) are not in the tested state')).toBeInTheDocument()
    expect(screen.getByText('1 issue(s) is still open')).toBeInTheDocument()
    expect(screen.getByText(/验收前置条件未满足/)).toBeInTheDocument()
  }, 20000)

  it('explains the self-review rule when signing fails with 422', async () => {
    vi.mocked(decideAcceptance).mockRejectedValue(
      new ApiError({
        status: 422,
        code: 'acceptance_self_review_forbidden',
        message: 'The submitter cannot decide their own acceptance',
      }),
    )

    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /^签署$/ }))
    const conclusion = await screen.findByLabelText('验收结论')
    fireEvent.change(conclusion, { target: { value: '点位调试合格' } })
    fireEvent.click(screen.getByRole('button', { name: /确认签署/ }))

    expect(await screen.findByText(/提交人不能签署自己的验收/)).toBeInTheDocument()
  }, 20000)

  it('hides execution actions when commissioning.execute is missing', async () => {
    renderWithProviders(<ProjectCommissioningTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) => code !== 'commissioning.execute',
    })

    expect(await screen.findByText('CT-2026-001')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^执行$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^取消$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^复测$/ })).not.toBeInTheDocument()
    // Reading and managing tasks are still allowed without execute.
    expect(screen.getByRole('button', { name: /新建调试任务/ })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /历史/ }).length).toBeGreaterThan(0)
  }, 20000)
})
