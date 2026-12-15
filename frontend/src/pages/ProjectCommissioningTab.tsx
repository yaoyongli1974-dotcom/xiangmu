import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Col,
  DatePicker,
  Drawer,
  Form,
  Input,
  Modal,
  Radio,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Timeline,
  Typography,
} from 'antd'
import type { Dayjs } from 'dayjs'
import { PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  acceptanceFailureMessages,
  cancelCommissioningTask,
  createAcceptance,
  createCommissioningTask,
  decideAcceptance,
  executeCommissioningTask,
  getCommissioningHistory,
  getProjectCompliance,
  listAcceptances,
  listCommissioningTasks,
  retestCommissioningTask,
  submitAcceptance,
} from '../api/commissioning'
import type {
  Acceptance,
  CommissioningHistoryEntry,
  CommissioningItemResult,
  CommissioningTask,
} from '../api/commissioning'
import { listSystems } from '../api/engineering'
import { listEquipment, listPoints } from '../api/equipment'
import { listIssues } from '../api/issues'
import { listTenantMemberships } from '../api/members'
import type { UUID } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { formatDate, formatDateTime } from '../utils/format'

// ---- labels ---------------------------------------------------------------

const TASK_STATUS_META: Record<string, { label: string; color: string }> = {
  planned: { label: '已计划', color: 'default' },
  executed: { label: '已执行', color: 'blue' },
  passed: { label: '通过', color: 'green' },
  failed: { label: '失败', color: 'red' },
  blocked: { label: '受阻', color: 'orange' },
  cancelled: { label: '已取消', color: 'default' },
}

function taskStatusMeta(status: string): { label: string; color: string } {
  return TASK_STATUS_META[status] ?? { label: status || '未知', color: 'default' }
}

const RESULT_LABEL: Record<string, string> = {
  pass: '通过',
  fail: '失败',
  blocked: '受阻',
  not_applicable: '不适用',
}

function resultLabel(result: string | null | undefined): string {
  if (!result) return '—'
  return RESULT_LABEL[result] ?? result
}

const ACCEPTANCE_STATUS_META: Record<string, { label: string; color: string }> = {
  draft: { label: '草稿', color: 'default' },
  submitted: { label: '待签署', color: 'gold' },
  accepted: { label: '已验收', color: 'green' },
  rejected: { label: '已驳回', color: 'red' },
}

function acceptanceStatusMeta(status: string): { label: string; color: string } {
  return ACCEPTANCE_STATUS_META[status] ?? { label: status || '未知', color: 'default' }
}

const ITEM_RESULT_OPTIONS = [
  { value: 'pass', label: '通过' },
  { value: 'fail', label: '失败' },
  { value: 'blocked', label: '受阻' },
  { value: 'not_applicable', label: '不适用' },
]

const TASK_RESULT_OPTIONS = [
  { value: 'pass', label: '通过' },
  { value: 'fail', label: '失败' },
  { value: 'blocked', label: '受阻' },
]

const TASK_STATUS_OPTIONS = [
  { value: 'planned', label: '已计划' },
  { value: 'executed', label: '已执行' },
  { value: 'passed', label: '通过' },
  { value: 'failed', label: '失败' },
  { value: 'blocked', label: '受阻' },
  { value: 'cancelled', label: '已取消' },
]

const ACCEPTANCE_STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'submitted', label: '待签署' },
  { value: 'accepted', label: '已验收' },
  { value: 'rejected', label: '已驳回' },
]

const SEVERITY_OPTIONS = [
  { value: 'critical', label: '致命' },
  { value: 'high', label: '高' },
  { value: 'medium', label: '中' },
  { value: 'low', label: '低' },
]

/**
 * Backend error codes that deserve an understandable Chinese hint instead of
 * the raw server sentence. The original message is kept for diagnostics.
 */
const COMMISSIONING_ERROR_HINTS: Record<string, string> = {
  commissioning_invalid_transition: '当前状态不允许该操作',
  commissioning_required_item_missing: '必检项尚未给出检查结果',
  commissioning_duplicate_item: '检查项结果重复提交',
  commissioning_item_mismatch: '检查项不属于该调试任务',
  commissioning_failure_requires_issue: '失败结果必须关联质量问题（新建问题或选择已有问题）',
  commissioning_object_mismatch: '调试对象与所属项目不一致',
  commissioning_no_applicable_item: '所有检查项均为「不适用」，无法得出结论',
  commissioning_result_mismatch: '顶层结果与检查项结果不一致',
  acceptance_preconditions_unmet: '验收前置条件未满足',
  acceptance_self_review_forbidden: '提交人不能签署自己的验收',
  acceptance_status_conflict: '验收状态已变更，请刷新后重试',
  acceptance_version_conflict: '数据已被他人更新，请刷新后重试',
  permission_denied: '没有执行该操作的权限',
  reinspection_self_forbidden: '复检人不能复检自己提交的内容',
}

function commissioningErrorMessage(error: unknown, fallback: string): string {
  const base = errorMessage(error, fallback)
  const code = isApiError(error) ? error.code : ''
  const hint = COMMISSIONING_ERROR_HINTS[code]
  if (!hint || base.includes(hint)) return base
  return `${hint}（${base}）`
}

/** Ratio → percent text; a zero denominator (or null rate) is `—`. */
function rateText(denominator: number, rate?: number | null): string {
  if (denominator === 0 || rate == null) return '—'
  const percent = Number((rate * 100).toFixed(1))
  return `${percent}%`
}

function ratio(numerator: number, denominator: number): number | null {
  return denominator === 0 ? null : numerator / denominator
}

// ---- form value shapes -----------------------------------------------------

interface CreateTaskValues {
  task_code: string
  name: string
  description?: string
  system_id?: UUID
  point_id?: UUID
  equipment_id?: UUID
  planned_date?: Dayjs
  items: Array<{ name: string; required?: boolean; note?: string }>
}

interface ExecuteValues {
  item_results: Array<{ result?: CommissioningItemResult; note?: string }>
  result?: CommissioningItemResult
  result_note?: string
  issue_mode?: 'new' | 'existing'
  issue_id?: UUID
  issue_code?: string
  issue_title?: string
  issue_severity?: string
}

interface CancelValues {
  reason: string
}

interface RetestValues {
  task_code: string
  name?: string
  reason: string
}

interface CreateAcceptanceValues {
  acceptance_code: string
  name: string
  object_type: 'system' | 'point' | 'equipment'
  object_id?: UUID
  scope_note?: string
  acceptance_date?: Dayjs
}

interface SignValues {
  decision: 'accepted' | 'rejected'
  conclusion?: string
  reject_reason?: string
}

interface SubmitFailure {
  text: string
  failures: string[]
}

// ---- tab -------------------------------------------------------------------

export function ProjectCommissioningTab({ projectId }: { projectId: UUID }) {
  const { message } = App.useApp()
  const { hasPermission, tenant } = useAuth()
  const queryClient = useQueryClient()

  const canRead = hasPermission('commissioning.read')
  const canExecute = hasPermission('commissioning.execute')
  const canManageTasks = hasPermission('commissioning.manage')
  const canManageAcceptance = hasPermission('acceptance.manage')

  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [statusFilter, setStatusFilter] = useState<string | undefined>()
  const [accPage, setAccPage] = useState(1)
  const [accPageSize, setAccPageSize] = useState(10)
  const [accStatusFilter, setAccStatusFilter] = useState<string | undefined>()

  const [executing, setExecuting] = useState<CommissioningTask | null>(null)
  const [cancelling, setCancelling] = useState<CommissioningTask | null>(null)
  const [retesting, setRetesting] = useState<CommissioningTask | null>(null)
  const [creating, setCreating] = useState(false)
  const [historyTask, setHistoryTask] = useState<CommissioningTask | null>(null)
  const [creatingAcceptance, setCreatingAcceptance] = useState(false)
  const [signing, setSigning] = useState<Acceptance | null>(null)
  const [submitError, setSubmitError] = useState<SubmitFailure | null>(null)
  const [signError, setSignError] = useState<string | null>(null)

  const [createForm] = Form.useForm<CreateTaskValues>()
  const [cancelForm] = Form.useForm<CancelValues>()
  const [retestForm] = Form.useForm<RetestValues>()
  const [acceptanceForm] = Form.useForm<CreateAcceptanceValues>()
  const [signForm] = Form.useForm<SignValues>()

  const complianceQuery = useQuery({
    queryKey: ['project-compliance', projectId],
    queryFn: () => getProjectCompliance(projectId),
    enabled: canRead,
  })

  const tasksQuery = useQuery({
    queryKey: ['commissioning-tasks', projectId, page, pageSize, statusFilter],
    queryFn: () =>
      listCommissioningTasks(projectId, { page, page_size: pageSize, status: statusFilter }),
    enabled: canRead,
  })

  const acceptancesQuery = useQuery({
    queryKey: ['project-acceptances', projectId, accPage, accPageSize, accStatusFilter],
    queryFn: () =>
      listAcceptances(projectId, { page: accPage, page_size: accPageSize, status: accStatusFilter }),
    enabled: canRead,
  })

  const systemsQuery = useQuery({
    queryKey: ['project-systems', projectId],
    queryFn: () => listSystems(projectId),
    enabled: canRead,
  })

  const pointsQuery = useQuery({
    queryKey: ['project-points', projectId],
    queryFn: () => listPoints(projectId, { page: 1, page_size: 1000 }),
    enabled: canRead,
  })

  const equipmentQuery = useQuery({
    queryKey: ['project-equipment', projectId],
    queryFn: () => listEquipment(projectId, { page: 1, page_size: 1000 }),
    enabled: canRead,
  })

  const membersQuery = useQuery({
    queryKey: ['tenant-memberships', tenant?.id],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id) && historyTask !== null,
  })

  const historyQuery = useQuery({
    queryKey: ['commissioning-history', historyTask?.id],
    queryFn: () => getCommissioningHistory(historyTask!.id),
    enabled: historyTask !== null,
  })

  const systemLabels = useMemo(() => {
    const map = new Map<string, string>()
    for (const system of systemsQuery.data ?? []) {
      map.set(system.id, `${system.code} ${system.name}`)
    }
    return map
  }, [systemsQuery.data])

  const pointLabels = useMemo(() => {
    const map = new Map<string, string>()
    for (const point of pointsQuery.data?.items ?? []) {
      map.set(point.id, `${point.code} ${point.name}`)
    }
    return map
  }, [pointsQuery.data])

  const equipmentLabels = useMemo(() => {
    const map = new Map<string, string>()
    for (const item of equipmentQuery.data?.items ?? []) {
      map.set(item.id, `${item.code} ${item.name}`)
    }
    return map
  }, [equipmentQuery.data])

  const memberNames = useMemo(() => {
    const map = new Map<string, string>()
    for (const member of membersQuery.data?.items ?? []) {
      map.set(member.user_id, member.user?.full_name || member.user?.email || member.user_id)
    }
    return map
  }, [membersQuery.data])

  const labelOf = (map: Map<string, string>, id: string | null): string => {
    if (!id) return '—'
    return map.get(id) ?? id.slice(0, 8)
  }

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['project-compliance', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['commissioning-tasks', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['project-acceptances', projectId] })
    if (historyTask) {
      void queryClient.invalidateQueries({ queryKey: ['commissioning-history', historyTask.id] })
    }
  }

  // ---- mutations -------------------------------------------------------------

  const createMutation = useMutation({
    mutationFn: (values: CreateTaskValues) =>
      createCommissioningTask(projectId, {
        task_code: values.task_code.trim(),
        name: values.name.trim(),
        description: values.description?.trim() || null,
        system_id: values.system_id ?? null,
        point_id: values.point_id ?? null,
        equipment_id: values.equipment_id ?? null,
        planned_date: values.planned_date?.format('YYYY-MM-DD') ?? null,
        items: (values.items ?? [])
          .filter((item) => item.name?.trim())
          .map((item) => ({
            name: item.name.trim(),
            required: Boolean(item.required),
            note: item.note?.trim() || null,
          })),
      }),
    onSuccess: () => {
      message.success('调试任务已创建')
      setCreating(false)
      invalidate()
    },
    onError: (error) => message.error(commissioningErrorMessage(error, '创建调试任务失败')),
  })

  const cancelMutation = useMutation({
    mutationFn: ({ task, reason }: { task: CommissioningTask; reason: string }) =>
      cancelCommissioningTask(task.id, { reason }),
    onSuccess: () => {
      message.success('调试任务已取消')
      setCancelling(null)
      invalidate()
    },
    onError: (error) => message.error(commissioningErrorMessage(error, '取消调试任务失败')),
  })

  const retestMutation = useMutation({
    mutationFn: ({ task, values }: { task: CommissioningTask; values: RetestValues }) =>
      retestCommissioningTask(task.id, {
        task_code: values.task_code.trim(),
        name: values.name?.trim() || null,
        reason: values.reason.trim(),
      }),
    onSuccess: () => {
      message.success('复测任务已创建，原任务结果保持不变')
      setRetesting(null)
      invalidate()
    },
    onError: (error) => message.error(commissioningErrorMessage(error, '创建复测任务失败')),
  })

  const createAcceptanceMutation = useMutation({
    mutationFn: (values: CreateAcceptanceValues) =>
      createAcceptance(projectId, {
        acceptance_code: values.acceptance_code.trim(),
        name: values.name.trim(),
        system_id: values.object_type === 'system' ? values.object_id ?? null : null,
        point_id: values.object_type === 'point' ? values.object_id ?? null : null,
        equipment_id: values.object_type === 'equipment' ? values.object_id ?? null : null,
        scope_note: values.scope_note?.trim() || null,
        acceptance_date: values.acceptance_date?.format('YYYY-MM-DD') ?? null,
      }),
    onSuccess: () => {
      message.success('验收已创建为草稿')
      setCreatingAcceptance(false)
      invalidate()
    },
    onError: (error) => message.error(commissioningErrorMessage(error, '创建验收失败')),
  })

  const submitMutation = useMutation({
    mutationFn: (acceptance: Acceptance) => submitAcceptance(acceptance.id),
    onSuccess: () => {
      message.success('验收已提交，等待他人签署')
      setSubmitError(null)
      invalidate()
    },
    onError: (error) => {
      setSubmitError({
        text: commissioningErrorMessage(error, '提交验收失败'),
        failures: acceptanceFailureMessages(error),
      })
    },
  })

  const decideMutation = useMutation({
    mutationFn: ({ acceptance, values }: { acceptance: Acceptance; values: SignValues }) =>
      decideAcceptance(acceptance.id, {
        decision: values.decision,
        conclusion: values.decision === 'accepted' ? values.conclusion?.trim() || null : null,
        reject_reason: values.decision === 'rejected' ? values.reject_reason?.trim() || null : null,
        version: acceptance.version,
      }),
    onSuccess: () => {
      message.success('验收已签署')
      setSigning(null)
      setSignError(null)
      invalidate()
    },
    onError: (error) => {
      if (isApiError(error) && error.code === 'acceptance_version_conflict') {
        message.error('数据已被他人更新，请刷新后重试')
        setSigning(null)
        setSignError(null)
        invalidate()
        return
      }
      setSignError(commissioningErrorMessage(error, '签署验收失败'))
    },
  })

  // ---- helpers ----------------------------------------------------------------

  const handleCreateSubmit = (values: CreateTaskValues) => {
    if (!values.system_id && !values.point_id && !values.equipment_id) {
      message.error('请至少选择一个调试对象（系统 / 点位 / 设备）')
      return
    }
    createMutation.mutate(values)
  }

  const targetCount = (task: CommissioningTask): number =>
    [task.system_id, task.point_id, task.equipment_id].filter(Boolean).length

  const taskColumns = [
    {
      title: '编码',
      dataIndex: 'task_code',
      width: 130,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '对象',
      key: 'target',
      render: (_: unknown, task: CommissioningTask) => (
        <Space direction="vertical" size={0}>
          {task.system_id ? (
            <Typography.Text type="secondary">
              系统 {labelOf(systemLabels, task.system_id)}
            </Typography.Text>
          ) : null}
          {task.point_id ? (
            <Typography.Text type="secondary">
              点位 {labelOf(pointLabels, task.point_id)}
            </Typography.Text>
          ) : null}
          {task.equipment_id ? (
            <Typography.Text type="secondary">
              设备 {labelOf(equipmentLabels, task.equipment_id)}
            </Typography.Text>
          ) : null}
          {targetCount(task) === 0 ? (
            <Typography.Text type="secondary">—</Typography.Text>
          ) : null}
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: string) => {
        const meta = taskStatusMeta(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '结果',
      dataIndex: 'result',
      width: 80,
      render: (value: string | null) => resultLabel(value),
    },
    { title: '版本', dataIndex: 'version', width: 60 },
    {
      title: '操作',
      key: 'actions',
      width: 240,
      render: (_: unknown, task: CommissioningTask) => (
        <Space wrap size={4}>
          {canExecute && task.status === 'planned' ? (
            <Button size="small" type="link" onClick={() => setExecuting(task)}>
              执行
            </Button>
          ) : null}
          {canExecute && ['planned', 'blocked'].includes(task.status) ? (
            <Button size="small" type="link" danger onClick={() => setCancelling(task)}>
              取消
            </Button>
          ) : null}
          {canExecute && task.status === 'failed' ? (
            <Button size="small" type="link" onClick={() => setRetesting(task)}>
              复测
            </Button>
          ) : null}
          <Button size="small" type="link" onClick={() => setHistoryTask(task)}>
            历史
          </Button>
        </Space>
      ),
    },
  ]

  const acceptanceColumns = [
    {
      title: '编码',
      dataIndex: 'acceptance_code',
      width: 140,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '对象',
      key: 'target',
      render: (_: unknown, acceptance: Acceptance) => (
        <Space direction="vertical" size={0}>
          {acceptance.system_id ? (
            <Typography.Text type="secondary">
              系统 {labelOf(systemLabels, acceptance.system_id)}
            </Typography.Text>
          ) : null}
          {acceptance.point_id ? (
            <Typography.Text type="secondary">
              点位 {labelOf(pointLabels, acceptance.point_id)}
            </Typography.Text>
          ) : null}
          {acceptance.equipment_id ? (
            <Typography.Text type="secondary">
              设备 {labelOf(equipmentLabels, acceptance.equipment_id)}
            </Typography.Text>
          ) : null}
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: string) => {
        const meta = acceptanceStatusMeta(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '验收日期',
      dataIndex: 'acceptance_date',
      width: 110,
      render: (value: string | null) => formatDate(value),
    },
    {
      title: '结论',
      key: 'conclusion',
      ellipsis: true,
      render: (_: unknown, acceptance: Acceptance) =>
        acceptance.conclusion ||
        (acceptance.status === 'rejected' ? acceptance.reject_reason : null) ||
        '—',
    },
    {
      title: '操作',
      key: 'actions',
      width: 150,
      render: (_: unknown, acceptance: Acceptance) => (
        <Space wrap size={4}>
          {canManageAcceptance && acceptance.status === 'draft' ? (
            <Button
              size="small"
              type="link"
              loading={submitMutation.isPending}
              onClick={() => {
                setSubmitError(null)
                submitMutation.mutate(acceptance)
              }}
            >
              提交
            </Button>
          ) : null}
          {canManageAcceptance && acceptance.status === 'submitted' ? (
            <Button
              size="small"
              type="link"
              onClick={() => {
                setSignError(null)
                setSigning(acceptance)
              }}
            >
              签署
            </Button>
          ) : null}
        </Space>
      ),
    },
  ]

  if (complianceQuery.isLoading) {
    return <LoadingBlock tip="正在加载调试验收数据" />
  }
  if (complianceQuery.isError) {
    return (
      <ErrorState
        title="调试验收数据加载失败"
        error={complianceQuery.error}
        onRetry={() => void complianceQuery.refetch()}
      />
    )
  }

  const compliance = complianceQuery.data
  const tasks = tasksQuery.data?.items ?? []
  const acceptances = acceptancesQuery.data?.items ?? []

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {compliance ? (
        <Row gutter={[12, 12]}>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="点位测试率"
                value={rateText(
                  compliance.points_total,
                  ratio(compliance.points_tested, compliance.points_total),
                )}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {compliance.points_tested}/{compliance.points_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="设备测试率"
                value={rateText(
                  compliance.devices_total,
                  ratio(compliance.devices_tested, compliance.devices_total),
                )}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {compliance.devices_tested}/{compliance.devices_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="调试通过率"
                value={rateText(
                  compliance.commissioning_tasks_total,
                  compliance.commissioning_test_pass_rate,
                )}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {compliance.commissioning_tasks_passed}/{compliance.commissioning_tasks_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="问题关闭率"
                value={rateText(
                  compliance.issues_total,
                  compliance.issue_closure_rate,
                )}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {compliance.issues_closed}/{compliance.issues_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="验收通过率"
                value={rateText(
                  compliance.acceptances_total,
                  compliance.acceptance_pass_rate,
                )}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {compliance.acceptances_passed}/{compliance.acceptances_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
          <Col xs={12} md={8}>
            <Card size="small">
              <Statistic
                title="施工记录确认数"
                value={compliance.construction_records_confirmed}
                suffix={
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    /{compliance.construction_records_total}
                  </Typography.Text>
                }
              />
            </Card>
          </Col>
        </Row>
      ) : null}

      <Card
        size="small"
        title="调试任务"
        extra={
          <Space>
            <Select
              allowClear
              placeholder="按状态筛选"
              style={{ width: 130 }}
              options={TASK_STATUS_OPTIONS}
              value={statusFilter}
              onChange={(value) => {
                setStatusFilter(value)
                setPage(1)
              }}
            />
            {canManageTasks ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>
                新建调试任务
              </Button>
            ) : null}
          </Space>
        }
      >
        {tasksQuery.isError ? (
          <ErrorState
            title="调试任务加载失败"
            error={tasksQuery.error}
            onRetry={() => void tasksQuery.refetch()}
          />
        ) : tasks.length === 0 ? (
          <EmptyState description="暂无调试任务，新建后可执行测试并记录结果。" />
        ) : (
          <Table
            rowKey="id"
            size="small"
            loading={tasksQuery.isLoading}
            dataSource={tasks}
            columns={taskColumns}
            scroll={{ x: 1020 }}
            pagination={{
              current: tasksQuery.data?.page ?? page,
              pageSize: tasksQuery.data?.page_size ?? pageSize,
              total: tasksQuery.data?.total ?? 0,
              showSizeChanger: true,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage)
                setPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>

      <Card
        size="small"
        title="验收"
        extra={
          <Space>
            <Select
              allowClear
              placeholder="按状态筛选"
              style={{ width: 130 }}
              options={ACCEPTANCE_STATUS_OPTIONS}
              value={accStatusFilter}
              onChange={(value) => {
                setAccStatusFilter(value)
                setAccPage(1)
              }}
            />
            {canManageAcceptance ? (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => setCreatingAcceptance(true)}
              >
                新建验收
              </Button>
            ) : null}
          </Space>
        }
      >
        {submitError ? (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: 12 }}
            message="验收提交失败"
            description={
              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                <span>{submitError.text}</span>
                {submitError.failures.length > 0 ? (
                  <ul style={{ margin: 0, paddingLeft: 20 }}>
                    {submitError.failures.map((failure) => (
                      <li key={failure}>{failure}</li>
                    ))}
                  </ul>
                ) : null}
                <Button size="small" onClick={() => setSubmitError(null)}>
                  关闭提示
                </Button>
              </Space>
            }
          />
        ) : null}
        {acceptancesQuery.isError ? (
          <ErrorState
            title="验收加载失败"
            error={acceptancesQuery.error}
            onRetry={() => void acceptancesQuery.refetch()}
          />
        ) : acceptances.length === 0 ? (
          <EmptyState description="暂无验收记录，创建后可提交并由他人签署。" />
        ) : (
          <Table
            rowKey="id"
            size="small"
            loading={acceptancesQuery.isLoading}
            dataSource={acceptances}
            columns={acceptanceColumns}
            scroll={{ x: 1040 }}
            pagination={{
              current: acceptancesQuery.data?.page ?? accPage,
              pageSize: acceptancesQuery.data?.page_size ?? accPageSize,
              total: acceptancesQuery.data?.total ?? 0,
              showSizeChanger: true,
              onChange: (nextPage, nextSize) => {
                setAccPage(nextPage)
                setAccPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>

      {/* ---- 新建调试任务 ---- */}
      <Modal
        title="新建调试任务"
        open={creating}
        onCancel={() => setCreating(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createMutation.isPending}
        okText="创建"
        width={720}
        destroyOnHidden
      >
        <Form<CreateTaskValues>
          form={createForm}
          layout="vertical"
          initialValues={{ items: [{ name: '', required: true }] }}
          onFinish={handleCreateSubmit}
        >
          <Form.Item
            label="调试对象（系统 / 点位 / 设备至少填一个）"
            required
            extra="调试任务必须指向至少一个对象；点位测试通常同时选择所属系统。"
          >
            <Space wrap>
              <Form.Item name="system_id" noStyle>
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="选择系统"
                  style={{ width: 200 }}
                  options={(systemsQuery.data ?? []).map((system) => ({
                    value: system.id,
                    label: `${system.code} ${system.name}`,
                  }))}
                />
              </Form.Item>
              <Form.Item name="point_id" noStyle>
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="选择点位"
                  style={{ width: 200 }}
                  options={(pointsQuery.data?.items ?? []).map((point) => ({
                    value: point.id,
                    label: `${point.code} ${point.name}`,
                  }))}
                />
              </Form.Item>
              <Form.Item name="equipment_id" noStyle>
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="选择设备"
                  style={{ width: 200 }}
                  options={(equipmentQuery.data?.items ?? []).map((item) => ({
                    value: item.id,
                    label: `${item.code} ${item.name}`,
                  }))}
                />
              </Form.Item>
            </Space>
          </Form.Item>
          <Space size={12} align="start" wrap>
            <Form.Item
              name="task_code"
              label="任务编码"
              rules={[{ required: true, message: '请输入任务编码' }, { max: 64 }]}
            >
              <Input placeholder="如 CT-2026-001" />
            </Form.Item>
            <Form.Item
              name="name"
              label="任务名称"
              rules={[{ required: true, message: '请输入任务名称' }, { max: 200 }]}
            >
              <Input placeholder="如 视频监控点位调试" />
            </Form.Item>
            <Form.Item name="planned_date" label="计划日期">
              <DatePicker style={{ width: 200 }} />
            </Form.Item>
          </Space>
          <Form.Item name="description" label="说明" rules={[{ max: 2000 }]}>
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item label="检查项" required>
            <Form.List
              name="items"
              rules={[
                {
                  validator: (_: unknown, value: Array<{ name?: string }>) =>
                    Array.isArray(value) && value.some((item) => item.name?.trim())
                      ? Promise.resolve()
                      : Promise.reject(new Error('至少填写一个检查项名称')),
                },
              ]}
            >
              {(fields, { add, remove }) => (
                <Space direction="vertical" style={{ width: '100%' }} size={8}>
                  {fields.map((field) => (
                    <Space key={field.key} align="start" wrap>
                      <Form.Item
                        name={[field.name, 'name']}
                        rules={[{ required: true, message: '请输入检查项名称' }]}
                        style={{ marginBottom: 0, width: 240 }}
                      >
                        <Input placeholder="检查项名称，如 通电自检" />
                      </Form.Item>
                      <Form.Item
                        name={[field.name, 'required']}
                        valuePropName="checked"
                        style={{ marginBottom: 0 }}
                      >
                        <Checkbox>必检</Checkbox>
                      </Form.Item>
                      <Button size="small" danger onClick={() => remove(field.name)}>
                        删除
                      </Button>
                    </Space>
                  ))}
                  <Button
                    size="small"
                    type="dashed"
                    block
                    icon={<PlusOutlined />}
                    onClick={() => add({ name: '', required: false })}
                  >
                    添加检查项
                  </Button>
                </Space>
              )}
            </Form.List>
          </Form.Item>
        </Form>
      </Modal>

      {/* ---- 执行调试任务 ---- */}
      {executing ? (
        <ExecuteTaskModal
          task={executing}
          onCancel={() => setExecuting(null)}
          onDone={() => {
            setExecuting(null)
            invalidate()
          }}
        />
      ) : null}

      {/* ---- 取消调试任务 ---- */}
      <Modal
        title="取消调试任务"
        open={cancelling !== null}
        onCancel={() => setCancelling(null)}
        onOk={() => cancelForm.submit()}
        confirmLoading={cancelMutation.isPending}
        okText="确认取消"
        okButtonProps={{ danger: true }}
        destroyOnHidden
      >
        <Form<CancelValues>
          form={cancelForm}
          layout="vertical"
          onFinish={(values) => {
            if (cancelling) {
              cancelMutation.mutate({ task: cancelling, reason: values.reason.trim() })
            }
          }}
        >
          <Form.Item
            name="reason"
            label="取消原因"
            rules={[{ required: true, min: 2, message: '取消原因至少 2 个字' }]}
          >
            <Input.TextArea rows={3} maxLength={1000} />
          </Form.Item>
        </Form>
      </Modal>

      {/* ---- 复测 ---- */}
      <Modal
        title="创建复测任务"
        open={retesting !== null}
        onCancel={() => setRetesting(null)}
        onOk={() => retestForm.submit()}
        confirmLoading={retestMutation.isPending}
        okText="创建复测"
        destroyOnHidden
      >
        {retesting ? (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="原任务结果不会被覆盖"
            description={`复测会生成一条新的计划任务（原编码 ${retesting.task_code}），检查项一并复制。`}
          />
        ) : null}
        <Form<RetestValues>
          form={retestForm}
          layout="vertical"
          initialValues={{ task_code: retesting ? `${retesting.task_code}-RT-1` : '' }}
          onFinish={(values) => {
            if (retesting) {
              retestMutation.mutate({ task: retesting, values })
            }
          }}
        >
          <Form.Item
            name="task_code"
            label="复测任务编码"
            rules={[{ required: true, message: '请输入复测任务编码' }, { max: 64 }]}
          >
            <Input placeholder="如 CT-2026-001-RT-1" />
          </Form.Item>
          <Form.Item name="name" label="复测任务名称" rules={[{ max: 200 }]}>
            <Input placeholder="留空则自动生成" />
          </Form.Item>
          <Form.Item
            name="reason"
            label="复测原因"
            rules={[{ required: true, min: 2, message: '复测原因至少 2 个字' }]}
          >
            <Input.TextArea rows={3} maxLength={1000} />
          </Form.Item>
        </Form>
      </Modal>

      {/* ---- 历史 ---- */}
      <Drawer
        title={historyTask ? `调试历史 ${historyTask.task_code}` : '调试历史'}
        open={historyTask !== null}
        onClose={() => setHistoryTask(null)}
        width={520}
      >
        {historyQuery.isError ? (
          <ErrorState
            title="历史加载失败"
            error={historyQuery.error}
            onRetry={() => void historyQuery.refetch()}
          />
        ) : historyQuery.isLoading ? (
          <LoadingBlock tip="正在加载历史" />
        ) : (historyQuery.data ?? []).length === 0 ? (
          <EmptyState description="暂无状态历史" />
        ) : (
          <Timeline
            items={(historyQuery.data ?? []).map((entry: CommissioningHistoryEntry) => ({
              color: 'blue',
              children: (
                <Space direction="vertical" size={2}>
                  <Space size={4} wrap>
                    <Tag>{entry.from_status ?? '—'}</Tag>
                    <span>→</span>
                    <Tag color="blue">{entry.to_status}</Tag>
                    {entry.from_result || entry.to_result ? (
                      <Typography.Text type="secondary">
                        结果 {resultLabel(entry.from_result)} → {resultLabel(entry.to_result)}
                      </Typography.Text>
                    ) : null}
                  </Space>
                  {entry.reason ? (
                    <Typography.Text type="secondary">{entry.reason}</Typography.Text>
                  ) : null}
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    操作人{' '}
                    {entry.actor_user_id
                      ? memberNames.get(entry.actor_user_id) ?? entry.actor_user_id.slice(0, 8)
                      : '—'}{' '}
                    · {formatDateTime(entry.created_at)}
                  </Typography.Text>
                </Space>
              ),
            }))}
          />
        )}
      </Drawer>

      {/* ---- 新建验收 ---- */}
      <Modal
        title="新建验收"
        open={creatingAcceptance}
        onCancel={() => setCreatingAcceptance(false)}
        onOk={() => acceptanceForm.submit()}
        confirmLoading={createAcceptanceMutation.isPending}
        okText="创建"
        width={640}
        destroyOnHidden
      >
        <Form<CreateAcceptanceValues>
          form={acceptanceForm}
          layout="vertical"
          initialValues={{ object_type: 'system' }}
          onFinish={(values) => createAcceptanceMutation.mutate(values)}
        >
          <Form.Item
            name="acceptance_code"
            label="验收编码"
            rules={[{ required: true, message: '请输入验收编码' }, { max: 64 }]}
          >
            <Input placeholder="如 AC-2026-001" />
          </Form.Item>
          <Form.Item
            name="name"
            label="验收名称"
            rules={[{ required: true, message: '请输入验收名称' }, { max: 200 }]}
          >
            <Input placeholder="如 三层视频监控点位验收" />
          </Form.Item>
          <Form.Item label="验收对象（系统 / 点位 / 设备三选一）" required>
            <Form.Item name="object_type" noStyle>
              <Radio.Group
                options={[
                  { value: 'system', label: '系统' },
                  { value: 'point', label: '点位' },
                  { value: 'equipment', label: '设备' },
                ]}
                optionType="button"
              />
            </Form.Item>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, next) => prev.object_type !== next.object_type}>
            {({ getFieldValue }) => {
              const type = getFieldValue('object_type') as 'system' | 'point' | 'equipment'
              const options =
                type === 'system'
                  ? (systemsQuery.data ?? []).map((system) => ({
                      value: system.id,
                      label: `${system.code} ${system.name}`,
                    }))
                  : type === 'point'
                    ? (pointsQuery.data?.items ?? []).map((point) => ({
                        value: point.id,
                        label: `${point.code} ${point.name}`,
                      }))
                    : (equipmentQuery.data?.items ?? []).map((item) => ({
                        value: item.id,
                        label: `${item.code} ${item.name}`,
                      }))
              return (
                <Form.Item
                  name="object_id"
                  label="选择对象"
                  rules={[
                    {
                      required: true,
                      message: '只能选择一个验收对象（系统 / 点位 / 设备三选一）',
                    },
                  ]}
                >
                  <Select
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    placeholder="请选择"
                    options={options}
                  />
                </Form.Item>
              )
            }}
          </Form.Item>
          <Form.Item name="scope_note" label="验收范围说明" rules={[{ max: 2000 }]}>
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="acceptance_date" label="验收日期">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      {/* ---- 签署验收 ---- */}
      <Modal
        title="签署验收"
        open={signing !== null}
        onCancel={() => setSigning(null)}
        onOk={() => signForm.submit()}
        confirmLoading={decideMutation.isPending}
        okText="确认签署"
        destroyOnHidden
      >
        {signError ? (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: 16 }}
            message="签署失败"
            description={signError}
          />
        ) : null}
        <Form<SignValues>
          form={signForm}
          layout="vertical"
          initialValues={{ decision: 'accepted' }}
          onFinish={(values) => {
            if (signing) {
              decideMutation.mutate({ acceptance: signing, values })
            }
          }}
        >
          <Form.Item name="decision" label="签署结论" rules={[{ required: true }]}>
            <Radio.Group
              options={[
                { value: 'accepted', label: '验收通过' },
                { value: 'rejected', label: '验收不通过' },
              ]}
              optionType="button"
            />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, next) => prev.decision !== next.decision}>
            {({ getFieldValue }) =>
              getFieldValue('decision') === 'accepted' ? (
                <Form.Item
                  name="conclusion"
                  label="验收结论"
                  rules={[{ required: true, message: '验收通过时必须填写验收结论' }]}
                >
                  <Input.TextArea rows={3} maxLength={2000} />
                </Form.Item>
              ) : (
                <Form.Item
                  name="reject_reason"
                  label="驳回原因"
                  rules={[{ required: true, min: 2, message: '验收不通过时必须填写驳回原因' }]}
                >
                  <Input.TextArea rows={3} maxLength={1000} />
                </Form.Item>
              )
            }
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}

// ---- 执行弹窗（拆出以保持主文件可读）--------------------------------------

function ExecuteTaskModal({
  task,
  onCancel,
  onDone,
}: {
  task: CommissioningTask
  onCancel: () => void
  onDone: () => void
}) {
  const { message } = App.useApp()
  const [form] = Form.useForm<ExecuteValues>()
  const [pending, setPending] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const issuesQuery = useQuery({
    queryKey: ['commissioning-pick-issues', task.project_id],
    queryFn: () => listIssues(task.project_id, { kind: 'issue' }),
  })

  const watchedResult = Form.useWatch('result', form)
  const watchedItems = Form.useWatch('item_results', form) as
    | Array<{ result?: CommissioningItemResult }>
    | undefined
  const watchedIssueMode = Form.useWatch('issue_mode', form)

  const needsIssue =
    watchedResult === 'fail' || (watchedItems ?? []).some((row) => row?.result === 'fail')

  const handleSubmit = async () => {
    let values: ExecuteValues
    try {
      values = await form.validateFields()
    } catch {
      return
    }

    const payloadItems = task.items
      .map((item, index) => {
        const row = (values.item_results ?? [])[index]
        return row?.result
          ? { item_id: item.id, result: row.result, note: row.note?.trim() || null }
          : null
      })
      .filter(
        (row): row is { item_id: UUID; result: CommissioningItemResult; note: string | null } =>
          row !== null,
      )
    const hasFail =
      values.result === 'fail' || payloadItems.some((row) => row.result === 'fail')

    if (hasFail) {
      if (values.issue_mode === 'existing' && !values.issue_id) {
        setError('失败结果必须关联质量问题：请选择已有问题，或切换为新建问题。')
        setConfirming(false)
        return
      }
      if (
        values.issue_mode !== 'existing' &&
        (!values.issue_code?.trim() || !values.issue_title?.trim())
      ) {
        setError('失败结果必须关联质量问题：请填写问题编号与问题标题，或选择已有问题。')
        setConfirming(false)
        return
      }
    }

    if (!confirming) {
      setError(null)
      setConfirming(true)
      return
    }

    setError(null)
    setPending(true)
    try {
      await executeCommissioningTask(task.id, {
        items: payloadItems,
        result: values.result ?? null,
        result_note: values.result_note?.trim() || null,
        issue: hasFail
          ? values.issue_mode === 'existing'
            ? { issue_id: values.issue_id }
            : {
                issue_code: values.issue_code?.trim() || null,
                issue_title: values.issue_title?.trim() || null,
                severity: (values.issue_severity ?? 'medium') as
                  | 'low'
                  | 'medium'
                  | 'high'
                  | 'critical',
              }
          : null,
      })
      message.success('调试任务已执行')
      onDone()
    } catch (err) {
      setError(commissioningErrorMessage(err, '执行调试任务失败'))
    } finally {
      setPending(false)
    }
  }

  return (
    <Modal
      title={`执行调试任务 ${task.task_code}`}
      open
      onCancel={onCancel}
      onOk={() => void handleSubmit()}
      okText={confirming ? '确认执行' : '执行'}
      confirmLoading={pending}
      okButtonProps={{
        danger: watchedResult === 'fail' || (watchedItems ?? []).some((row) => row?.result === 'fail'),
      }}
      width={640}
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="无法提交"
          description={error}
        />
      ) : null}
      {confirming ? (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message="确认提交执行结果"
          description="提交后任务状态与结果将写入历史；若为失败将同步登记质量问题。"
        />
      ) : null}
      <Form<ExecuteValues>
        form={form}
        layout="vertical"
        onValuesChange={() => {
          setConfirming(false)
          setError(null)
        }}
        initialValues={{
          item_results: task.items.map(() => ({ result: undefined, note: '' })),
          result: undefined,
          result_note: '',
          issue_mode: 'new',
          issue_id: undefined,
          issue_code: '',
          issue_title: '',
          issue_severity: 'medium',
        }}
      >
        {task.items.map((item, index) => (
          <Space key={item.id} align="start" style={{ display: 'flex' }}>
            <Form.Item
              label={`${item.name}${item.required ? '（必检）' : ''}`}
              name={['item_results', index, 'result']}
              style={{ marginBottom: 8, width: 220 }}
              rules={
                item.required
                  ? [{ required: true, message: `请给出「${item.name}」的检查结果` }]
                  : []
              }
            >
              <Select allowClear placeholder="选择结果" options={ITEM_RESULT_OPTIONS} />
            </Form.Item>
            <Form.Item
              label="备注"
              name={['item_results', index, 'note']}
              style={{ marginBottom: 8, width: 240 }}
            >
              <Input maxLength={1000} placeholder="可选" />
            </Form.Item>
          </Space>
        ))}
        <Form.Item
          label="顶层结果（有检查项时留空则由检查项推导）"
          name="result"
          style={{ marginBottom: 8 }}
        >
          <Select allowClear placeholder="留空自动推导" options={TASK_RESULT_OPTIONS} />
        </Form.Item>
        <Form.Item label="结果说明" name="result_note" style={{ marginBottom: 8 }}>
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
        {needsIssue ? (
          <>
            <Form.Item
              label="关联质量问题（失败必填）"
              name="issue_mode"
              style={{ marginBottom: 8 }}
            >
              <Radio.Group
                options={[
                  { value: 'new', label: '新建问题' },
                  { value: 'existing', label: '选择已有问题' },
                ]}
                optionType="button"
              />
            </Form.Item>
            {watchedIssueMode === 'existing' ? (
              <Form.Item
                label="已有问题"
                name="issue_id"
                style={{ marginBottom: 8 }}
                required
              >
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="选择问题"
                  loading={issuesQuery.isLoading}
                  options={(issuesQuery.data ?? [])
                    .filter((issue) => issue.status !== 'closed')
                    .map((issue) => ({
                      value: issue.id,
                      label: `${issue.code} ${issue.title}`,
                    }))}
                />
              </Form.Item>
            ) : (
              <Space size={12} align="start" wrap>
                <Form.Item
                  label="问题编号"
                  name="issue_code"
                  style={{ marginBottom: 8 }}
                  required
                >
                  <Input placeholder="如 QI-2026-001" />
                </Form.Item>
                <Form.Item
                  label="问题标题"
                  name="issue_title"
                  style={{ marginBottom: 8 }}
                  required
                >
                  <Input placeholder="如 接地电阻超标" />
                </Form.Item>
                <Form.Item label="严重程度" name="issue_severity" style={{ marginBottom: 8 }}>
                  <Select options={SEVERITY_OPTIONS} />
                </Form.Item>
              </Space>
            )}
          </>
        ) : null}
      </Form>
    </Modal>
  )
}
