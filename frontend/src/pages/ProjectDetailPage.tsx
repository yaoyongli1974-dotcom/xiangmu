import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import type { Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Result,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import { ArrowLeftOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  addParticipant,
  getProject,
  listParticipants,
  listProjectHistory,
  listMilestones,
  removeParticipant,
  transitionProject,
  createMilestone,
  updateMilestone,
} from '../api/projects'
import {
  createIssue,
  listIssues,
  transitionIssue,
} from '../api/issues'
import { approveTask, createTask, listTasks, returnTask, submitTask, transitionTask } from '../api/tasks'
import { listTenantMemberships } from '../api/members'
import type {
  Issue,
  IssueCreateInput,
  ProjectMilestone,
  ProjectParticipant,
  ProjectTransitionInput,
  Task,
  TaskCreateInput,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { ProjectBusinessTab } from './ProjectBusinessTab'
import { ProjectCommissioningTab } from './ProjectCommissioningTab'
import { ProjectEngineeringTab } from './ProjectEngineeringTab'
import { ProjectExecutionTab } from './ProjectExecutionTab'
import { ProjectWbsQuantityTab } from './ProjectWbsQuantityTab'
import { ProjectWorkbenchTab } from './ProjectWorkbenchTab'
import { ProjectQualityTab } from './ProjectQualityTab'
import {
  formatDate,
  formatDateTime,
  issueKind,
  issueSeverity,
  issueStatus,
  milestoneStatus,
  participantRoleLabel,
  projectStatus,
  taskPriority,
  taskStatus,
} from '../utils/format'

// v0.4.0: task completion now flows through submit-for-review -> approve, so the
// quick transition dialog only exposes non-completion transitions. Completing a
// task directly here would be rejected by the backend evidence/self-review guards.
const TASK_TRANSITION_RULES: Record<string, string[]> = {
  todo: ['in_progress', 'cancelled'],
  in_progress: ['blocked', 'cancelled', 'todo'],
  blocked: ['in_progress', 'cancelled'],
  completed: [],
  cancelled: [],
}

const TRANSITION_RULES: Record<string, string[]> = {
  draft: ['planned', 'cancelled'],
  planned: ['active', 'cancelled'],
  active: ['suspended', 'completed'],
  suspended: ['active', 'cancelled'],
  completed: ['archived'],
  archived: [],
  cancelled: [],
}

const PARTICIPANT_ROLE_OPTIONS = [
  { value: 'manager', label: '项目负责人' },
  { value: 'tech', label: '技术负责人' },
  { value: 'construction', label: '施工负责人' },
  { value: 'safety', label: '安全负责人' },
  { value: 'quality', label: '质量负责人' },
  { value: 'document', label: '资料负责人' },
  { value: 'member', label: '普通成员' },
  { value: 'viewer', label: '只读参与' },
]

interface TransitionValues {
  to_status: string
  reason?: string
}
interface AddParticipantValues {
  user_id?: string
  role: string
  external_company?: string
  external_contact?: string
}
interface MilestoneValues {
  code: string
  name: string
  description?: string
  target_date?: Dayjs
}
interface TaskValues {
  code: string
  name: string
  description?: string
  assignee_user_id?: string
  priority?: string
  due_date?: Dayjs
}
interface IssueValues {
  code: string
  title: string
  kind?: string
  severity?: string
  assignee_user_id?: string
  due_date?: Dayjs
}

export function ProjectDetailPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { id = '' } = useParams<{ id: string }>()
  const tenantId = tenant?.id ?? 'none'
  const [activeTab, setActiveTab] = useState('overview')
  const [transitionOpen, setTransitionOpen] = useState(false)
  const [transitioning, setTransitioning] = useState(false)
  const [transitionError, setTransitionError] = useState<unknown>(null)
  const [addParticipantOpen, setAddParticipantOpen] = useState(false)
  const [addingParticipant, setAddingParticipant] = useState(false)
  const [addParticipantError, setAddParticipantError] = useState<unknown>(null)
  const [addMilestoneOpen, setAddMilestoneOpen] = useState(false)
  const [addingMilestone, setAddingMilestone] = useState(false)
  const [addMilestoneError, setAddMilestoneError] = useState<unknown>(null)
  const [addTaskOpen, setAddTaskOpen] = useState(false)
  const [addingTask, setAddingTask] = useState(false)
  const [addTaskError, setAddTaskError] = useState<unknown>(null)
  const [addIssueOpen, setAddIssueOpen] = useState(false)
  const [addingIssue, setAddingIssue] = useState(false)
  const [addIssueError, setAddIssueError] = useState<unknown>(null)
  const [transitionForm] = Form.useForm<TransitionValues>()
  const [participantForm] = Form.useForm<AddParticipantValues>()
  const [milestoneForm] = Form.useForm<MilestoneValues>()
  const [taskForm] = Form.useForm<TaskValues>()
  const [issueForm] = Form.useForm<IssueValues>()

  const projectQuery = useQuery({
    queryKey: ['project', tenantId, id],
    queryFn: () => getProject(id),
    enabled: Boolean(id),
  })
  const participantsQuery = useQuery({
    queryKey: ['project-participants', tenantId, id],
    queryFn: () => listParticipants(id),
    enabled: Boolean(id),
  })
  const milestonesQuery = useQuery({
    queryKey: ['project-milestones', tenantId, id],
    queryFn: () => listMilestones(id),
    enabled: Boolean(id),
  })
  const tasksQuery = useQuery({
    queryKey: ['project-tasks', tenantId, id],
    queryFn: () => listTasks(id),
    enabled: Boolean(id),
  })
  const issuesQuery = useQuery({
    queryKey: ['project-issues', tenantId, id],
    queryFn: () => listIssues(id),
    enabled: Boolean(id),
  })
  const historyQuery = useQuery({
    queryKey: ['project-history', tenantId, id],
    queryFn: () => listProjectHistory(id),
    enabled: Boolean(id),
  })

  const canReadTenantMembers = hasPermission('tenant.member.read')
  const tenantMembersQuery = useQuery({
    queryKey: ['tenant-memberships', tenantId],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id) && canReadTenantMembers,
  })
  const tenantMembers = useMemo(() => tenantMembersQuery.data?.items ?? [], [tenantMembersQuery.data])
  const tenantUserOptions = useMemo(
    () =>
      tenantMembers
        .filter((m) => m.status === 'active' && m.user)
        .map((m) => ({
          value: m.user_id,
          label: m.user ? `${m.user.full_name}（${m.user.email}）` : m.user_id,
        })),
    [tenantMembers],
  )

  const invalidateAll = () => {
    const keys = [
      'project',
      'project-participants',
      'project-milestones',
      'project-tasks',
      'project-issues',
      'project-history',
      'projects',
      'workbench',
      'dashboard',
      'project-business',
      'project-contracts',
    ]
    void Promise.all(keys.map((key) => queryClient.invalidateQueries({ queryKey: [key] })))
  }

  const removeParticipantMutation = useMutation({
    mutationFn: (participantId: string) => removeParticipant(id, participantId),
    onSuccess: async () => {
      message.success('参与人已移出项目')
      await invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '移出参与人失败')),
  })

  const openTransition = () => {
    setTransitionError(null)
    transitionForm.resetFields()
    setTransitionOpen(true)
  }

  const handleTransition = async (values: TransitionValues) => {
    setTransitioning(true)
    setTransitionError(null)
    try {
      await transitionProject(id, {
        to_status: values.to_status,
        reason: values.reason?.trim() || undefined,
      })
      message.success('项目状态已变更')
      setTransitionOpen(false)
      await invalidateAll()
    } catch (error) {
      setTransitionError(error)
    } finally {
      setTransitioning(false)
    }
  }

  const handleAddParticipant = async (values: AddParticipantValues) => {
    setAddingParticipant(true)
    setAddParticipantError(null)
    try {
      const isExternal = !values.user_id
      await addParticipant(id, {
        user_id: values.user_id || undefined,
        role: values.role,
        external_company: isExternal ? values.external_company?.trim() : undefined,
        external_contact: isExternal ? values.external_contact?.trim() : undefined,
      })
      message.success('参与人已添加')
      setAddParticipantOpen(false)
      await invalidateAll()
    } catch (error) {
      setAddParticipantError(error)
    } finally {
      setAddingParticipant(false)
    }
  }

  const handleAddMilestone = async (values: MilestoneValues) => {
    setAddingMilestone(true)
    setAddMilestoneError(null)
    try {
      await createMilestone(id, {
        code: values.code.trim(),
        name: values.name.trim(),
        description: values.description?.trim() || null,
        target_date: values.target_date?.format('YYYY-MM-DD') ?? null,
      })
      message.success('里程碑已创建')
      setAddMilestoneOpen(false)
      await invalidateAll()
    } catch (error) {
      setAddMilestoneError(error)
    } finally {
      setAddingMilestone(false)
    }
  }

  const handleAddTask = async (values: TaskValues) => {
    setAddingTask(true)
    setAddTaskError(null)
    try {
      const input: TaskCreateInput = {
        code: values.code.trim(),
        name: values.name.trim(),
        description: values.description?.trim() || null,
        assignee_user_id: values.assignee_user_id || undefined,
        priority: values.priority,
        due_date: values.due_date?.format('YYYY-MM-DD') ?? null,
      }
      await createTask(id, input)
      message.success('任务已创建')
      setAddTaskOpen(false)
      await invalidateAll()
    } catch (error) {
      setAddTaskError(error)
    } finally {
      setAddingTask(false)
    }
  }

  const handleAddIssue = async (values: IssueValues) => {
    setAddingIssue(true)
    setAddIssueError(null)
    try {
      const input: IssueCreateInput = {
        code: values.code.trim(),
        title: values.title.trim(),
        kind: values.kind,
        severity: values.severity,
        assignee_user_id: values.assignee_user_id || undefined,
        due_date: values.due_date?.format('YYYY-MM-DD') ?? null,
      }
      await createIssue(id, input)
      message.success('问题已登记')
      setAddIssueOpen(false)
      await invalidateAll()
    } catch (error) {
      setAddIssueError(error)
    } finally {
      setAddingIssue(false)
    }
  }

  const transitionCandidates = useMemo(() => {
    const from = projectQuery.data?.status ?? 'draft'
    return (TRANSITION_RULES[from] ?? []).filter((s) => s !== from)
  }, [projectQuery.data?.status])

  if (projectQuery.isLoading) {
    return (
      <div className="page">
        <LoadingBlock tip="正在加载项目详情…" />
      </div>
    )
  }

  if (projectQuery.isError) {
    if (isApiError(projectQuery.error) && projectQuery.error.isNotFound) {
      return (
        <Result
          status="404"
          title="项目不存在"
          subTitle="项目可能已被删除，或您没有访问该项目的权限。"
          extra={
            <Button type="primary" onClick={() => navigate('/projects')}>
              返回项目列表
            </Button>
          }
        />
      )
    }
    return (
      <div className="page">
        <ErrorState
          error={projectQuery.error}
          onRetry={() => void projectQuery.refetch()}
          title="项目详情加载失败"
        />
      </div>
    )
  }

  const project = projectQuery.data
  if (!project) {
    return (
      <Result
        status="404"
        title="项目不存在"
        extra={
          <Button type="primary" onClick={() => navigate('/projects')}>
            返回项目列表
          </Button>
        }
      />
    )
  }

  const canManageLifecycle = hasPermission('project.lifecycle.manage')
  const canManageParticipants = hasPermission('project.participant.manage')
  const canReadParticipants = hasPermission('project.participant.read')
  const canManageMilestones = hasPermission('project.milestone.manage')
  const canManageTasks = hasPermission('project.task.manage')
  const canReadTasks = hasPermission('project.task.read')
  const canManageIssues = hasPermission('project.issue.manage')
  const canReadIssues = hasPermission('project.issue.read')
  const canReadRecords = hasPermission('construction.record.read')
  const canReadSystems = hasPermission('engineering.system.read')
  const statusMeta = projectStatus(project.status)

  const overviewTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Card
        title="基本信息"
        extra={
          canManageLifecycle ? (
            <Tooltip
              title={
                transitionCandidates.length === 0
                  ? '当前状态无可用状态转移'
                  : '通过领域服务执行受控状态转移'
              }
            >
              <span>
                <Button type="primary" disabled={transitionCandidates.length === 0} onClick={openTransition}>
                  状态变更
                </Button>
              </span>
            </Tooltip>
          ) : null
        }
      >
        <Descriptions
          bordered
          column={{ xs: 1, sm: 1, md: 2 }}
          size="small"
          items={[
            { key: 'name', label: '项目名称', children: project.name, span: 2 },
            { key: 'code', label: '编号', children: <Typography.Text code>{project.project_no || project.code}</Typography.Text> },
            { key: 'status', label: '状态', children: <Tag color={statusMeta.color}>{statusMeta.label}</Tag> },
            { key: 'type', label: '项目类型', children: project.project_type ?? '—' },
            { key: 'category', label: '工程类别', children: project.engineering_category ?? '—' },
            { key: 'address', label: '项目地址', children: project.address ?? '—', span: 2 },
            {
              key: 'amount',
              label: '合同金额',
              children:
                project.contract_amount != null
                  ? `¥ ${Number(project.contract_amount).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
                  : '—',
            },
            { key: 'builder', label: '建设单位', children: project.construction_unit ?? '—' },
            { key: 'designer', label: '设计单位', children: project.design_unit ?? '—' },
            { key: 'supervisor', label: '监理单位', children: project.supervision_unit ?? '—' },
            { key: 'contractor', label: '总承包单位', children: project.general_contractor ?? '—' },
            { key: 'planned_start', label: '计划开工', children: formatDate(project.planned_start_date ?? project.start_date) },
            { key: 'planned_end', label: '计划竣工', children: formatDate(project.planned_end_date ?? project.end_date) },
            { key: 'actual_start', label: '实际开工', children: formatDate(project.actual_start_date) },
            { key: 'actual_end', label: '实际竣工', children: formatDate(project.actual_end_date) },
            { key: 'description', label: '项目描述', children: project.description ?? '—', span: 2 },
            { key: 'created', label: '创建时间', children: formatDateTime(project.created_at) },
            { key: 'updated', label: '更新时间', children: formatDateTime(project.updated_at) },
          ]}
        />
      </Card>
      {canReadTasks ? (
        <Card
          title="进度概览"
          extra={canManageTasks ? <Link to={`/projects/${project.id}?tab=tasks`}>管理任务</Link> : null}
        >
          <TaskProgressSummary tasks={tasksQuery.data ?? []} />
        </Card>
      ) : null}
    </Space>
  )

  const participantsTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      {participantsQuery.isError ? (
        <ErrorState
          error={participantsQuery.error}
          onRetry={() => void participantsQuery.refetch()}
          title="项目参与人加载失败"
        />
      ) : null}
      <div className="toolbar">
        <Typography.Text type="secondary">
          参与人负责项目具体角色；移除后立即撤销项目访问权限。
        </Typography.Text>
        {canManageParticipants ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddParticipantOpen(true)}>
            添加参与人
          </Button>
        ) : null}
      </div>
      <Table<ProjectParticipant>
        rowKey="id"
        size="small"
        dataSource={participantsQuery.data ?? []}
        loading={participantsQuery.isLoading}
        pagination={false}
        locale={{ emptyText: <EmptyState description="暂无项目参与人" /> }}
        scroll={{ x: 720 }}
        columns={[
          { title: '角色', dataIndex: 'role', width: 130, render: (v: string) => <Tag>{participantRoleLabel(v)}</Tag> },
          {
            title: '成员',
            key: 'user',
            render: (_, r) =>
              r.external_company ? (
                <Space direction="vertical" size={0}>
                  <span>{r.external_contact}</span>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {r.external_company}
                  </Typography.Text>
                </Space>
              ) : (
                <span>{r.user_id ? tenantUserLabel(r.user_id, tenantMembers) : '—'}</span>
              ),
          },
          { title: '加入时间', dataIndex: 'joined_at', width: 120, render: (v: string | null) => formatDate(v) },
          {
            title: '状态',
            dataIndex: 'status',
            width: 90,
            render: (v: string) => (v === 'active' ? <Tag color="green">在任</Tag> : <Tag>{v}</Tag>),
          },
          {
            title: '操作',
            key: 'actions',
            width: 100,
            render: (_, r) =>
              canManageParticipants ? (
                <Popconfirm
                  title="移出参与人"
                  description="移出后该成员立即失去此项目访问权限。"
                  okText="确认"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => removeParticipantMutation.mutate(r.id)}
                >
                  <Button size="small" danger type="text" icon={<DeleteOutlined />}>
                    移出
                  </Button>
                </Popconfirm>
              ) : (
                <Typography.Text type="secondary">无权限</Typography.Text>
              ),
          },
        ]}
      />
    </Space>
  )

  const milestonesTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      {milestonesQuery.isError ? (
        <ErrorState
          error={milestonesQuery.error}
          onRetry={() => void milestonesQuery.refetch()}
          title="里程碑加载失败"
        />
      ) : null}
      <div className="toolbar">
        <Typography.Text type="secondary">关键节点与进度，完成比例需在 0–100 之间。</Typography.Text>
        {canManageMilestones ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddMilestoneOpen(true)}>
            新建里程碑
          </Button>
        ) : null}
      </div>
      <Table<ProjectMilestone>
        rowKey="id"
        size="small"
        dataSource={milestonesQuery.data ?? []}
        loading={milestonesQuery.isLoading}
        pagination={false}
        locale={{ emptyText: <EmptyState description="暂无里程碑" /> }}
        scroll={{ x: 720 }}
        columns={[
          { title: '名称', key: 'name', render: (_, r) => <span>{r.name}</span> },
          { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '目标日期', dataIndex: 'target_date', width: 120, render: (v: string | null) => formatDate(v) },
          { title: '完成日期', dataIndex: 'actual_date', width: 120, render: (v: string | null) => formatDate(v) },
          {
            title: '进度',
            key: 'progress',
            width: 160,
            render: (_, r) => <Progress percent={r.progress} size="small" />,
          },
          { title: '状态', dataIndex: 'status', width: 100, render: (v: string) => <Tag>{milestoneStatus(v).label}</Tag> },
          {
            title: '操作',
            key: 'actions',
            width: 120,
            render: (_, r) =>
              canManageMilestones ? (
                <SetMilestoneProgress
                  milestone={r}
                  onSaved={() => void invalidateAll()}
                />
              ) : (
                <Typography.Text type="secondary">无权限</Typography.Text>
              ),
          },
        ]}
      />
    </Space>
  )

  const tasksTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      {tasksQuery.isError ? (
        <ErrorState error={tasksQuery.error} onRetry={() => void tasksQuery.refetch()} title="任务加载失败" />
      ) : null}
      <div className="toolbar">
        <Typography.Text type="secondary">任务状态与完成比例由领域服务校验，完成比例需在 0–100。</Typography.Text>
        {canManageTasks ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddTaskOpen(true)}>
            新建任务
          </Button>
        ) : null}
      </div>
      <Table<Task>
        rowKey="id"
        size="small"
        dataSource={tasksQuery.data ?? []}
        loading={tasksQuery.isLoading}
        pagination={false}
        locale={{ emptyText: <EmptyState description="暂无任务" /> }}
        scroll={{ x: 900 }}
        columns={[
          { title: '任务', key: 'name', render: (_, r) => <span>{r.name}</span> },
          { title: '编号', dataIndex: 'code', width: 110, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          {
            title: '状态',
            dataIndex: 'status',
            width: 90,
            render: (v: string) => <Tag color={taskStatus(v).color}>{taskStatus(v).label}</Tag>,
          },
          { title: '进度', key: 'progress', width: 130, render: (_, r) => <Progress percent={r.progress} size="small" /> },
          {
            title: '审核',
            key: 'review',
            width: 100,
            render: (_, r) =>
              r.submitted_at ? <Tag color="gold">待审核</Tag> : <Typography.Text type="secondary">—</Typography.Text>,
          },
          {
            title: '优先级',
            dataIndex: 'priority',
            width: 80,
            render: (v: string) => <Tag color={taskPriority(v).color}>{taskPriority(v).label}</Tag>,
          },
          { title: '负责人', dataIndex: 'assignee_user_id', width: 110, render: (v: string | null) => tenantUserLabel(v, tenantMembers) },
          { title: '截止日期', dataIndex: 'due_date', width: 110, render: (v: string | null) => formatDate(v) },
          {
            title: '操作',
            key: 'actions',
            width: 110,
            render: (_, r) =>
              canManageTasks ? (
                <TaskAction task={r} onSaved={() => void invalidateAll()} />
              ) : (
                <Typography.Text type="secondary">无权限</Typography.Text>
              ),
          },
        ]}
      />
    </Space>
  )

  const issuesTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      {issuesQuery.isError ? (
        <ErrorState error={issuesQuery.error} onRetry={() => void issuesQuery.refetch()} title="问题加载失败" />
      ) : null}
      <div className="toolbar">
        <Typography.Text type="secondary">问题与风险独立于任务，支持整改、复核与关闭闭环。</Typography.Text>
        {canManageIssues ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddIssueOpen(true)}>
            登记问题
          </Button>
        ) : null}
      </div>
      <Table<Issue>
        rowKey="id"
        size="small"
        dataSource={issuesQuery.data ?? []}
        loading={issuesQuery.isLoading}
        pagination={false}
        locale={{ emptyText: <EmptyState description="暂无问题" /> }}
        scroll={{ x: 900 }}
        columns={[
          { title: '问题', key: 'title', render: (_, r) => <span>{r.title}</span> },
          { title: '编号', dataIndex: 'code', width: 100, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '类型', dataIndex: 'kind', width: 70, render: (v: string) => <Tag>{issueKind(v)}</Tag> },
          {
            title: '级别',
            dataIndex: 'severity',
            width: 70,
            render: (v: string) => <Tag color={issueSeverity(v).color}>{issueSeverity(v).label}</Tag>,
          },
          {
            title: '状态',
            dataIndex: 'status',
            width: 90,
            render: (v: string) => <Tag color={issueStatus(v).color}>{issueStatus(v).label}</Tag>,
          },
          { title: '责任人', dataIndex: 'assignee_user_id', width: 110, render: (v: string | null) => tenantUserLabel(v, tenantMembers) },
          { title: '期限', dataIndex: 'due_date', width: 110, render: (v: string | null) => formatDate(v) },
          {
            title: '操作',
            key: 'actions',
            width: 110,
            render: (_, r) =>
              canManageIssues ? (
                <IssueAction issue={r} onSaved={() => void invalidateAll()} />
              ) : (
                <Typography.Text type="secondary">无权限</Typography.Text>
              ),
          },
        ]}
      />
    </Space>
  )

  const historyTab = (
    <Card title="项目状态历史">
      {historyQuery.isError ? (
        <ErrorState error={historyQuery.error} onRetry={() => void historyQuery.refetch()} title="历史加载失败" />
      ) : null}
      <Table
        rowKey="id"
        size="small"
        dataSource={historyQuery.data ?? []}
        loading={historyQuery.isLoading}
        pagination={false}
        locale={{ emptyText: <EmptyState description="暂无状态历史" /> }}
        columns={[
          {
            title: '变更',
            key: 'change',
            render: (_, r: { from_status: string | null; to_status: string }) => (
              <Space size={4}>
                <Tag>{r.from_status ? projectStatus(r.from_status).label : '—'}</Tag>
                <span>→</span>
                <Tag color={projectStatus(r.to_status).color}>{projectStatus(r.to_status).label}</Tag>
              </Space>
            ),
          },
          { title: '原因', dataIndex: 'reason', render: (v: string | null) => v ?? '—' },
          { title: '操作人', dataIndex: 'actor_user_id', render: (v: string | null) => tenantUserLabel(v, tenantMembers) },
          { title: '时间', dataIndex: 'created_at', width: 180, render: (v: string) => formatDateTime(v) },
        ]}
      />
    </Card>
  )

  const canReadWbs = hasPermission('wbs.read') || hasPermission('quantity.read')
  const canReadWorkbench = hasPermission('workbench.read')
  const canReadCommissioning = hasPermission('commissioning.read')
  const canReadBusiness = hasPermission('workbench.read') || hasPermission('contract.read')

  const tabs = [
    { key: 'overview', label: '概览', children: overviewTab },
    ...(canReadBusiness
      ? [{ key: 'business', label: '经营信息', children: <ProjectBusinessTab projectId={project.id} /> }]
      : []),
    ...(canReadWorkbench
      ? [{ key: 'workbench', label: '执行工作台', children: <ProjectWorkbenchTab projectId={project.id} /> }]
      : []),
    ...(canReadWbs
      ? [{ key: 'wbs-quantity', label: '工程分解', children: <ProjectWbsQuantityTab projectId={project.id} /> }]
      : []),
    ...(canReadParticipants
      ? [{ key: 'participants', label: `团队${participantsQuery.data?.length != null ? `（${participantsQuery.data.length}）` : ''}`, children: participantsTab }]
      : []),
    { key: 'milestones', label: '里程碑', children: milestonesTab },
    ...(canReadTasks ? [{ key: 'tasks', label: '任务', children: tasksTab }] : []),
    ...(canReadRecords
      ? [{ key: 'execution', label: '施工执行', children: <ProjectExecutionTab projectId={project.id} /> }]
      : []),
    ...(canReadIssues ? [{ key: 'issues', label: '问题风险', children: issuesTab }] : []),
    ...(canReadIssues ? [{ key: 'quality', label: '质量闭环', children: <ProjectQualityTab projectId={project.id} /> }] : []),
    ...(canReadCommissioning
      ? [{ key: 'commissioning', label: '调试验收', children: <ProjectCommissioningTab projectId={project.id} /> }]
      : []),
    ...(canReadSystems
      ? [{ key: 'engineering', label: '工程系统', children: <ProjectEngineeringTab projectId={project.id} /> }]
      : []),
    { key: 'history', label: '操作历史', children: historyTab },
  ]

  return (
    <div className="page">
      <PageHeader
        title={project.name}
        description={`${project.project_no || project.code} · ${statusMeta.label}`}
        extra={
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/projects')}>
            返回列表
          </Button>
        }
      />
      <Tabs activeKey={activeTab} onChange={setActiveTab} items={tabs} />

      <Modal
        title="项目状态变更"
        open={transitionOpen}
        onCancel={() => setTransitionOpen(false)}
        onOk={() => transitionForm.submit()}
        okText="确认变更"
        cancelText="取消"
        confirmLoading={transitioning}
        destroyOnClose
      >
        {transitionError ? (
          <Alert type="error" showIcon message="状态变更失败" description={errorMessage(transitionError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<TransitionValues> form={transitionForm} layout="vertical" onFinish={(v) => void handleTransition(v)} preserve={false}>
          <Form.Item label="目标状态" name="to_status" rules={[{ required: true, message: '请选择目标状态' }]}>
            <Select options={transitionCandidates.map((s) => ({ value: s, label: projectStatus(s).label }))} />
          </Form.Item>
          <Form.Item label="原因说明" name="reason">
            <Input.TextArea rows={3} placeholder="归档或暂停等操作建议填写原因，会记录在审计中" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="添加项目参与人"
        open={addParticipantOpen}
        onCancel={() => setAddParticipantOpen(false)}
        onOk={() => participantForm.submit()}
        okText="添加"
        cancelText="取消"
        confirmLoading={addingParticipant}
        destroyOnClose
      >
        {addParticipantError ? (
          <Alert type="error" showIcon message="添加失败" description={errorMessage(addParticipantError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<AddParticipantValues>
          form={participantForm}
          layout="vertical"
          onFinish={(v) => void handleAddParticipant(v)}
          preserve={false}
          initialValues={{ role: 'member' }}
        >
          <Form.Item label="参与角色" name="role" rules={[{ required: true }]}>
            <Select options={PARTICIPANT_ROLE_OPTIONS} />
          </Form.Item>
          <Form.Item label="租户成员（二选一：选择成员或填写外部协作人）" name="user_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择项目参与成员" options={tenantUserOptions} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, next) => prev.user_id !== next.user_id}>
            {({ getFieldValue }) =>
              getFieldValue('user_id') ? null : (
                <>
                  <Form.Item label="外部单位名称" name="external_company" rules={[{ required: true, message: '外部参与人需填写单位名称' }]}>
                    <Input placeholder="例如：某设计院" />
                  </Form.Item>
                  <Form.Item label="联系人" name="external_contact" rules={[{ required: true, message: '外部参与人需填写联系人' }]}>
                    <Input placeholder="联系人姓名" />
                  </Form.Item>
                </>
              )
            }
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="新建里程碑"
        open={addMilestoneOpen}
        onCancel={() => setAddMilestoneOpen(false)}
        onOk={() => milestoneForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={addingMilestone}
        destroyOnClose
      >
        {addMilestoneError ? (
          <Alert type="error" showIcon message="创建失败" description={errorMessage(addMilestoneError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<MilestoneValues> form={milestoneForm} layout="vertical" onFinish={(v) => void handleAddMilestone(v)} preserve={false}>
          <Form.Item label="名称" name="name" rules={[{ required: true, message: '请输入里程碑名称' }]}>
            <Input placeholder="例如：主体结构封顶" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入编号' }]}>
            <Input placeholder="例如：MS-001" />
          </Form.Item>
          <Form.Item label="目标日期" name="target_date">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="新建任务"
        open={addTaskOpen}
        onCancel={() => setAddTaskOpen(false)}
        onOk={() => taskForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={addingTask}
        destroyOnClose
      >
        {addTaskError ? (
          <Alert type="error" showIcon message="创建失败" description={errorMessage(addTaskError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<TaskValues> form={taskForm} layout="vertical" onFinish={(v) => void handleAddTask(v)} preserve={false}>
          <Form.Item label="任务名称" name="name" rules={[{ required: true, message: '请输入任务名称' }]}>
            <Input placeholder="例如：综合布线施工" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入编号' }]}>
            <Input placeholder="例如：T-001" />
          </Form.Item>
          <Form.Item label="负责人" name="assignee_user_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择任务负责人" options={tenantUserOptions} />
          </Form.Item>
          <Form.Item label="优先级" name="priority" initialValue="medium">
            <Select options={[
              { value: 'high', label: '高' },
              { value: 'medium', label: '中' },
              { value: 'low', label: '低' },
            ]} />
          </Form.Item>
          <Form.Item label="截止日期" name="due_date">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="登记问题"
        open={addIssueOpen}
        onCancel={() => setAddIssueOpen(false)}
        onOk={() => issueForm.submit()}
        okText="登记"
        cancelText="取消"
        confirmLoading={addingIssue}
        destroyOnClose
      >
        {addIssueError ? (
          <Alert type="error" showIcon message="登记失败" description={errorMessage(addIssueError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<IssueValues> form={issueForm} layout="vertical" onFinish={(v) => void handleAddIssue(v)} preserve={false}>
          <Form.Item label="标题" name="title" rules={[{ required: true, message: '请输入问题标题' }]}>
            <Input placeholder="例如：现场弱电管线与图纸不符" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入编号' }]}>
            <Input placeholder="例如：IS-001" />
          </Form.Item>
          <Form.Item label="类型" name="kind" initialValue="risk">
            <Select options={[{ value: 'issue', label: '问题（走质量闭环）' }, { value: 'risk', label: '风险' }]} />
          </Form.Item>
          <Form.Item label="严重级别" name="severity" initialValue="medium">
            <Select options={[
              { value: 'critical', label: '致命' },
              { value: 'high', label: '高' },
              { value: 'medium', label: '中' },
              { value: 'low', label: '低' },
            ]} />
          </Form.Item>
          <Form.Item label="责任人" name="assignee_user_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择整改责任人" options={tenantUserOptions} />
          </Form.Item>
          <Form.Item label="整改期限" name="due_date">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      {projectQuery.isFetching ? (
        <Typography.Text type="secondary" className="sr-only" role="status">
          正在刷新项目详情
        </Typography.Text>
      ) : null}
    </div>
  )
}

function tenantUserLabel(
  userId: string | null | undefined,
  members: Array<{ user_id: string; user: { full_name: string; email: string } | null }>,
): string {
  if (!userId) return '—'
  const found = members.find((m) => m.user_id === userId)
  return found?.user?.full_name ?? userId
}

function TaskProgressSummary({ tasks }: { tasks: Task[] }) {
  const active = tasks.filter((t) => ['todo', 'in_progress', 'blocked'].includes(t.status)).length
  const completed = tasks.filter((t) => t.status === 'completed').length
  const total = tasks.length
  const percent = total === 0 ? 0 : Math.round((completed / total) * 100)
  return (
    <Space direction="vertical" size="small" style={{ width: '100%' }}>
      <Progress percent={percent} />
      <Typography.Text type="secondary">
        {total === 0 ? '暂无任务' : `共 ${total} 个任务，进行中/待办 ${active} 个，已完成 ${completed} 个`}
      </Typography.Text>
    </Space>
  )
}

function SetMilestoneProgress({ milestone, onSaved }: { milestone: ProjectMilestone; onSaved: () => void }) {
  const { message } = App.useApp()
  const [progress, setProgress] = useState(milestone.progress)
  const mutation = useMutation({
    mutationFn: () => updateMilestone(milestone.project_id, milestone.id, { progress }),
    onSuccess: () => {
      message.success('里程碑进度已更新')
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })
  return (
    <Space size={4}>
      <InputNumber
        min={0}
        max={100}
        value={progress}
        onChange={(value) => setProgress(Number(value) || 0)}
        size="small"
        style={{ width: 70 }}
      />
      <Button size="small" type="primary" loading={mutation.isPending} onClick={() => mutation.mutate()}>
        保存
      </Button>
    </Space>
  )
}

function TaskAction({ task, onSaved }: { task: Task; onSaved: () => void }) {
  const { message } = App.useApp()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<TransitionValues>()
  const [returnOpen, setReturnOpen] = useState(false)
  const [returnForm] = Form.useForm<{ reason: string }>()
  const mutation = useMutation({
    mutationFn: (payload: ProjectTransitionInput) => transitionTask(task.id, payload),
    onSuccess: () => {
      message.success('任务状态已更新')
      setOpen(false)
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })
  const submitMutation = useMutation({
    mutationFn: () => submitTask(task.id, { version: task.version }),
    onSuccess: () => {
      message.success('任务已提交审核')
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '提交审核失败')),
  })
  const approveMutation = useMutation({
    mutationFn: () => approveTask(task.id, { version: task.version }),
    onSuccess: () => {
      message.success('任务审核通过')
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '审核失败')),
  })
  const returnMutation = useMutation({
    mutationFn: (reason: string) => returnTask(task.id, { reason, version: task.version }),
    onSuccess: () => {
      message.success('任务已退回')
      setReturnOpen(false)
      returnForm.resetFields()
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '退回失败')),
  })
  const rules = TASK_TRANSITION_RULES
  const hasReviewActions = task.submitted_at != null || task.status === 'in_progress'
  const candidates = hasReviewActions
    ? []
    : (rules[task.status] ?? []).filter((s) => s !== task.status)
  return (
    <>
      <Space size={2} wrap>
        {task.status === 'in_progress' && !task.submitted_at ? (
          <Button size="small" type="link" loading={submitMutation.isPending} onClick={() => submitMutation.mutate()}>
            提交审核
          </Button>
        ) : null}
        {task.submitted_at ? (
          <>
            <Button size="small" type="link" loading={approveMutation.isPending} onClick={() => approveMutation.mutate()}>
              审核通过
            </Button>
            <Button size="small" type="link" danger onClick={() => setReturnOpen(true)}>
              退回
            </Button>
          </>
        ) : null}
        <Button size="small" disabled={candidates.length === 0} onClick={() => setOpen(true)}>
          变更状态
        </Button>
      </Space>
      <Modal
        title="退回任务"
        open={returnOpen}
        onCancel={() => setReturnOpen(false)}
        onOk={() => returnForm.submit()}
        confirmLoading={returnMutation.isPending}
        okText="确认退回"
        okButtonProps={{ danger: true }}
      >
        <Form form={returnForm} layout="vertical" onFinish={(v) => returnMutation.mutate(v.reason)}>
          <Form.Item name="reason" label="退回原因" rules={[{ required: true, min: 2 }]}>
            <Input.TextArea rows={3} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title="变更任务状态"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="确认"
        cancelText="取消"
        confirmLoading={mutation.isPending}
        destroyOnClose
      >
        <Form<TransitionValues> form={form} layout="vertical" onFinish={(v) => mutation.mutate({ to_status: v.to_status, reason: v.reason?.trim() || undefined })} preserve={false}>
          <Form.Item label="目标状态" name="to_status" rules={[{ required: true }]}>
            <Select options={candidates.map((s) => ({ value: s, label: taskStatus(s).label }))} />
          </Form.Item>
          <Form.Item label="说明" name="reason">
            <Input.TextArea rows={3} placeholder="受阻或完成原因" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}

function IssueAction({ issue, onSaved }: { issue: Issue; onSaved: () => void }) {
  const { message } = App.useApp()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<{ to_status: string; reason?: string; solution?: string }>()
  const mutation = useMutation({
    mutationFn: (payload: ProjectTransitionInput & { solution?: string }) =>
      transitionIssue(issue.id, { to_status: payload.to_status, reason: payload.reason?.trim() || undefined, solution: payload.solution?.trim() || undefined }),
    onSuccess: () => {
      message.success('问题状态已更新')
      setOpen(false)
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })
  // v0.4.0: task issues now flow through the dedicated quality loop tab
  // (assign → rectify → reinspect → accept → close → reopen). The generic
  // transition dialog is kept only for risk items that still use the legacy
  // issue state machine; quality issues get their actions in the 质量闭环 tab.
  const rules: Record<string, string[]> = {
    open: ['in_progress', 'resolved', 'closed'],
    in_progress: ['resolved', 'closed', 'open'],
    resolved: ['closed', 'open'],
    closed: ['open'],
  }
  const candidates =
    issue.kind === 'risk' ? (rules[issue.status] ?? []).filter((s) => s !== issue.status) : []
  return (
    <>
      <Button size="small" disabled={candidates.length === 0} onClick={() => setOpen(true)}>
        变更状态
      </Button>
      <Modal
        title="变更问题状态"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="确认"
        cancelText="取消"
        confirmLoading={mutation.isPending}
        destroyOnClose
      >
        <Form form={form} layout="vertical" onFinish={(v) => mutation.mutate(v)} preserve={false}>
          <Form.Item label="目标状态" name="to_status" rules={[{ required: true }]}>
            <Select options={candidates.map((s) => ({ value: s, label: issueStatus(s).label }))} />
          </Form.Item>
          <Form.Item label="解决方案" name="solution">
            <Input.TextArea rows={3} placeholder="解决到 resolved 时可填写整改结果" />
          </Form.Item>
          <Form.Item label="原因说明" name="reason">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
