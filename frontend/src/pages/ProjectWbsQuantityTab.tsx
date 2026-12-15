import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tree,
  Typography,
} from 'antd'
import type { DataNode } from 'antd/es/tree'
import { PlusOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import {
  archiveWbsNode,
  createWbsNode,
  getWbsTree,
  moveWbsNode,
  updateWbsNode,
} from '../api/wbs'
import {
  approveQuantity,
  confirmQuantityProgress,
  createQuantity,
  listQuantities,
  listQuantityProgress,
  rejectQuantityProgress,
  submitQuantityProgress,
  updateQuantity,
} from '../api/quantity'
import type {
  QuantityItem,
  QuantityProgressEntry,
  WbsTreeNode,
  UUID,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { formatDateTime, quantityStatus, quantityProgressStatus } from '../utils/format'

const NODE_TYPE_OPTIONS = [
  { value: 'phase', label: '阶段' },
  { value: 'building', label: '单体/楼栋' },
  { value: 'floor', label: '楼层' },
  { value: 'area', label: '区域' },
  { value: 'work_package', label: '工作包' },
  { value: 'other', label: '其他' },
]

const UNIT_OPTIONS = [
  { value: 'm', label: '米 (m)' },
  { value: 'm2', label: '平方米 (m2)' },
  { value: 'm3', label: '立方米 (m3)' },
  { value: 'km', label: '千米 (km)' },
  { value: 'kg', label: '千克 (kg)' },
  { value: 't', label: '吨 (t)' },
  { value: 'set', label: '套 (set)' },
  { value: 'point', label: '点位 (point)' },
  { value: 'pcs', label: '件 (pcs)' },
  { value: 'lot', label: '批 (lot)' },
  { value: 'day', label: '工日 (day)' },
  { value: 'hour', label: '工时 (hour)' },
  { value: 'unit', label: '单位 (unit)' },
]

interface WbsFormValues {
  parent_id?: string
  code: string
  name: string
  node_type: string
  description?: string
  sort_order?: number
}

interface QuantityFormValues {
  wbs_node_id?: string
  code: string
  name: string
  specification?: string
  unit: string
  planned_quantity: number
}

function toTreeData(nodes: WbsTreeNode[], projectId: UUID): DataNode[] {
  return nodes.map((node) => ({
    key: node.id,
    title: `${node.name}（${node.code}）${node.status === 'archived' ? ' · 已归档' : ''}`,
    children: toTreeData(node.children ?? [], projectId),
  }))
}

function findNode(nodes: WbsTreeNode[], id: UUID): WbsTreeNode | null {
  for (const node of nodes) {
    if (node.id === id) return node
    const hit = findNode(node.children ?? [], id)
    if (hit) return hit
  }
  return null
}

export function ProjectWbsQuantityTab({ projectId }: { projectId: UUID }) {
  const { message } = App.useApp()
  const { hasPermission } = useAuth()
  const queryClient = useQueryClient()
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [wbsModalOpen, setWbsModalOpen] = useState(false)
  const [editingNode, setEditingNode] = useState<WbsTreeNode | null>(null)
  const [moveNode, setMoveNode] = useState<WbsTreeNode | null>(null)
  const [wbsForm] = Form.useForm<WbsFormValues>()
  const [moveForm] = Form.useForm<{ parent_id?: string; reason?: string }>()

  const [quantityPage, setQuantityPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState<string | undefined>()
  const [quantityModalOpen, setQuantityModalOpen] = useState(false)
  const [editingQuantity, setEditingQuantity] = useState<QuantityItem | null>(null)
  const [progressPage, setProgressPage] = useState(1)
  const [progressModalOpen, setProgressModalOpen] = useState(false)
  const [rejectingEntry, setRejectingEntry] = useState<QuantityProgressEntry | null>(null)
  const [quantityForm] = Form.useForm<QuantityFormValues>()
  const [progressForm] = Form.useForm<{ quantity_id: string; quantity: number; note?: string }>()
  const [rejectForm] = Form.useForm<{ note: string }>()

  const canManageWbs = hasPermission('wbs.manage')
  const canManageQuantity = hasPermission('quantity.manage')
  const canApproveQuantity = hasPermission('quantity.approve')

  const treeQuery = useQuery({
    queryKey: ['wbs-tree', projectId],
    queryFn: () => getWbsTree(projectId),
  })

  const quantitiesQuery = useQuery({
    queryKey: ['quantities', projectId, quantityPage, statusFilter],
    queryFn: () => listQuantities(projectId, { page: quantityPage, page_size: 10, status: statusFilter }),
  })

  const progressQuery = useQuery({
    queryKey: ['quantity-progress', projectId, progressPage],
    queryFn: () => listQuantityProgress(projectId, { page: progressPage, page_size: 10 }),
  })

  const flatWbs = useMemo(() => {
    const result: WbsTreeNode[] = []
    const walk = (nodes: WbsTreeNode[]) => {
      for (const node of nodes) {
        result.push(node)
        walk(node.children ?? [])
      }
    }
    walk(treeQuery.data ?? [])
    return result
  }, [treeQuery.data])

  const parentOptions = useMemo(
    () =>
      flatWbs
        .filter((n) => n.status === 'active')
        .map((n) => ({ value: n.id, label: `${n.code} ${n.name}` })),
    [flatWbs],
  )

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['wbs-tree', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['quantities', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['quantity-progress', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['project-tasks', projectId] })
  }

  const createWbsMutation = useMutation({
    mutationFn: (values: WbsFormValues) =>
      createWbsNode(projectId, {
        parent_id: values.parent_id || null,
        code: values.code,
        name: values.name,
        node_type: values.node_type,
        description: values.description || null,
        sort_order: values.sort_order,
      }),
    onSuccess: () => {
      message.success('节点已创建')
      setWbsModalOpen(false)
      wbsForm.resetFields()
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '创建失败')),
  })

  const updateWbsMutation = useMutation({
    mutationFn: ({ id, values }: { id: string; values: WbsFormValues }) =>
      updateWbsNode(id, {
        name: values.name,
        description: values.description || null,
        sort_order: values.sort_order,
        version: editingNode?.version,
      }),
    onSuccess: () => {
      message.success('节点已更新')
      setEditingNode(null)
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })

  const moveWbsMutation = useMutation({
    mutationFn: ({ id, values }: { id: string; values: { parent_id?: string; reason?: string } }) =>
      moveWbsNode(id, {
        parent_id: values.parent_id || null,
        reason: values.reason || null,
        version: moveNode?.version,
      }),
    onSuccess: () => {
      message.success('节点已移动')
      setMoveNode(null)
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '移动失败')),
  })

  const archiveWbsMutation = useMutation({
    mutationFn: (node: WbsTreeNode) => archiveWbsNode(node.id, { version: node.version }),
    onSuccess: () => {
      message.success('节点已归档')
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '归档失败')),
  })

  const createQuantityMutation = useMutation({
    mutationFn: (values: QuantityFormValues) =>
      createQuantity(projectId, {
        wbs_node_id: values.wbs_node_id || null,
        code: values.code,
        name: values.name,
        specification: values.specification || null,
        unit: values.unit,
        planned_quantity: String(values.planned_quantity),
      }),
    onSuccess: () => {
      message.success('工程量已创建')
      setQuantityModalOpen(false)
      quantityForm.resetFields()
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '创建失败')),
  })

  const updateQuantityMutation = useMutation({
    mutationFn: ({ id, values }: { id: string; values: QuantityFormValues }) =>
      updateQuantity(id, {
        name: values.name,
        specification: values.specification || null,
        unit: values.unit,
        planned_quantity: String(values.planned_quantity),
        wbs_node_id: values.wbs_node_id || null,
        version: editingQuantity?.version,
        reason: '界面调整',
      }),
    onSuccess: () => {
      message.success('工程量已更新')
      setEditingQuantity(null)
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })

  const approveQuantityMutation = useMutation({
    mutationFn: (item: QuantityItem) => approveQuantity(item.id, { version: item.version }),
    onSuccess: () => {
      message.success('工程量已审核批准')
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '审核失败')),
  })

  const submitProgressMutation = useMutation({
    mutationFn: (values: { quantity_id: string; quantity: number; note?: string }) =>
      submitQuantityProgress(projectId, {
        quantity_id: values.quantity_id,
        quantity: String(values.quantity),
        note: values.note || null,
      }),
    onSuccess: () => {
      message.success('完成量已申报，待确认')
      setProgressModalOpen(false)
      progressForm.resetFields()
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '申报失败')),
  })

  const confirmProgressMutation = useMutation({
    mutationFn: (entry: QuantityProgressEntry) =>
      confirmQuantityProgress(entry.id, { version: entry.version }),
    onSuccess: () => {
      message.success('完成量已确认')
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '确认失败')),
  })

  const rejectProgressMutation = useMutation({
    mutationFn: ({ entry, note }: { entry: QuantityProgressEntry; note: string }) =>
      rejectQuantityProgress(entry.id, { note, version: entry.version }),
    onSuccess: () => {
      message.success('完成量已退回')
      setRejectingEntry(null)
      invalidateAll()
    },
    onError: (error) => message.error(errorMessage(error, '退回失败')),
  })

  const wbsTreeData = useMemo(() => toTreeData(treeQuery.data ?? [], projectId), [treeQuery.data, projectId])
  const selected = selectedNode ? findNode(treeQuery.data ?? [], selectedNode) : null

  const quantityColumns = [
    { title: '编码', dataIndex: 'code', key: 'code', width: 120 },
    { title: '名称', dataIndex: 'name', key: 'name', render: (v: string, r: QuantityItem) => (
      <Space direction="vertical" size={0}>
        <span>{v}</span>
        {r.specification ? <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.specification}</Typography.Text> : null}
      </Space>
    ) },
    { title: '单位', dataIndex: 'unit', key: 'unit', width: 70 },
    { title: '计划量', dataIndex: 'planned_quantity', key: 'planned_quantity', width: 100, render: (v: string) => String(v) },
    { title: '批准量', dataIndex: 'approved_quantity', key: 'approved_quantity', width: 100, render: (v: string | null) => (v == null ? '—' : String(v)) },
    { title: '完成量', dataIndex: 'completed_quantity', key: 'completed_quantity', width: 100, render: (v: string) => String(v) },
    { title: '状态', dataIndex: 'status', key: 'status', width: 90, render: (v: string) => {
      const meta = quantityStatus(v)
      return <Tag color={meta.color}>{meta.label}</Tag>
    } },
    { title: '操作', key: 'actions', width: 230, render: (_: unknown, r: QuantityItem) => (
      <Space size={4} wrap>
        {canManageQuantity && r.status === 'planned' ? (
          <Button size="small" onClick={() => { setEditingQuantity(r); quantityForm.setFieldsValue({ code: r.code, name: r.name, specification: r.specification ?? undefined, unit: r.unit, planned_quantity: Number(r.planned_quantity), wbs_node_id: r.wbs_node_id ?? undefined }) }}>编辑</Button>
        ) : null}
        {canApproveQuantity && r.status === 'planned' ? (
          <Popconfirm title="批准该工程量？" description="批准后计划量为基线，不可直接修改。" okText="批准" cancelText="取消" onConfirm={() => approveQuantityMutation.mutate(r)}>
            <Button size="small" type="primary" loading={approveQuantityMutation.isPending}>批准</Button>
          </Popconfirm>
        ) : null}
        </Space>
    ) },
  ]

  const progressColumns = [
    { title: '单号', dataIndex: 'entry_no', key: 'entry_no', width: 180 },
    { title: '完成数量', dataIndex: 'quantity', key: 'quantity', width: 100, render: (v: string) => String(v) },
    { title: '状态', dataIndex: 'status', key: 'status', width: 90, render: (v: string) => {
      const meta = quantityProgressStatus(v)
      return <Tag color={meta.color}>{meta.label}</Tag>
    } },
    { title: '申报时间', dataIndex: 'submitted_at', key: 'submitted_at', width: 150, render: (v: string) => formatDateTime(v) },
    { title: '备注', dataIndex: 'note', key: 'note', ellipsis: true },
    { title: '操作', key: 'actions', width: 200, render: (_: unknown, r: QuantityProgressEntry) => (
      <Space size={4} wrap>
        {canApproveQuantity && r.status === 'declared' ? (
          <>
            <Popconfirm title="确认该完成量？" okText="确认" cancelText="取消" onConfirm={() => confirmProgressMutation.mutate(r)}>
              <Button size="small" type="primary" loading={confirmProgressMutation.isPending}>确认</Button>
            </Popconfirm>
            <Button size="small" danger onClick={() => setRejectingEntry(r)}>退回</Button>
          </>
        ) : null}
      </Space>
    ) },
  ]

  if (treeQuery.isLoading || quantitiesQuery.isLoading) {
    return <LoadingBlock tip="正在加载工程分解…" />
  }
  if (treeQuery.isError) {
    return <ErrorState error={treeQuery.error} onRetry={() => treeQuery.refetch()} />
  }

  const wbsPanel = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {canManageWbs ? (
        <Button type="primary" icon={<PlusOutlined />} onClick={() => { wbsForm.resetFields(); setWbsModalOpen(true) }}>
          新建节点
        </Button>
      ) : null}
      {(treeQuery.data ?? []).length === 0 ? (
        <EmptyState description="暂无 WBS 节点，先创建工程分解节点，再关联工程量与任务。" />
      ) : (
        <Card size="small">
          <Tree
            treeData={wbsTreeData}
            defaultExpandAll
            blockNode
            onSelect={(keys) => setSelectedNode(keys.length ? String(keys[0]) : null)}
          />
        </Card>
      )}
      {selected ? (
        <Card size="small" title={`节点详情：${selected.code}`}>
          <Descriptions size="small" column={2}>
            <Descriptions.Item label="名称">{selected.name}</Descriptions.Item>
            <Descriptions.Item label="类型">{selected.node_type}</Descriptions.Item>
            <Descriptions.Item label="状态">{selected.status === 'archived' ? '已归档' : '启用'}</Descriptions.Item>
            <Descriptions.Item label="排序">{selected.sort_order}</Descriptions.Item>
            <Descriptions.Item label="说明" span={2}>{selected.description ?? '—'}</Descriptions.Item>
          </Descriptions>
          {canManageWbs ? (
            <Space size={8} style={{ marginTop: 12 }}>
              <Button size="small" onClick={() => { setEditingNode(selected); wbsForm.setFieldsValue({ code: selected.code, name: selected.name, node_type: selected.node_type, description: selected.description ?? undefined, sort_order: selected.sort_order, parent_id: selected.parent_id ?? undefined }); setWbsModalOpen(true) }}>编辑</Button>
              <Button size="small" onClick={() => { setMoveNode(selected); moveForm.setFieldsValue({ parent_id: selected.parent_id ?? undefined }) }}>移动</Button>
              {selected.status === 'active' ? (
                <Popconfirm title="归档该节点？" description="存在子节点或被任务/工程量引用时将被拒绝。" okText="归档" cancelText="取消" onConfirm={() => archiveWbsMutation.mutate(selected)}>
                  <Button size="small" danger loading={archiveWbsMutation.isPending}>归档</Button>
                </Popconfirm>
              ) : null}
            </Space>
          ) : null}
        </Card>
      ) : null}
    </Space>
  )

  const quantityPanel = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Space wrap>
        {canManageQuantity ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { quantityForm.resetFields(); setQuantityModalOpen(true) }}>新建工程量</Button>
        ) : null}
        {canManageQuantity ? (
          <Button onClick={() => { progressForm.resetFields(); setProgressModalOpen(true) }}>申报完成量</Button>
        ) : null}
        <Select
          allowClear
          placeholder="状态筛选"
          style={{ width: 140 }}
          value={statusFilter}
          onChange={(v) => { setStatusFilter(v); setQuantityPage(1) }}
          options={[{ value: 'planned', label: '计划' }, { value: 'approved', label: '已批准' }, { value: 'archived', label: '已归档' }]}
        />
      </Space>
      <Table
        rowKey="id"
        size="small"
        columns={quantityColumns}
        dataSource={quantitiesQuery.data?.items ?? []}
        loading={quantitiesQuery.isFetching}
        pagination={{
          current: quantitiesQuery.data?.page ?? quantityPage,
          pageSize: quantitiesQuery.data?.page_size ?? 10,
          total: quantitiesQuery.data?.total ?? 0,
          showSizeChanger: false,
          onChange: (p) => setQuantityPage(p),
        }}
      />
      <Card size="small" title="完成量申报记录">
        <Table
          rowKey="id"
          size="small"
          columns={progressColumns}
          dataSource={progressQuery.data?.items ?? []}
          loading={progressQuery.isFetching}
          pagination={{
            current: progressQuery.data?.page ?? progressPage,
            pageSize: progressQuery.data?.page_size ?? 10,
            total: progressQuery.data?.total ?? 0,
            showSizeChanger: false,
            onChange: (p) => setProgressPage(p),
          }}
        />
      </Card>
    </Space>
  )

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Tabs
        defaultActiveKey="wbs"
        items={[
          { key: 'wbs', label: 'WBS 工程分解', children: wbsPanel },
          { key: 'quantities', label: '工程量', children: quantityPanel },
        ]}
      />
      <Modal
        title={editingNode ? '编辑节点' : '新建 WBS 节点'}
        open={wbsModalOpen}
        onCancel={() => { setWbsModalOpen(false); setEditingNode(null) }}
        onOk={() => wbsForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={createWbsMutation.isPending || updateWbsMutation.isPending}
        destroyOnClose
      >
        <Form<WbsFormValues>
          form={wbsForm}
          layout="vertical"
          preserve={false}
          initialValues={{ node_type: 'work_package' }}
          onFinish={(values) => {
            if (editingNode) updateWbsMutation.mutate({ id: editingNode.id, values })
            else createWbsMutation.mutate(values)
          }}
        >
          <Form.Item label="上级节点" name="parent_id">
            <Select allowClear placeholder="不选则为根节点" options={parentOptions} disabled={Boolean(editingNode)} />
          </Form.Item>
          <Form.Item label="编码" name="code" rules={[{ required: true }]}><Input disabled={Boolean(editingNode)} placeholder="如 1.1" /></Form.Item>
          <Form.Item label="名称" name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="类型" name="node_type" rules={[{ required: true }]}>
            <Select options={NODE_TYPE_OPTIONS} disabled={Boolean(editingNode)} />
          </Form.Item>
          <Form.Item label="排序" name="sort_order"><InputNumber min={0} style={{ width: '100%' }} /></Form.Item>
          <Form.Item label="说明" name="description"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
      <Modal
        title={`移动节点：${moveNode?.code ?? ''}`}
        open={Boolean(moveNode)}
        onCancel={() => setMoveNode(null)}
        onOk={() => moveForm.submit()}
        okText="移动"
        cancelText="取消"
        confirmLoading={moveWbsMutation.isPending}
        destroyOnClose
      >
        <Alert type="info" showIcon style={{ marginBottom: 12 }} message="不能移动到自身或自身的子节点；跨项目挂接会被拒绝。" />
        <Form<{ parent_id?: string; reason?: string }> form={moveForm} layout="vertical" preserve={false} onFinish={(values) => moveNode && moveWbsMutation.mutate({ id: moveNode.id, values })}>
          <Form.Item label="新上级节点" name="parent_id">
            <Select allowClear placeholder="不选则为根节点" options={parentOptions.filter((o) => o.value !== moveNode?.id)} />
          </Form.Item>
          <Form.Item label="原因" name="reason"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
      <Modal
        title={editingQuantity ? '编辑工程量' : '新建工程量'}
        open={quantityModalOpen || Boolean(editingQuantity)}
        onCancel={() => { setQuantityModalOpen(false); setEditingQuantity(null) }}
        onOk={() => quantityForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={createQuantityMutation.isPending || updateQuantityMutation.isPending}
        destroyOnClose
      >
        <Form<QuantityFormValues>
          form={quantityForm}
          layout="vertical"
          preserve={false}
          onFinish={(values) => {
            if (editingQuantity) updateQuantityMutation.mutate({ id: editingQuantity.id, values })
            else createQuantityMutation.mutate(values)
          }}
        >
          <Form.Item label="关联 WBS 节点" name="wbs_node_id">
            <Select allowClear placeholder="可选" options={parentOptions} />
          </Form.Item>
          <Form.Item label="编码" name="code" rules={[{ required: true }]}><Input disabled={Boolean(editingQuantity)} /></Form.Item>
          <Form.Item label="名称" name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="规格" name="specification"><Input /></Form.Item>
          <Form.Item label="单位" name="unit" rules={[{ required: true }]}><Select options={UNIT_OPTIONS} /></Form.Item>
          <Form.Item label={editingQuantity?.status === 'approved' ? '计划量（已批准，将被拒绝）' : '计划数量'} name="planned_quantity" rules={[{ required: true }]}>
            <InputNumber min={0} precision={4} style={{ width: '100%' }} disabled={editingQuantity?.status === 'approved'} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title="申报完成量"
        open={progressModalOpen}
        onCancel={() => setProgressModalOpen(false)}
        onOk={() => progressForm.submit()}
        okText="申报"
        cancelText="取消"
        confirmLoading={submitProgressMutation.isPending}
        destroyOnClose
      >
        <Alert type="info" showIcon style={{ marginBottom: 12 }} message="只能对已批准的工程量申报；确认后计入完成量。" />
        <Form<{ quantity_id: string; quantity: number; note?: string }> form={progressForm} layout="vertical" preserve={false} onFinish={(values) => submitProgressMutation.mutate(values)}>
          <Form.Item label="工程量" name="quantity_id" rules={[{ required: true }]}>
            <Select
              placeholder="选择已批准工程量"
              options={(quantitiesQuery.data?.items ?? []).filter((q) => q.status === 'approved').map((q) => ({ value: q.id, label: `${q.code} ${q.name}（已批准 ${String(q.approved_quantity)} ${q.unit}）` }))}
            />
          </Form.Item>
          <Form.Item label="本次完成数量" name="quantity" rules={[{ required: true }]}>
            <InputNumber min={0.0001} precision={4} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="备注" name="note"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
      <Modal
        title="退回完成量申报"
        open={Boolean(rejectingEntry)}
        onCancel={() => setRejectingEntry(null)}
        onOk={() => rejectForm.submit()}
        okText="退回"
        okButtonProps={{ danger: true }}
        cancelText="取消"
        confirmLoading={rejectProgressMutation.isPending}
        destroyOnClose
      >
        <Form<{ note: string }> form={rejectForm} layout="vertical" preserve={false} onFinish={(values) => rejectingEntry && rejectProgressMutation.mutate({ entry: rejectingEntry, note: values.note })}>
          <Form.Item label="退回原因" name="note" rules={[{ required: true, min: 2 }]}><Input.TextArea rows={3} /></Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}
