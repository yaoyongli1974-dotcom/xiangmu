import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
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
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import { PlusOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import {
  confirmRecord,
  createRecord,
  listRecords,
  rejectRecord,
  submitRecord,
  updateRecord,
} from '../api/equipment'
import { listTasks } from '../api/tasks'
import { getProjectExecutionSummary } from '../api/workbench'
import type { ConstructionRecord, UUID } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { EvidencePanel } from '../components/EvidencePanel'
import { formatDate, formatDateTime, recordStatus } from '../utils/format'

const RECORD_TYPE_OPTIONS = [
  { value: 'install', label: '安装' },
  { value: 'positioning', label: '定位' },
  { value: 'wiring', label: '布线' },
  { value: 'test', label: '测试' },
]

const STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'recorded', label: '已记录' },
  { value: 'in_progress', label: '施工中' },
  { value: 'submitted', label: '待确认' },
  { value: 'confirmed', label: '已确认' },
  { value: 'rejected', label: '已退回' },
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
]

interface RecordFormValues {
  record_code: string
  record_date: Dayjs
  task_id?: UUID
  construction_location?: string
  content: string
  work_quantity?: number
  quantity_unit?: string
  personnel_summary?: string
  equipment_summary?: string
  weather?: string
  notes?: string
  record_type: string
  progress: number
}

export function ProjectExecutionTab({ projectId }: { projectId: UUID }) {
  const { message } = App.useApp()
  const { hasPermission } = useAuth()
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [status, setStatus] = useState<string | undefined>()
  const [createOpen, setCreateOpen] = useState(false)
  const [editing, setEditing] = useState<ConstructionRecord | null>(null)
  const [rejecting, setRejecting] = useState<ConstructionRecord | null>(null)
  const [detail, setDetail] = useState<ConstructionRecord | null>(null)
  const [form] = Form.useForm<RecordFormValues>()
  const [editForm] = Form.useForm<RecordFormValues>()
  const [rejectForm] = Form.useForm<{ reason: string }>()

  const canManage = hasPermission('construction.record.manage')
  const canConfirm = hasPermission('construction.record.confirm')

  const summaryQuery = useQuery({
    queryKey: ['project-execution-summary', projectId],
    queryFn: () => getProjectExecutionSummary(projectId),
  })

  const recordsQuery = useQuery({
    queryKey: ['construction-records', projectId, page, pageSize, status],
    queryFn: () => listRecords(projectId, { page, page_size: pageSize, status }),
  })

  const tasksQuery = useQuery({
    queryKey: ['project-tasks', projectId],
    queryFn: () => listTasks(projectId),
  })

  const taskNames = useMemo(() => {
    const map = new Map<string, string>()
    for (const task of tasksQuery.data ?? []) {
      map.set(task.id, `${task.code} ${task.name}`)
    }
    return map
  }, [tasksQuery.data])

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['construction-records', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['project-execution-summary', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['project-tasks', projectId] })
  }

  const createMutation = useMutation({
    mutationFn: ({ values, asDraft }: { values: RecordFormValues; asDraft: boolean }) =>
      createRecord(
        projectId,
        {
          record_code: values.record_code,
          record_date: values.record_date.format('YYYY-MM-DD'),
          task_id: values.task_id ?? null,
          construction_location: values.construction_location,
          content: values.content,
          work_quantity: values.work_quantity,
          quantity_unit: values.quantity_unit,
          personnel_summary: values.personnel_summary,
          equipment_summary: values.equipment_summary,
          weather: values.weather,
          notes: values.notes,
          record_type: values.record_type,
          progress: values.progress,
        },
        asDraft,
      ),
    onSuccess: (record) => {
      message.success(record.status === 'draft' ? '施工记录草稿已保存' : '施工记录已创建')
      setCreateOpen(false)
      form.resetFields()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '创建施工记录失败')),
  })

  const updateMutation = useMutation({
    mutationFn: (values: RecordFormValues) => {
      if (!editing) {
        throw new Error('未选择施工记录')
      }
      return updateRecord(editing.id, {
        record_code: values.record_code,
        record_date: values.record_date.format('YYYY-MM-DD'),
        construction_location: values.construction_location,
        content: values.content,
        work_quantity: values.work_quantity,
        quantity_unit: values.quantity_unit,
        personnel_summary: values.personnel_summary,
        equipment_summary: values.equipment_summary,
        weather: values.weather,
        notes: values.notes,
        record_type: values.record_type,
        progress: values.progress,
        version: editing.version,
      })
    },
    onSuccess: () => {
      message.success('施工记录已更新')
      setEditing(null)
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '更新施工记录失败')),
  })

  const submitMutation = useMutation({
    mutationFn: (record: ConstructionRecord) => submitRecord(record.id, record.version),
    onSuccess: () => {
      message.success('施工记录已提交确认')
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '提交施工记录失败')),
  })

  const confirmMutation = useMutation({
    mutationFn: (record: ConstructionRecord) => confirmRecord(record.id, { version: record.version }),
    onSuccess: () => {
      message.success('施工记录已确认')
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '确认施工记录失败')),
  })

  const rejectMutation = useMutation({
    mutationFn: ({ record, reason }: { record: ConstructionRecord; reason: string }) =>
      rejectRecord(record.id, { reason, version: record.version }),
    onSuccess: () => {
      message.success('施工记录已退回')
      setRejecting(null)
      rejectForm.resetFields()
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '退回施工记录失败')),
  })

  const openEdit = (record: ConstructionRecord) => {
    setEditing(record)
    editForm.setFieldsValue({
      record_code: record.record_code ?? '',
      record_date: record.record_date ? dayjs(record.record_date) : undefined,
      task_id: record.task_id ?? undefined,
      construction_location: record.construction_location ?? '',
      content: record.content,
      work_quantity: record.work_quantity ? Number(record.work_quantity) : undefined,
      quantity_unit: record.quantity_unit ?? '',
      personnel_summary: record.personnel_summary ?? '',
      equipment_summary: record.equipment_summary ?? '',
      weather: record.weather ?? '',
      notes: record.notes ?? '',
      record_type: record.record_type,
      progress: record.progress,
    } as unknown as RecordFormValues)
  }

  const editable = (record: ConstructionRecord) =>
    ['draft', 'rejected', 'recorded', 'in_progress'].includes(record.status)

  const columns = [
    {
      title: '记录编号',
      dataIndex: 'record_code',
      render: (value: string | null, record: ConstructionRecord) => value || record.id.slice(0, 8),
    },
    {
      title: '施工日期',
      dataIndex: 'record_date',
      render: (value: string | null) => formatDate(value),
    },
    {
      title: '关联任务',
      dataIndex: 'task_id',
      render: (value: UUID | null) => (value ? taskNames.get(value) ?? value.slice(0, 8) : '—'),
    },
    { title: '施工部位', dataIndex: 'construction_location', render: (v: string | null) => v || '—' },
    { title: '施工内容', dataIndex: 'content', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      render: (value: string) => {
        const meta = recordStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '提交 / 确认',
      key: 'trace',
      render: (_: unknown, record: ConstructionRecord) => (
        <Space direction="vertical" size={0}>
          <Typography.Text type="secondary">
            提交 {formatDateTime(record.submitted_at)}
          </Typography.Text>
          <Typography.Text type="secondary">
            确认 {formatDateTime(record.reviewed_at)}
          </Typography.Text>
        </Space>
      ),
    },
    {
      title: '操作',
      key: 'actions',
      width: 260,
      render: (_: unknown, record: ConstructionRecord) => (
        <Space wrap size={4}>
          <Button size="small" type="link" onClick={() => setDetail(record)}>
            详情 / 证据
          </Button>
          {canManage && editable(record) ? (
            <Button size="small" type="link" onClick={() => openEdit(record)}>
              编辑
            </Button>
          ) : null}
          {canManage && ['draft', 'rejected', 'recorded', 'in_progress'].includes(record.status) ? (
            <Button
              size="small"
              type="link"
              loading={submitMutation.isPending}
              onClick={() => submitMutation.mutate(record)}
            >
              提交
            </Button>
          ) : null}
          {canConfirm && record.status === 'submitted' ? (
            <>
              <Button
                size="small"
                type="link"
                loading={confirmMutation.isPending}
                onClick={() => confirmMutation.mutate(record)}
              >
                确认
              </Button>
              <Button size="small" type="link" danger onClick={() => setRejecting(record)}>
                退回
              </Button>
            </>
          ) : null}
        </Space>
      ),
    },
  ]

  const recordFormFields = (
    <>
      <Row gutter={12}>
        <Col span={8}>
          <Form.Item name="record_code" label="记录编号" rules={[{ required: true, max: 64 }]}>
            <Input placeholder="如 SR-2026-001" />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="record_date" label="施工日期" rules={[{ required: true }]}>
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="task_id" label="关联任务">
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              options={(tasksQuery.data ?? []).map((task) => ({
                value: task.id,
                label: `${task.code} ${task.name}`,
              }))}
            />
          </Form.Item>
        </Col>
      </Row>
      <Row gutter={12}>
        <Col span={8}>
          <Form.Item name="record_type" label="记录类型" rules={[{ required: true }]}>
            <Select options={RECORD_TYPE_OPTIONS} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="progress" label="完成进度">
            <InputNumber min={0} max={100} style={{ width: '100%' }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="construction_location" label="施工部位">
            <Input maxLength={255} />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name="content" label="施工内容" rules={[{ required: true, max: 2000 }]}>
        <Input.TextArea rows={3} />
      </Form.Item>
      <Row gutter={12}>
        <Col span={8}>
          <Form.Item name="work_quantity" label="施工数量">
            <InputNumber min={0} step={0.01} style={{ width: '100%' }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="quantity_unit" label="单位">
            <Input maxLength={32} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item name="weather" label="天气">
            <Input maxLength={64} />
          </Form.Item>
        </Col>
      </Row>
      <Row gutter={12}>
        <Col span={12}>
          <Form.Item name="personnel_summary" label="人员情况">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item name="equipment_summary" label="设备情况">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name="notes" label="备注">
        <Input.TextArea rows={2} maxLength={1000} />
      </Form.Item>
    </>
  )

  if (summaryQuery.isLoading) {
    return <LoadingBlock tip="正在加载施工执行数据" />
  }
  if (summaryQuery.isError) {
    return <ErrorState title="施工执行数据加载失败" error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />
  }

  const summary = summaryQuery.data
  const records = recordsQuery.data

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {summary ? (
        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="任务总数" value={summary.tasks.total} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="进行中任务" value={summary.tasks.in_progress} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="待执行任务" value={summary.tasks.pending} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic
                title="逾期任务"
                value={summary.tasks.overdue}
                valueStyle={summary.tasks.overdue > 0 ? { color: '#cf1322' } : undefined}
              />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="施工记录总数" value={summary.records.total} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="已确认记录" value={summary.records.confirmed} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="待整改质量问题" value={summary.issues.awaiting_rectification} />
            </Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small">
              <Statistic title="待复检质量问题" value={summary.issues.awaiting_reinspection} />
            </Card>
          </Col>
        </Row>
      ) : null}

      <Card
        size="small"
        title="施工记录"
        extra={
          <Space>
            <Select
              allowClear
              placeholder="按状态筛选"
              style={{ width: 140 }}
              options={STATUS_OPTIONS}
              value={status}
              onChange={(value) => {
                setStatus(value)
                setPage(1)
              }}
            />
            {canManage ? (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  form.setFieldsValue({ record_type: 'install', progress: 0 } as unknown as RecordFormValues)
                  setCreateOpen(true)
                }}
              >
                新建施工记录
              </Button>
            ) : null}
          </Space>
        }
      >
        {recordsQuery.isError ? (
          <ErrorState title="施工记录加载失败" error={recordsQuery.error} onRetry={() => void recordsQuery.refetch()} />
        ) : records && records.items.length === 0 ? (
          <EmptyState description="暂无施工记录，创建施工记录后将出现在这里。" />
        ) : (
          <Table
            rowKey="id"
            size="small"
            loading={recordsQuery.isLoading}
            dataSource={records?.items ?? []}
            columns={columns}
            scroll={{ x: 960 }}
            pagination={{
              current: records?.page ?? page,
              pageSize: records?.page_size ?? pageSize,
              total: records?.total ?? 0,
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
        title="新建施工记录"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        width={860}
        footer={[
          <Button key="cancel" onClick={() => setCreateOpen(false)}>
            取消
          </Button>,
          <Button
            key="draft"
            loading={createMutation.isPending}
            onClick={() => form.validateFields().then((values) => createMutation.mutate({ values, asDraft: true }))}
          >
            保存草稿
          </Button>,
          <Button
            key="submit"
            type="primary"
            loading={createMutation.isPending}
            onClick={() => form.validateFields().then((values) => createMutation.mutate({ values, asDraft: false }))}
          >
            创建并提交
          </Button>,
        ]}
      >
        <Form form={form} layout="vertical" initialValues={{ record_type: 'install', progress: 0 }}>
          {recordFormFields}
        </Form>
      </Modal>

      <Modal
        title="编辑施工记录"
        open={editing !== null}
        onCancel={() => setEditing(null)}
        width={860}
        onOk={() => editForm.submit()}
        confirmLoading={updateMutation.isPending}
        okText="保存"
      >
        <Form form={editForm} layout="vertical" onFinish={(values) => updateMutation.mutate(values)}>
          {recordFormFields}
        </Form>
      </Modal>

      <Modal
        title="退回施工记录"
        open={rejecting !== null}
        onCancel={() => setRejecting(null)}
        onOk={() => rejectForm.submit()}
        confirmLoading={rejectMutation.isPending}
        okText="确认退回"
        okButtonProps={{ danger: true }}
      >
        <Form form={rejectForm} layout="vertical" onFinish={(values) => {
          if (rejecting) {
            rejectMutation.mutate({ record: rejecting, reason: values.reason })
          }
        }}>
          <Form.Item name="reason" label="退回原因" rules={[{ required: true, min: 2 }]}>
            <Input.TextArea rows={3} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={detail ? `施工记录 ${detail.record_code ?? detail.id.slice(0, 8)}` : '施工记录'}
        open={detail !== null}
        onClose={() => setDetail(null)}
        width={560}
      >
        {detail ? (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="状态">
                <Tag color={recordStatus(detail.status).color}>{recordStatus(detail.status).label}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="施工日期">{formatDate(detail.record_date)}</Descriptions.Item>
              <Descriptions.Item label="施工部位">{detail.construction_location ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="施工内容">{detail.content}</Descriptions.Item>
              <Descriptions.Item label="数量">
                {detail.work_quantity ?? '—'} {detail.quantity_unit ?? ''}
              </Descriptions.Item>
              <Descriptions.Item label="人员情况">{detail.personnel_summary ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="设备情况">{detail.equipment_summary ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="备注">{detail.notes ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="提交时间">{formatDateTime(detail.submitted_at)}</Descriptions.Item>
              <Descriptions.Item label="确认时间">{formatDateTime(detail.reviewed_at)}</Descriptions.Item>
            </Descriptions>
            <EvidencePanel
              projectId={projectId}
              entityType="construction_record"
              entityId={detail.id}
              canManage={canManage}
            />
          </Space>
        ) : (
          <Empty />
        )}
      </Drawer>
    </Space>
  )
}
