import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  DatePicker,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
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
import dayjs from 'dayjs'
import { PlusOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import {
  acceptIssue,
  assignIssue,
  createIssue,
  listIssueHistory,
  listIssuesPage,
  listRectifications,
  listReinspections,
  reopenIssue,
  startRectification,
  submitRectification,
  submitReinspection,
} from '../api/issues'
import { listTenantMemberships } from '../api/members'
import { getProjectExecutionSummary } from '../api/workbench'
import type { Issue, UUID } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { EvidencePanel } from '../components/EvidencePanel'
import {
  formatDate,
  formatDateTime,
  issueSeverity,
  issueStatus,
  issueTypeLabel,
} from '../utils/format'

const ISSUE_TYPE_OPTIONS = [
  { value: 'construction', label: '施工问题' },
  { value: 'installation', label: '安装问题' },
  { value: 'equipment', label: '设备问题' },
  { value: 'document', label: '资料问题' },
  { value: 'other', label: '其他' },
]

const SEVERITY_OPTIONS = [
  { value: 'critical', label: '致命' },
  { value: 'high', label: '高' },
  { value: 'medium', label: '中' },
  { value: 'low', label: '低' },
]

const QUALITY_STATUS_OPTIONS = [
  { value: 'open', label: '待整改' },
  { value: 'assigned', label: '已指派' },
  { value: 'rectifying', label: '整改中' },
  { value: 'submitted_for_reinspection', label: '待复检' },
  { value: 'rejected', label: '复检退回' },
  { value: 'accepted', label: '复检通过' },
  { value: 'closed', label: '已关闭' },
]

interface CreateValues {
  code: string
  title: string
  description?: string
  issue_type: string
  severity: string
  location?: string
  task_id?: UUID
  rectification_deadline?: Dayjs
}

interface AssignValues {
  assignee_user_id: UUID
  rectification_deadline?: Dayjs
  reason?: string
}

interface RectifyValues {
  description: string
  evidence_note?: string
}

interface ReinspectValues {
  result: 'passed' | 'rejected'
  opinion?: string
  reject_reason?: string
}

interface AcceptValues {
  acceptance_result?: string
  reason?: string
}

interface ReopenValues {
  reason: string
}

type ModalKind = 'assign' | 'rectify' | 'reinspect' | 'accept' | 'reopen' | null

export function ProjectQualityTab({ projectId }: { projectId: UUID }) {
  const { message } = App.useApp()
  const { hasPermission, tenant } = useAuth()
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [statusFilter, setStatusFilter] = useState<string | undefined>()
  const [createOpen, setCreateOpen] = useState(false)
  const [selected, setSelected] = useState<Issue | null>(null)
  const [modal, setModal] = useState<ModalKind>(null)
  const [detail, setDetail] = useState<Issue | null>(null)
  const [createForm] = Form.useForm<CreateValues>()
  const [assignForm] = Form.useForm<AssignValues>()
  const [rectifyForm] = Form.useForm<RectifyValues>()
  const [reinspectForm] = Form.useForm<ReinspectValues>()
  const [acceptForm] = Form.useForm<AcceptValues>()
  const [reopenForm] = Form.useForm<ReopenValues>()

  const canManage = hasPermission('project.issue.manage')
  const canAssign = hasPermission('quality.issue.assign')
  const canRectify = hasPermission('quality.issue.rectify')
  const canReinspect = hasPermission('quality.issue.reinspect')
  const canAccept = hasPermission('quality.issue.accept')
  const canReopen = hasPermission('quality.issue.reopen')

  const summaryQuery = useQuery({
    queryKey: ['project-execution-summary', projectId],
    queryFn: () => getProjectExecutionSummary(projectId),
  })

  const issuesQuery = useQuery({
    queryKey: ['project-quality-issues', projectId, page, pageSize, statusFilter],
    queryFn: () => listIssuesPage(projectId, { page, page_size: pageSize, status: statusFilter, kind: 'issue' }),
  })

  const membersQuery = useQuery({
    queryKey: ['tenant-memberships', tenant?.id],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id),
  })

  const memberNames = useMemo(() => {
    const map = new Map<string, string>()
    for (const member of membersQuery.data?.items ?? []) {
      const name = member.user?.full_name || member.user?.email || member.user_id
      map.set(member.user_id, name)
    }
    return map
  }, [membersQuery.data])

  const historyQuery = useQuery({
    queryKey: ['issue-history', detail?.id],
    queryFn: () => listIssueHistory(detail!.id),
    enabled: detail !== null,
  })

  const rectificationsQuery = useQuery({
    queryKey: ['issue-rectifications', detail?.id],
    queryFn: () => listRectifications(detail!.id),
    enabled: detail !== null,
  })

  const reinspectionsQuery = useQuery({
    queryKey: ['issue-reinspections', detail?.id],
    queryFn: () => listReinspections(detail!.id),
    enabled: detail !== null,
  })

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['project-quality-issues', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['project-execution-summary', projectId] })
    if (detail) {
      void queryClient.invalidateQueries({ queryKey: ['issue-history', detail.id] })
      void queryClient.invalidateQueries({ queryKey: ['issue-rectifications', detail.id] })
      void queryClient.invalidateQueries({ queryKey: ['issue-reinspections', detail.id] })
    }
  }

  const closeModal = () => {
    setModal(null)
    setSelected(null)
    assignForm.resetFields()
    rectifyForm.resetFields()
    reinspectForm.resetFields()
    acceptForm.resetFields()
    reopenForm.resetFields()
  }

  const createMutation = useMutation({
    mutationFn: (values: CreateValues) =>
      createIssue(projectId, {
        code: values.code,
        title: values.title,
        description: values.description,
        issue_type: values.issue_type,
        severity: values.severity,
        location: values.location,
        task_id: values.task_id ?? null,
        rectification_deadline: values.rectification_deadline?.format('YYYY-MM-DD') ?? null,
        kind: 'issue',
      }),
    onSuccess: () => {
      message.success('质量问题已创建')
      setCreateOpen(false)
      createForm.resetFields()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '创建质量问题失败')),
  })

  const assignMutation = useMutation({
    mutationFn: (values: AssignValues) =>
      assignIssue(selected!.id, {
        assignee_user_id: values.assignee_user_id,
        rectification_deadline: values.rectification_deadline?.format('YYYY-MM-DD') ?? null,
        reason: values.reason,
      }),
    onSuccess: () => {
      message.success('整改责任人已指派')
      closeModal()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '指派失败')),
  })

  const startMutation = useMutation({
    mutationFn: (issue: Issue) => startRectification(issue.id),
    onSuccess: () => {
      message.success('已开始整改')
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '开始整改失败')),
  })

  const rectifyMutation = useMutation({
    mutationFn: (values: RectifyValues) =>
      submitRectification(selected!.id, {
        description: values.description,
        evidence_note: values.evidence_note,
      }),
    onSuccess: () => {
      message.success('整改已提交复检')
      closeModal()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '提交整改失败')),
  })

  const reinspectMutation = useMutation({
    mutationFn: (values: ReinspectValues) =>
      submitReinspection(selected!.id, {
        result: values.result,
        opinion: values.opinion,
        reject_reason: values.reject_reason,
      }),
    onSuccess: (_result, values) => {
      message.success(values.result === 'passed' ? '复检通过' : '复检退回，需重新整改')
      closeModal()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '复检失败')),
  })

  const acceptMutation = useMutation({
    mutationFn: (values: AcceptValues) =>
      acceptIssue(selected!.id, {
        acceptance_result: values.acceptance_result,
        reason: values.reason,
      }),
    onSuccess: () => {
      message.success('质量问题已验收关闭')
      closeModal()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '验收关闭失败')),
  })

  const reopenMutation = useMutation({
    mutationFn: (values: ReopenValues) => reopenIssue(selected!.id, { reason: values.reason }),
    onSuccess: () => {
      message.success('质量问题已重新打开')
      closeModal()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '重新打开失败')),
  })

  const openModal = (kind: ModalKind, issue: Issue) => {
    setSelected(issue)
    setModal(kind)
    if (kind === 'assign') {
      assignForm.setFieldsValue({
        assignee_user_id: issue.assignee_user_id ?? undefined,
        rectification_deadline: issue.rectification_deadline
          ? dayjs(issue.rectification_deadline)
          : undefined,
      } as unknown as AssignValues)
    }
    if (kind === 'reinspect') {
      reinspectForm.setFieldsValue({ result: 'passed' } as ReinspectValues)
    }
    if (kind === 'accept') {
      acceptForm.setFieldsValue({ acceptance_result: issue.acceptance_result ?? '验收合格' })
    }
  }

  const issues = issuesQuery.data?.items ?? []

  const columns = [
    { title: '编号', dataIndex: 'code', width: 130 },
    { title: '问题', dataIndex: 'title', ellipsis: true },
    {
      title: '类型',
      dataIndex: 'issue_type',
      width: 110,
      render: (value: string) => issueTypeLabel(value),
    },
    {
      title: '严重程度',
      dataIndex: 'severity',
      width: 100,
      render: (value: string) => {
        const meta = issueSeverity(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (value: string) => {
        const meta = issueStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '整改责任人',
      dataIndex: 'assignee_user_id',
      width: 120,
      render: (value: UUID | null) => (value ? memberNames.get(value) ?? value.slice(0, 8) : '—'),
    },
    {
      title: '整改期限',
      dataIndex: 'rectification_deadline',
      width: 120,
      render: (value: string | null, issue: Issue) => {
        const overdue =
          value &&
          !['accepted', 'closed'].includes(issue.status) &&
          dayjs(value).isBefore(dayjs(), 'day')
        return <Typography.Text type={overdue ? 'danger' : undefined}>{formatDate(value)}</Typography.Text>
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 280,
      render: (_: unknown, issue: Issue) => (
        <Space wrap size={2}>
          <Button size="small" type="link" onClick={() => setDetail(issue)}>
            闭环详情
          </Button>
          {canAssign && issue.status === 'open' ? (
            <Button size="small" type="link" onClick={() => openModal('assign', issue)}>
              指派整改
            </Button>
          ) : null}
          {canAssign && issue.status === 'assigned' ? (
            <Button size="small" type="link" onClick={() => openModal('assign', issue)}>
              改派
            </Button>
          ) : null}
          {canRectify && issue.status === 'assigned' ? (
            <Button
              size="small"
              type="link"
              loading={startMutation.isPending}
              onClick={() => startMutation.mutate(issue)}
            >
              开始整改
            </Button>
          ) : null}
          {canRectify && ['assigned', 'rectifying', 'rejected'].includes(issue.status) ? (
            <Button size="small" type="link" onClick={() => openModal('rectify', issue)}>
              提交整改
            </Button>
          ) : null}
          {canReinspect && issue.status === 'submitted_for_reinspection' ? (
            <Button size="small" type="link" onClick={() => openModal('reinspect', issue)}>
              复检
            </Button>
          ) : null}
          {canAccept && issue.status === 'accepted' ? (
            <Button size="small" type="link" onClick={() => openModal('accept', issue)}>
              验收关闭
            </Button>
          ) : null}
          {canReopen && issue.status === 'closed' ? (
            <Button size="small" type="link" danger onClick={() => openModal('reopen', issue)}>
              重新打开
            </Button>
          ) : null}
        </Space>
      ),
    },
  ]

  const timelineItems = useMemo(() => {
    const raw: Array<{ at: string; color: string; children: string }> = []
    for (const item of historyQuery.data ?? []) {
      raw.push({
        at: item.created_at,
        color: 'blue',
        children: `状态 ${item.from_status ?? '—'} → ${item.to_status}${
          item.reason ? `：${item.reason}` : ''
        }（${formatDateTime(item.created_at)}）`,
      })
    }
    for (const item of rectificationsQuery.data ?? []) {
      raw.push({
        at: item.submitted_at,
        color: 'orange',
        children: `第 ${item.seq} 次整改提交：${item.description}${
          item.evidence_note ? `；证据说明：${item.evidence_note}` : ''
        }（${formatDateTime(item.submitted_at)}）`,
      })
    }
    for (const item of reinspectionsQuery.data ?? []) {
      raw.push({
        at: item.inspected_at,
        color: item.result === 'passed' ? 'green' : 'red',
        children: `复检${item.result === 'passed' ? '通过' : '退回'}${
          item.opinion ? `：${item.opinion}` : ''
        }${item.reject_reason ? `；退回原因：${item.reject_reason}` : ''}（${formatDateTime(
          item.inspected_at,
        )}）`,
      })
    }
    return raw
      .sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0))
      .map((item, index) => ({ key: index, color: item.color, children: item.children }))
  }, [historyQuery.data, rectificationsQuery.data, reinspectionsQuery.data])

  const summary = summaryQuery.data

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {summary ? (
        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="质量问题总数" value={summary.issues.total} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="待整改" value={summary.issues.awaiting_rectification} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="待复检" value={summary.issues.awaiting_reinspection} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic
                title="逾期整改"
                value={summary.issues.overdue_rectification}
                valueStyle={
                  summary.issues.overdue_rectification > 0 ? { color: '#cf1322' } : undefined
                }
              />
            </Card>
          </Col>
        </Row>
      ) : null}

      <Card
        size="small"
        title="质量问题闭环"
        extra={
          <Space>
            <Select
              allowClear
              placeholder="按状态筛选"
              style={{ width: 150 }}
              options={QUALITY_STATUS_OPTIONS}
              value={statusFilter}
              onChange={(value) => {
                setStatusFilter(value)
                setPage(1)
              }}
            />
            {canManage ? (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  createForm.setFieldsValue({ issue_type: 'construction', severity: 'medium' } as unknown as CreateValues)
                  setCreateOpen(true)
                }}
              >
                登记质量问题
              </Button>
            ) : null}
          </Space>
        }
      >
        {issuesQuery.isError ? (
          <ErrorState title="质量问题加载失败" error={issuesQuery.error} onRetry={() => void issuesQuery.refetch()} />
        ) : issues.length === 0 ? (
          <EmptyState description="暂无质量问题，登记后可跟踪整改与复检闭环。" />
        ) : (
          <Table
            rowKey="id"
            size="small"
            loading={issuesQuery.isLoading}
            dataSource={issues}
            columns={columns}
            scroll={{ x: 1080 }}
            pagination={{
              current: page,
              pageSize,
              total: issuesQuery.data?.total ?? 0,
              showSizeChanger: true,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage)
                setPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>

      <Modal
        title="登记质量问题"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createMutation.isPending}
        width={720}
        okText="创建"
      >
        <Form
          form={createForm}
          layout="vertical"
          initialValues={{ issue_type: 'construction', severity: 'medium' }}
          onFinish={(values) => createMutation.mutate(values)}
        >
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="code" label="问题编号" rules={[{ required: true, max: 64 }]}>
                <Input placeholder="如 QI-2026-001" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="issue_type" label="问题类型" rules={[{ required: true }]}>
                <Select options={ISSUE_TYPE_OPTIONS} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="severity" label="严重程度" rules={[{ required: true }]}>
                <Select options={SEVERITY_OPTIONS} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="title" label="问题标题" rules={[{ required: true, max: 200 }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description" label="问题描述" rules={[{ max: 4000 }]}>
            <Input.TextArea rows={3} />
          </Form.Item>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="location" label="问题位置">
                <Input maxLength={255} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="rectification_deadline" label="整改期限">
                <DatePicker style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>

      <Modal
        title="指派整改责任人"
        open={modal === 'assign'}
        onCancel={closeModal}
        onOk={() => assignForm.submit()}
        confirmLoading={assignMutation.isPending}
        okText="确认指派"
      >
        <Form form={assignForm} layout="vertical" onFinish={(values) => assignMutation.mutate(values)}>
          <Form.Item name="assignee_user_id" label="整改责任人" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={(membersQuery.data?.items ?? []).map((member) => ({
                value: member.user_id,
                label: member.user?.full_name || member.user?.email || member.user_id,
              }))}
            />
          </Form.Item>
          <Form.Item name="rectification_deadline" label="整改期限">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="reason" label="指派说明">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="提交整改"
        open={modal === 'rectify'}
        onCancel={closeModal}
        onOk={() => rectifyForm.submit()}
        confirmLoading={rectifyMutation.isPending}
        okText="提交复检"
      >
        <Form form={rectifyForm} layout="vertical" onFinish={(values) => rectifyMutation.mutate(values)}>
          <Form.Item name="description" label="整改说明" rules={[{ required: true, min: 2, max: 2000 }]}>
            <Input.TextArea rows={4} />
          </Form.Item>
          <Form.Item name="evidence_note" label="整改证据说明">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
          <Typography.Text type="secondary">
            提交后可在问题详情中上传整改前后照片等施工证据。
          </Typography.Text>
        </Form>
      </Modal>

      <Modal
        title="质量复检"
        open={modal === 'reinspect'}
        onCancel={closeModal}
        onOk={() => reinspectForm.submit()}
        confirmLoading={reinspectMutation.isPending}
        okText="提交复检结果"
      >
        <Form
          form={reinspectForm}
          layout="vertical"
          initialValues={{ result: 'passed' }}
          onFinish={(values) => reinspectMutation.mutate(values)}
        >
          <Form.Item name="result" label="复检结果" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'passed', label: '通过' },
                { value: 'rejected', label: '不通过，退回整改' },
              ]}
            />
          </Form.Item>
          <Form.Item name="opinion" label="复检意见">
            <Input.TextArea rows={2} maxLength={1000} />
          </Form.Item>
          <Form.Item
            noStyle
            shouldUpdate={(prev, next) => prev.result !== next.result}
          >
            {({ getFieldValue }) =>
              getFieldValue('result') === 'rejected' ? (
                <Form.Item
                  name="reject_reason"
                  label="退回原因"
                  rules={[{ required: true, min: 2 }]}
                >
                  <Input.TextArea rows={2} maxLength={500} />
                </Form.Item>
              ) : null
            }
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="验收关闭"
        open={modal === 'accept'}
        onCancel={closeModal}
        onOk={() => acceptForm.submit()}
        confirmLoading={acceptMutation.isPending}
        okText="验收并关闭"
      >
        <Form form={acceptForm} layout="vertical" onFinish={(values) => acceptMutation.mutate(values)}>
          <Form.Item name="acceptance_result" label="验收结论" rules={[{ required: true }]}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item name="reason" label="验收说明">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="重新打开质量问题"
        open={modal === 'reopen'}
        onCancel={closeModal}
        onOk={() => reopenForm.submit()}
        confirmLoading={reopenMutation.isPending}
        okText="确认重新打开"
        okButtonProps={{ danger: true }}
      >
        <Form form={reopenForm} layout="vertical" onFinish={(values) => reopenMutation.mutate(values)}>
          <Form.Item name="reason" label="重新打开原因" rules={[{ required: true, min: 2 }]}>
            <Input.TextArea rows={3} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={detail ? `质量问题 ${detail.code}` : '质量问题'}
        open={detail !== null}
        onClose={() => setDetail(null)}
        width={640}
      >
        {detail ? (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Descriptions column={2} size="small" bordered>
              <Descriptions.Item label="标题" span={2}>
                {detail.title}
              </Descriptions.Item>
              <Descriptions.Item label="状态">
                <Tag color={issueStatus(detail.status).color}>{issueStatus(detail.status).label}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="严重程度">
                <Tag color={issueSeverity(detail.severity).color}>
                  {issueSeverity(detail.severity).label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="类型">{issueTypeLabel(detail.issue_type)}</Descriptions.Item>
              <Descriptions.Item label="位置">{detail.location ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="整改责任人">
                {detail.assignee_user_id
                  ? memberNames.get(detail.assignee_user_id) ?? detail.assignee_user_id.slice(0, 8)
                  : '—'}
              </Descriptions.Item>
              <Descriptions.Item label="整改期限">
                {formatDate(detail.rectification_deadline)}
              </Descriptions.Item>
              <Descriptions.Item label="验收结论" span={2}>
                {detail.acceptance_result ?? '—'}
              </Descriptions.Item>
              <Descriptions.Item label="问题描述" span={2}>
                {detail.description ?? '—'}
              </Descriptions.Item>
            </Descriptions>

            <Card size="small" title="闭环时间线">
              {timelineItems.length === 0 ? (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无闭环记录" />
              ) : (
                <Timeline items={timelineItems} />
              )}
            </Card>

            <EvidencePanel
              projectId={projectId}
              entityType="quality_issue"
              entityId={detail.id}
              canManage={hasPermission('evidence.manage')}
              kinds={[
                { value: 'site_photo', label: '现场照片' },
                { value: 'before_photo', label: '整改前照片' },
                { value: 'after_photo', label: '整改后照片' },
                { value: 'reinspection_photo', label: '复检照片' },
                { value: 'acceptance_doc', label: '验收附件' },
                { value: 'other', label: '其他证据' },
              ]}
            />
          </Space>
        ) : (
          <Empty />
        )}
      </Drawer>

      <Modal
        title="加载质量问题"
        open={summaryQuery.isLoading}
        footer={null}
        closable={false}
      >
        <LoadingBlock tip="正在加载质量数据" />
      </Modal>
      {summaryQuery.isError ? (
        <Alert type="error" message={`质量统计加载失败：${errorMessage(summaryQuery.error)}`} />
      ) : null}
    </Space>
  )
}
