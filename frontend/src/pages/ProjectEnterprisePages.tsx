import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import {
  App,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd'
import { PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  createBudgetAdjustment,
  createBudgetVersion,
  createLaborContract,
  createLaborSettlement,
  createLaborTeam,
  createLaborWorkRecord,
  createMaterial,
  createMaterialCategory,
  createMaterialIssue,
  createMaterialReturn,
  createMaterialUnit,
  createPaymentApplication,
  createPaymentReversal,
  createProcurementOrder,
  createProcurementReceipt,
  createProcurementRequest,
  createSubcontract,
  createSubcontractMeasurement,
  createSubcontractSettlement,
  createWarehouse,
  getBudget,
  getFourQuadrants,
  listBudgetAdjustments,
  listLaborContracts,
  listLaborSettlements,
  listLaborTeams,
  listLaborWorkRecords,
  listMaterialCategories,
  listMaterialIssues,
  listMaterialReturns,
  listMaterials,
  listMaterialUnits,
  listPartners,
  listPayables,
  listPaymentReversals,
  listReconciliations,
  listReconciliationIssues,
  listPaymentApplications,
  listProcurementOrders,
  listProcurementReceipts,
  listProcurementRequests,
  listStock,
  listSubcontractMeasurements,
  listSubcontractSettlements,
  listSubcontracts,
  listWarehouses,
  listSupplierPayments,
  registerSupplierPayment,
  reviewBudgetAdjustment,
  reviewBudgetVersion,
  reviewLaborContract,
  reviewLaborSettlement,
  reviewLaborWorkRecord,
  reviewPaymentApplication,
  reviewProcurementOrder,
  reviewProcurementRequest,
  reviewSubcontract,
  reviewSubcontractMeasurement,
  reviewSubcontractSettlement,
  runReconciliation,
  submitBudgetAdjustment,
  submitBudgetVersion,
  submitLaborContract,
  submitLaborSettlement,
  submitLaborWorkRecord,
  submitPaymentApplication,
  submitProcurementOrder,
  submitProcurementRequest,
  submitSubcontract,
  submitSubcontractMeasurement,
  submitSubcontractSettlement,
} from '../api/v010'
import { listCostCategories } from '../api/cost'
import {
  createLaborContractChange,
  createOrderChange,
  createSubcontractChange,
  listLaborContractChanges,
  listOrderChanges,
  listSubcontractChanges,
  reviewLaborContractChange,
  reviewOrderChange,
  reviewSubcontractChange,
  submitLaborContractChange,
  submitOrderChange,
  submitSubcontractChange,
} from '../api/business'
import { useAuth } from '../auth/AuthContext'
import { ErrorState } from '../components/States'

const money = (v: unknown) => (v === null || v === undefined ? '0.00' : String(v))

function useModal() {
  const { message } = App.useApp()
  return message
}

function useErr() {
  return (e: unknown) => (isApiError(e) ? errorMessage(e) : '操作失败')
}

// --- Budget -----------------------------------------------------------------

export function BudgetPage() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const budget = useQuery({ queryKey: ['budget', id], queryFn: () => getBudget(id), enabled: !!id, retry: false })
  const adjustments = useQuery({ queryKey: ['budget-adjustments', id], queryFn: () => listBudgetAdjustments(id), enabled: !!id, retry: false })
  const categories = useQuery({ queryKey: ['cost-categories'], queryFn: () => listCostCategories(), retry: false })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['budget', id] })
    qc.invalidateQueries({ queryKey: ['budget-adjustments', id] })
  }
  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => createBudgetVersion(id, body),
    onSuccess: () => { message.success('预算版本已创建'); setOpen(false); refresh() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (vid: string) => submitBudgetVersion(id, vid), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ vid, approve }: { vid: string; approve: boolean }) => reviewBudgetVersion(id, vid, approve), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const adjMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => createBudgetAdjustment(id, body),
    onSuccess: () => { message.success('调整已创建'); refresh() },
    onError: (e) => message.error(errText(e)),
  })
  const adjSubmit = useMutation({ mutationFn: (aid: string) => submitBudgetAdjustment(id, aid), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const adjReview = useMutation({ mutationFn: (aid: string) => reviewBudgetAdjustment(id, aid, true), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const versions = (budget.data?.versions ?? []) as Record<string, unknown>[]
  const cats = (categories.data ?? []) as unknown as Record<string, unknown>[]
  return (
    <div>
      <Typography.Title level={4}>项目预算</Typography.Title>
      {budget.error ? <ErrorState error={budget.error} /> : (
        <Card>
          <Space size="large" wrap>
            <Statistic title="生效预算金额" value={money(budget.data?.effective_total_amount)} />
            <Statistic title="币种" value={String(budget.data?.currency ?? 'CNY')} />
            {hasPermission('budget.manage') ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建初始预算</Button>
            ) : null}
          </Space>
          <Table
            style={{ marginTop: 16 }}
            rowKey="id"
            loading={budget.isLoading}
            dataSource={versions}
            pagination={{ pageSize: 10 }}
            columns={[
              { title: '版本号', dataIndex: 'version_no' },
              { title: '类型', dataIndex: 'change_type', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag color={v === 'approved' ? 'green' : v === 'draft' ? 'blue' : 'default'}>{String(v)}</Tag> },
              { title: '含税', dataIndex: 'tax_included', render: (v: unknown) => (v ? '是' : '否') },
              { title: '金额', dataIndex: 'total_amount', render: (v: unknown) => money(v) },
              { title: '原因', dataIndex: 'reason', render: (v: unknown) => String(v ?? '') },
              {
                title: '操作',
                render: (_, r) => (
                  <Space>
                    {r.status === 'draft' && hasPermission('budget.submit') ? (
                      <Button size="small" onClick={() => submitMut.mutate(String(r.id))}>提交</Button>
                    ) : null}
                    {r.status === 'submitted' && hasPermission('budget.review') ? (
                      <>
                        <Button size="small" type="primary" onClick={() => reviewMut.mutate({ vid: String(r.id), approve: true })}>通过</Button>
                        <Popconfirm title="确认驳回?" onConfirm={() => reviewMut.mutate({ vid: String(r.id), approve: false })}>
                          <Button size="small" danger>驳回</Button>
                        </Popconfirm>
                      </>
                    ) : null}
                  </Space>
                ),
              },
            ]}
          />
        </Card>
      )}
      <Card title="预算调整" style={{ marginTop: 16 }}>
        {hasPermission('budget.manage') ? (
          <BudgetAdjustmentForm cats={cats} disabled={!budget.data?.effective_version_id} onSubmit={(b) => adjMut.mutate(b)} />
        ) : null}
        <Table
          rowKey="id"
          loading={adjustments.isLoading}
          dataSource={(adjustments.data?.items ?? []) as Record<string, unknown>[]}
          columns={[
            { title: '调整编号', dataIndex: 'adjustment_no' },
            { title: '原因', dataIndex: 'reason' },
            { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
            {
              title: '操作',
              render: (_, r) => (
                <Space>
                  {r.status === 'draft' && hasPermission('budget.submit') ? <Button size="small" onClick={() => adjSubmit.mutate(String(r.id))}>提交</Button> : null}
                  {r.status === 'submitted' && hasPermission('budget.review') ? <Button size="small" type="primary" onClick={() => adjReview.mutate(String(r.id))}>审批通过</Button> : null}
                </Space>
              ),
            },
          ]}
        />
      </Card>
      <Modal title="初始预算" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => createMut.mutate({
            tax_included: true,
            items: [{ cost_category_id: v.cost_category_id, name: v.name, unit: v.unit, quantity: String(v.quantity), unit_price: String(v.unit_price) }],
          })}
        >
          <Form.Item name="name" label="预算名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="cost_category_id" label="成本科目" rules={[{ required: true }]}><Select options={cats.map((c) => ({ value: String(c.id), label: String(c.name) }))} /></Form.Item>
          <Form.Item name="unit" label="单位"><Input /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="unit_price" label="单价" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}



function BudgetAdjustmentForm({ cats, disabled, onSubmit }: { cats: Record<string, unknown>[]; disabled: boolean; onSubmit: (b: Record<string, unknown>) => void }) {
  const [form] = Form.useForm()
  return (
    <Form
      form={form}
      layout="inline"
      style={{ marginBottom: 16 }}
      onFinish={(v) => {
        onSubmit({ reason: v.reason, items: [{ cost_category_id: v.cost_category_id, name: v.name, amount_delta: String(v.amount_delta) }] })
        form.resetFields()
      }}
    >
      <Form.Item name="cost_category_id" rules={[{ required: true }]}><Select placeholder="科目" style={{ width: 140 }} options={cats.map((c) => ({ value: String(c.id), label: String(c.name) }))} /></Form.Item>
      <Form.Item name="name" rules={[{ required: true }]}><Input placeholder="调整项名称" /></Form.Item>
      <Form.Item name="amount_delta" rules={[{ required: true }]}><InputNumber stringMode placeholder="金额增减" /></Form.Item>
      <Form.Item name="reason" rules={[{ required: true }]}><Input placeholder="调整原因" /></Form.Item>
      <Button htmlType="submit" disabled={disabled}>新增调整</Button>
    </Form>
  )
}


// --- shared action buttons ---------------------------------------------------

type ChangeDomain = 'purchase_order' | 'subcontract' | 'labor_contract'

function ChangePanel({
  projectId,
  parentId,
  domain,
  onClose,
}: {
  projectId: string
  parentId: string
  domain: ChangeDomain
  onClose: () => void
}) {
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const qc = useQueryClient()
  const [form] = Form.useForm()
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null)
  const key = ['changes', domain, projectId, parentId]
  const q = useQuery({
    queryKey: key,
    queryFn: () => {
      if (domain === 'purchase_order') return listOrderChanges(projectId, parentId)
      if (domain === 'subcontract') return listSubcontractChanges(projectId, parentId)
      return listLaborContractChanges(projectId, parentId)
    },
    enabled: !!projectId && !!parentId,
    retry: false,
  })
  const refresh = () => qc.invalidateQueries({ queryKey: key })
  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => {
      if (domain === 'purchase_order') return createOrderChange(projectId, parentId, body)
      if (domain === 'subcontract') return createSubcontractChange(projectId, parentId, body)
      return createLaborContractChange(projectId, parentId, body)
    },
    onSuccess: () => { message.success('变更草稿已创建'); form.resetFields(); refresh() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({
    mutationFn: (cid: string) => {
      if (domain === 'purchase_order') return submitOrderChange(projectId, parentId, cid)
      if (domain === 'subcontract') return submitSubcontractChange(projectId, parentId, cid)
      return submitLaborContractChange(projectId, parentId, cid)
    },
    onSuccess: refresh,
    onError: (e) => message.error(errText(e)),
  })
  const reviewMut = useMutation({
    mutationFn: ({ cid, approve }: { cid: string; approve: boolean }) => {
      if (domain === 'purchase_order') return reviewOrderChange(projectId, parentId, cid, approve)
      if (domain === 'subcontract') return reviewSubcontractChange(projectId, parentId, cid, approve)
      return reviewLaborContractChange(projectId, parentId, cid, approve)
    },
    onSuccess: refresh,
    onError: (e) => message.error(errText(e)),
  })
  const itemField = domain === 'purchase_order' ? 'order_item_id' : domain === 'subcontract' ? 'subcontract_item_id' : 'contract_item_id'
  return (
    <Card size="small" title="变更记录" extra={<Button size="small" onClick={onClose}>收起</Button>} style={{ marginTop: 12 }}>
      <Form
        form={form}
        layout="vertical"
        onFinish={(v) => createMut.mutate({ reason: v.reason, items: [{ [itemField]: v.item_id, new_quantity: String(v.new_quantity), new_unit_price: String(v.new_unit_price) }] })}
      >
        <Space wrap align="end">
          <Form.Item name="item_id" label="明细 ID" rules={[{ required: true }]}><Input style={{ width: 260 }} /></Form.Item>
          <Form.Item name="new_quantity" label="新数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: 120 }} /></Form.Item>
          <Form.Item name="new_unit_price" label="新单价" rules={[{ required: true }]}><InputNumber stringMode style={{ width: 120 }} /></Form.Item>
          <Form.Item name="reason" label="变更原因" rules={[{ required: true }]}><Input style={{ width: 240 }} /></Form.Item>
          <Form.Item><Button type="primary" htmlType="submit" loading={createMut.isPending}>新建变更</Button></Form.Item>
        </Space>
      </Form>
      {q.error ? <ErrorState error={q.error} /> : (
        <Table
          size="small"
          rowKey="id"
          loading={q.isLoading}
          dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
          pagination={{ pageSize: 5 }}
          columns={[
            { title: '变更编号', dataIndex: 'change_no' },
            { title: '原因', dataIndex: 'reason' },
            { title: '变更金额', dataIndex: 'amount_delta', render: (v: unknown) => money(v) },
            { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
            { title: '生效时间', dataIndex: 'effective_at', render: (v: unknown) => String(v ?? '—') },
            {
              title: '操作',
              render: (_, r) => (
                <ActionButtons actions={[
                  { label: '快照', onClick: () => setSelected(r) },
                  ...(r.status === 'draft' ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                  ...(r.status === 'submitted' && hasPermission('procurement.review') ? [
                    { label: '通过', primary: true, onClick: () => reviewMut.mutate({ cid: String(r.id), approve: true }) },
                    { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ cid: String(r.id), approve: false }) },
                  ] : []),
                ]} />
              ),
            },
          ]}
        />
      )}
      <Modal title="变更前后快照" open={!!selected} onCancel={() => setSelected(null)} footer={null} width={720}>
        <pre style={{ maxHeight: 300, overflow: 'auto' }}>{JSON.stringify(selected?.before_snapshot ?? {}, null, 2)}</pre>
        <pre style={{ maxHeight: 300, overflow: 'auto' }}>{JSON.stringify(selected?.after_snapshot ?? {}, null, 2)}</pre>
      </Modal>
    </Card>
  )
}

function ActionButtons({ actions }: { actions: { label: string; onClick?: () => void; danger?: boolean; primary?: boolean }[] }) {
  return (
    <Space size={4} wrap>
      {actions.map((a) => (
        <Button key={a.label} size="small" danger={a.danger} type={a.primary ? 'primary' : 'default'} onClick={a.onClick}>{a.label}</Button>
      ))}
    </Space>
  )
}

function useInvalidate(keys: string[], id: string) {
  const qc = useQueryClient()
  return () => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
}

// --- Procurement -------------------------------------------------------------

export function ProcurementRequestsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const q = useQuery({ queryKey: ['procurement-requests', id], queryFn: () => listProcurementRequests(id), enabled: !!id, retry: false })
  const refresh = useInvalidate(['procurement-requests'], id)
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createProcurementRequest(id, b),
    onSuccess: () => { message.success('采购需求已创建'); setOpen(false); refresh() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (rid: string) => submitProcurementRequest(id, rid), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ rid, approve }: { rid: string; approve: boolean }) => reviewProcurementRequest(id, rid, approve), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>采购需求</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('procurement.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建需求</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '需求编号', dataIndex: 'request_no' },
              { title: '需求日期', dataIndex: 'needed_date', render: (v: unknown) => String(v ?? '') },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              { title: '原因', dataIndex: 'reason', render: (v: unknown) => String(v ?? '') },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' && hasPermission('procurement.submit') ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('procurement.review') ? [
                      { label: '通过', primary: true, onClick: () => reviewMut.mutate({ rid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ rid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="新建采购需求" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate({ reason: v.reason, items: [{ description: v.description, unit: v.unit ?? '', quantity: String(v.quantity), estimated_unit_price: String(v.estimated_unit_price ?? 0) }] })}>
          <Form.Item name="description" label="物料描述" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="unit" label="单位"><Input /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="estimated_unit_price" label="参考单价"><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="reason" label="需求原因"><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function ProcurementOrdersPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [changeOrder, setChangeOrder] = useState<string | null>(null)
  const [form] = Form.useForm()
  const q = useQuery({ queryKey: ['procurement-orders', id], queryFn: () => listProcurementOrders(id), enabled: !!id, retry: false })
  const partners = useQuery({ queryKey: ['partners', 'supplier'], queryFn: () => listPartners({ partner_category: 'supplier', status: 'active' }), enabled: !!id, retry: false })
  const supplies = ((partners.data?.items ?? []) as Record<string, unknown>[])
  const refresh = useInvalidate(['procurement-orders'], id)
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createProcurementOrder(id, b),
    onSuccess: () => { message.success('采购订单已创建'); setOpen(false); refresh() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (oid: string) => submitProcurementOrder(id, oid), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ oid, approve }: { oid: string; approve: boolean }) => reviewProcurementOrder(id, oid, approve), onSuccess: refresh, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>采购订单</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('procurement.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建订单</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '订单编号', dataIndex: 'order_no' },
              { title: '金额', dataIndex: 'order_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              { title: '变更版本', dataIndex: 'change_version' },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' && hasPermission('procurement.submit') ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('procurement.review') ? [
                      { label: '通过', primary: true, onClick: () => reviewMut.mutate({ oid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ oid: String(r.id), approve: false }) },
                    ] : []),
                    { label: '变更', onClick: () => setChangeOrder(String(r.id)) },
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      {changeOrder ? <ChangePanel projectId={id} parentId={changeOrder} domain="purchase_order" onClose={() => setChangeOrder(null)} /> : null}
      <Modal title="新建采购订单" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate({ supplier_partner_id: v.supplier_partner_id, items: [{ item_name: v.item_name, unit: v.unit ?? '', quantity: String(v.quantity), unit_price: String(v.unit_price) }] })}>
          <Form.Item name="supplier_partner_id" label="供应商" rules={[{ required: true }]}><Select options={supplies.map((p) => ({ value: String(p.id), label: String(p.name) }))} /></Form.Item>
          <Form.Item name="item_name" label="物料名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="unit" label="单位"><Input /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="unit_price" label="单价" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function ProcurementReceiptsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['procurement-receipts', id], queryFn: () => listProcurementReceipts(id), enabled: !!id, retry: false })
  const orders = useQuery({ queryKey: ['procurement-orders', id], queryFn: () => listProcurementOrders(id), enabled: !!id, retry: false })
  const warehouses = useQuery({ queryKey: ['warehouses', id], queryFn: () => listWarehouses(id), enabled: !!id, retry: false })
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => ['procurement-receipts', 'procurement-orders', 'stock'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createProcurementReceipt(id, b),
    onSuccess: () => { message.success('采购验收已过账'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const approvedOrders = ((orders.data?.items ?? []) as Record<string, unknown>[]).filter((o) => o.status === 'approved')
  return (
    <div>
      <Typography.Title level={4}>采购验收</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('procurement.receive') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建验收</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '验收单号', dataIndex: 'receipt_no' },
              { title: '验收日期', dataIndex: 'received_at' },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              { title: '行数', render: (_, r) => ((r.items as unknown[]) ?? []).length },
            ]}
          />
        </Card>
      )}
      <Modal title="采购验收" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const order = approvedOrders.find((o) => String(o.id) === String(v.order_id))
            const item = ((order?.items as Record<string, unknown>[]) ?? [])[0]
            if (!order || !item) { message.error('订单无可验收明细'); return }
            createMut.mutate({
              order_id: v.order_id,
              warehouse_id: v.warehouse_id,
              received_at: v.received_at,
              items: [{ order_item_id: String(item.id), quantity: String(v.quantity) }],
            })
          }}
        >
          <Form.Item name="order_id" label="采购订单" rules={[{ required: true }]}><Select options={approvedOrders.map((o) => ({ value: String(o.id), label: `${String(o.order_no)} (${money(o.order_amount)})` }))} /></Form.Item>
          <Form.Item name="warehouse_id" label="入库仓库" rules={[{ required: true }]}><Select options={((warehouses.data?.items ?? []) as Record<string, unknown>[]).map((w) => ({ value: String(w.id), label: String(w.name) }))} /></Form.Item>
          <Form.Item name="received_at" label="验收日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function SubcontractsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [changeSub, setChangeSub] = useState<string | null>(null)
  const [form] = Form.useForm()
  const q = useQuery({ queryKey: ['subcontracts', id], queryFn: () => listSubcontracts(id), enabled: !!id, retry: false })
  const partners = useQuery({ queryKey: ['partners', 'subcontractor'], queryFn: () => listPartners({ partner_category: 'subcontractor', status: 'active' }), retry: false })
  const qc = useQueryClient()
  const invalidate = () => qc.invalidateQueries({ queryKey: ['subcontracts', id] })
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createSubcontract(id, b),
    onSuccess: () => { message.success('分包合同已创建'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (sid: string) => submitSubcontract(id, sid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ sid, approve }: { sid: string; approve: boolean }) => reviewSubcontract(id, sid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>分包合同</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('subcontract.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建分包合同</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '合同编号', dataIndex: 'subcontract_no' },
              { title: '名称', dataIndex: 'subcontract_name' },
              { title: '金额', dataIndex: 'contract_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' && hasPermission('subcontract.submit') ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('subcontract.review') ? [
                      { label: '通过', primary: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: false }) },
                    ] : []),
                    { label: '变更', onClick: () => setChangeSub(String(r.id)) },
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      {changeSub ? <ChangePanel projectId={id} parentId={changeSub} domain="subcontract" onClose={() => setChangeSub(null)} /> : null}
      <Modal title="新建分包合同" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate({ subcontractor_partner_id: v.subcontractor_partner_id, subcontract_name: v.subcontract_name, items: [{ item_name: v.item_name, unit: v.unit ?? '', quantity: String(v.quantity), unit_price: String(v.unit_price) }] })}>
          <Form.Item name="subcontractor_partner_id" label="分包商" rules={[{ required: true }]}><Select options={((partners.data?.items ?? []) as Record<string, unknown>[]).map((p) => ({ value: String(p.id), label: String(p.name) }))} /></Form.Item>
          <Form.Item name="subcontract_name" label="合同名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="item_name" label="分包内容" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="unit" label="单位"><Input /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="unit_price" label="单价" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function SubcontractMeasurementsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const q = useQuery({ queryKey: ['subcontract-measurements', id], queryFn: () => listSubcontractMeasurements(id), enabled: !!id, retry: false })
  const subs = useQuery({ queryKey: ['subcontracts', id], queryFn: () => listSubcontracts(id), enabled: !!id, retry: false })
  const qc = useQueryClient()
  const invalidate = () => qc.invalidateQueries({ queryKey: ['subcontract-measurements', id] })
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createSubcontractMeasurement(id, b),
    onSuccess: () => { message.success('计量已申报'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (mid: string) => submitSubcontractMeasurement(id, mid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ mid, approve }: { mid: string; approve: boolean }) => reviewSubcontractMeasurement(id, mid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const active = ((subs.data?.items ?? []) as Record<string, unknown>[]).filter((s) => s.status === 'approved')
  return (
    <div>
      <Typography.Title level={4}>分包工程量确认</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('subcontract.measure') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>申报工程量</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '申报编号', dataIndex: 'measurement_no' },
              { title: '金额', dataIndex: 'total_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('subcontract.review') ? [
                      { label: '确认', primary: true, onClick: () => reviewMut.mutate({ mid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ mid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="分包工程量申报" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const sub = active.find((s) => String(s.id) === String(v.subcontract_id))
            const item = ((sub?.items as Record<string, unknown>[]) ?? [])[0]
            if (!sub || !item) { message.error('合同无可计量明细'); return }
            createMut.mutate({ subcontract_id: v.subcontract_id, items: [{ subcontract_item_id: String(item.id), quantity: String(v.quantity), description: v.description }] })
          }}
        >
          <Form.Item name="subcontract_id" label="分包合同" rules={[{ required: true }]}><Select options={active.map((s) => ({ value: String(s.id), label: String(s.subcontract_no) }))} /></Form.Item>
          <Form.Item name="quantity" label="确认数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="description" label="工程部位说明" rules={[{ required: true }]}><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function SubcontractSettlementsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const q = useQuery({ queryKey: ['subcontract-settlements', id], queryFn: () => listSubcontractSettlements(id), enabled: !!id, retry: false })
  const measurements = useQuery({ queryKey: ['subcontract-measurements', id], queryFn: () => listSubcontractMeasurements(id), enabled: !!id, retry: false })
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['subcontract-settlements', id] })
    qc.invalidateQueries({ queryKey: ['project-payables', id] })
  }
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createSubcontractSettlement(id, b),
    onSuccess: () => { message.success('结算已创建'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (sid: string) => submitSubcontractSettlement(id, sid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ sid, approve }: { sid: string; approve: boolean }) => reviewSubcontractSettlement(id, sid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const confirmedMeasurements = ((measurements.data?.items ?? []) as Record<string, unknown>[]).filter((m) => m.status === 'confirmed')
  return (
    <div>
      <Typography.Title level={4}>分包结算</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('subcontract.settle') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建结算</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '结算编号', dataIndex: 'settlement_no' },
              { title: '金额', dataIndex: 'settlement_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('subcontract.review') ? [
                      { label: '确认结算', primary: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="新建分包结算" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const m = confirmedMeasurements.find((x) => String(x.id) === String(v.measurement_id))
            const item = ((m?.items as Record<string, unknown>[]) ?? [])[0]
            if (!m || !item) { message.error('计量单无明细'); return }
            createMut.mutate({ subcontract_id: vm(m), items: [{ measurement_item_id: String(item.id), quantity: String(item.quantity) }] })
          }}
        >
          <Form.Item name="measurement_id" label="已确认计量单" rules={[{ required: true }]}><Select options={confirmedMeasurements.map((m) => ({ value: String(m.id), label: String(m.measurement_no) }))} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

function vm(m: Record<string, unknown>): string {
  return String(m.subcontract_id)
}

export function MaterialsPage() {
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const [openMat, setOpenMat] = useState(false)
  const [formMat] = Form.useForm()
  const [formCat] = Form.useForm()
  const [formUnit] = Form.useForm()
  const q = useQuery({ queryKey: ['materials'], queryFn: () => listMaterials(), retry: false })
  const cats = useQuery({ queryKey: ['material-categories'], queryFn: () => listMaterialCategories(), retry: false })
  const units = useQuery({ queryKey: ['material-units'], queryFn: () => listMaterialUnits(), retry: false })
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['materials'] })
    qc.invalidateQueries({ queryKey: ['material-categories'] })
    qc.invalidateQueries({ queryKey: ['material-units'] })
  }
  const catMut = useMutation({ mutationFn: (b: Record<string, unknown>) => createMaterialCategory(b), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const unitMut = useMutation({ mutationFn: (b: Record<string, unknown>) => createMaterialUnit(b), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const matMut = useMutation({ mutationFn: (b: Record<string, unknown>) => createMaterial(b), onSuccess: () => { setOpenMat(false); invalidate(); message.success('材料已保存') }, onError: (e) => message.error(errText(e)) })
  const catList = (cats.data?.items ?? []) as Record<string, unknown>[]
  const unitList = (units.data?.items ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Typography.Title level={4}>材料目录</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('materials.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpenMat(true)}>新建材料</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '编码', dataIndex: 'material_code' },
              { title: '名称', dataIndex: 'name' },
              { title: '规格', dataIndex: 'spec', render: (v: unknown) => String(v ?? '') },
              { title: '品牌', dataIndex: 'brand', render: (v: unknown) => String(v ?? '') },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
            ]}
          />
        </Card>
      )}
      {hasPermission('materials.manage') ? (
        <Card title="快速维护分类与单位" style={{ marginTop: 16 }}>
          <Form form={formCat} layout="inline" onFinish={(v) => { catMut.mutate(v); formCat.resetFields() }}>
            <Form.Item name="code" rules={[{ required: true }]}><Input placeholder="分类编码" /></Form.Item>
            <Form.Item name="name" rules={[{ required: true }]}><Input placeholder="分类名称" /></Form.Item>
            <Button htmlType="submit">新增分类</Button>
          </Form>
          <Form form={formUnit} layout="inline" style={{ marginTop: 12 }} onFinish={(v) => { unitMut.mutate(v); formUnit.resetFields() }}>
            <Form.Item name="code" rules={[{ required: true }]}><Input placeholder="单位编码" /></Form.Item>
            <Form.Item name="name" rules={[{ required: true }]}><Input placeholder="单位名称" /></Form.Item>
            <Button htmlType="submit">新增单位</Button>
          </Form>
        </Card>
      ) : null}
      <Modal title="新建材料" open={openMat} onCancel={() => setOpenMat(false)} onOk={() => formMat.submit()} confirmLoading={matMut.isPending}>
        <Form form={formMat} layout="vertical" onFinish={(v) => matMut.mutate(v)}>
          <Form.Item name="material_code" label="材料编码" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="name" label="名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="spec" label="规格"><Input /></Form.Item>
          <Form.Item name="category_id" label="分类" rules={[{ required: true }]}><Select options={catList.map((c) => ({ value: String(c.id), label: String(c.name) }))} /></Form.Item>
          <Form.Item name="base_unit_id" label="基本单位" rules={[{ required: true }]}><Select options={unitList.map((u) => ({ value: String(u.id), label: String(u.name) }))} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function MaterialStockPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['stock', id], queryFn: () => listStock(id), enabled: !!id, retry: false })
  const warehouses = useQuery({ queryKey: ['warehouses', id], queryFn: () => listWarehouses(id), enabled: !!id, retry: false })
  const materials = useQuery({ queryKey: ['materials'], queryFn: () => listMaterials(), retry: false })
  const issues = useQuery({ queryKey: ['material-issues', id], queryFn: () => listMaterialIssues(id), enabled: !!id, retry: false })
  const [formWh] = Form.useForm()
  const [openIssue, setOpenIssue] = useState(false)
  const [formIssue] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => {
    ;['stock', 'warehouses', 'material-issues'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  }
  const whMut = useMutation({ mutationFn: (b: Record<string, unknown>) => createWarehouse(id, b), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const issueMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createMaterialIssue(id, b),
    onSuccess: () => { message.success('领用已过账'); setOpenIssue(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  // legacy panel placeholders for returns list
  const returns = useQuery({ queryKey: ['material-returns', id], queryFn: () => listMaterialReturns(id), enabled: !!id, retry: false })
  void returns
  return (
    <div>
      <Typography.Title level={4}>仓库与库存</Typography.Title>
      <Card title="仓库">
        {hasPermission('materials.manage') ? (
          <Form form={formWh} layout="inline" style={{ marginBottom: 12 }} onFinish={(v) => { whMut.mutate(v); formWh.resetFields() }}>
            <Form.Item name="warehouse_no" rules={[{ required: true }]}><Input placeholder="仓库编号" /></Form.Item>
            <Form.Item name="name" rules={[{ required: true }]}><Input placeholder="仓库名称" /></Form.Item>
            <Button htmlType="submit">新增仓库</Button>
          </Form>
        ) : null}
        <Table
          rowKey="id"
          size="small"
          loading={warehouses.isLoading}
          dataSource={(warehouses.data?.items ?? []) as Record<string, unknown>[]}
          columns={[
            { title: '编号', dataIndex: 'warehouse_no' },
            { title: '名称', dataIndex: 'name' },
            { title: '状态', dataIndex: 'status' },
          ]}
        />
      </Card>
      <Card title="库存余额" style={{ marginTop: 16 }} extra={hasPermission('materials.stock_out') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpenIssue(true)}>材料领用</Button> : null}>
        {q.error ? <ErrorState error={q.error} /> : (
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '仓库', dataIndex: 'warehouse_id' },
              { title: '材料', dataIndex: 'material_id' },
              { title: '数量', dataIndex: 'quantity_on_hand' },
              { title: '平均单价', dataIndex: 'avg_unit_cost' },
              { title: '库存价值', dataIndex: 'total_value', render: (v: unknown) => money(v) },
            ]}
          />
        )}
      </Card>
      <Card title="领用记录" style={{ marginTop: 16 }}>
        <Table
          rowKey="id"
          size="small"
          loading={issues.isLoading}
          dataSource={(issues.data?.items ?? []) as Record<string, unknown>[]}
          columns={[
            { title: '领用单号', dataIndex: 'issue_no' },
            { title: '领用日期', dataIndex: 'issued_at' },
            { title: '状态', dataIndex: 'status' },
          ]}
        />
      </Card>
      <Modal title="材料领用" open={openIssue} onCancel={() => setOpenIssue(false)} onOk={() => formIssue.submit()} confirmLoading={issueMut.isPending}>
        <Form form={formIssue} layout="vertical" onFinish={(v) => issueMut.mutate({ warehouse_id: v.warehouse_id, issued_at: v.issued_at, items: [{ material_id: v.material_id, quantity: String(v.quantity) }] })}>
          <Form.Item name="warehouse_id" label="仓库" rules={[{ required: true }]}><Select options={((warehouses.data?.items ?? []) as Record<string, unknown>[]).map((w) => ({ value: String(w.id), label: String(w.name) }))} /></Form.Item>
          <Form.Item name="material_id" label="材料" rules={[{ required: true }]}><Select options={((materials.data?.items ?? []) as Record<string, unknown>[]).map((m) => ({ value: String(m.id), label: `${String(m.material_code)} ${String(m.name)}` }))} /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="issued_at" label="领用日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function MaterialReturnsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['material-returns', id], queryFn: () => listMaterialReturns(id), enabled: !!id, retry: false })
  const issues = useQuery({ queryKey: ['material-issues', id], queryFn: () => listMaterialIssues(id), enabled: !!id, retry: false })
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => ['material-returns', 'material-issues', 'stock'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  const mut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createMaterialReturn(id, b),
    onSuccess: () => { message.success('退库已过账'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const issued = ((issues.data?.items ?? []) as Record<string, unknown>[]).filter((i) => i.status === 'posted')
  return (
    <div>
      <Typography.Title level={4}>材料退库</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('materials.stock_out') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建退库</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '退库单号', dataIndex: 'return_no' },
              { title: '退库日期', dataIndex: 'returned_at' },
              { title: '原因', dataIndex: 'reason', render: (v: unknown) => String(v ?? '') },
              { title: '状态', dataIndex: 'status' },
            ]}
          />
        </Card>
      )}
      <Modal title="材料退库" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={mut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const issue = issued.find((i) => String(i.id) === String(v.issue_id))
            const item = ((issue?.items as Record<string, unknown>[]) ?? [])[0]
            if (!issue || !item) { message.error('领用单无明细'); return }
            mut.mutate({ issue_id: v.issue_id, returned_at: v.returned_at, reason: v.reason, items: [{ issue_item_id: String(item.id), quantity: String(v.quantity) }] })
          }}
        >
          <Form.Item name="issue_id" label="原领用单" rules={[{ required: true }]}><Select options={issued.map((i) => ({ value: String(i.id), label: String(i.issue_no) }))} /></Form.Item>
          <Form.Item name="quantity" label="退库数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="returned_at" label="退库日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
          <Form.Item name="reason" label="原因"><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function LaborPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['labor-contracts', id], queryFn: () => listLaborContracts(id), enabled: !!id, retry: false })
  const partners = useQuery({ queryKey: ['partners', 'labor'], queryFn: () => listPartners({ partner_category: 'labor', status: 'active' }), retry: false })
  const teams = useQuery({ queryKey: ['labor-teams'], queryFn: () => listLaborTeams(), retry: false })
  const [open, setOpen] = useState(false)
  const [teamOpen, setTeamOpen] = useState(false)
  const [changeContract, setChangeContract] = useState<string | null>(null)
  const [form] = Form.useForm()
  const [teamForm] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['labor-contracts', id] })
    qc.invalidateQueries({ queryKey: ['labor-teams'] })
  }
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createLaborContract(id, b),
    onSuccess: () => { message.success('劳务合同已创建'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const teamMut = useMutation({ mutationFn: (b: Record<string, unknown>) => createLaborTeam(b), onSuccess: () => { setTeamOpen(false); invalidate() }, onError: (e) => message.error(errText(e)) })
  const submitMut = useMutation({ mutationFn: (cid: string) => submitLaborContract(id, cid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ cid, approve }: { cid: string; approve: boolean }) => reviewLaborContract(id, cid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>劳务合同</Typography.Title>
      <Card
        extra={(
          <Space>
            {hasPermission('labor.manage') ? <Button onClick={() => setTeamOpen(true)}>新建班组</Button> : null}
            {hasPermission('labor.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建劳务合同</Button> : null}
          </Space>
        )}
      >
        {q.error ? <ErrorState error={q.error} /> : (
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '合同编号', dataIndex: 'labor_contract_no' },
              { title: '名称', dataIndex: 'contract_name' },
              { title: '金额', dataIndex: 'contract_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' && hasPermission('labor.submit') ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('labor.review') ? [
                      { label: '通过', primary: true, onClick: () => reviewMut.mutate({ cid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ cid: String(r.id), approve: false }) },
                    ] : []),
                    { label: '变更', onClick: () => setChangeContract(String(r.id)) },
                  ]} />
                ),
              },
            ]}
          />
        )}
      </Card>
      {changeContract ? <ChangePanel projectId={id} parentId={changeContract} domain="labor_contract" onClose={() => setChangeContract(null)} /> : null}
      <Modal title="新建劳务合同" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form form={form} layout="vertical" onFinish={(v) => createMut.mutate({ labor_partner_id: v.labor_partner_id, team_id: v.team_id ?? null, contract_name: v.contract_name, items: [{ item_name: v.item_name, unit: v.unit ?? '', quantity: String(v.quantity), unit_price: String(v.unit_price) }] })}>
          <Form.Item name="labor_partner_id" label="劳务方" rules={[{ required: true }]}><Select options={((partners.data?.items ?? []) as Record<string, unknown>[]).map((p) => ({ value: String(p.id), label: String(p.name) }))} /></Form.Item>
          <Form.Item name="team_id" label="班组"><Select allowClear options={((teams.data?.items ?? []) as Record<string, unknown>[]).map((t) => ({ value: String(t.id), label: String(t.name) }))} /></Form.Item>
          <Form.Item name="contract_name" label="合同名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="item_name" label="工作内容" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="unit" label="单位"><Input /></Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="unit_price" label="单价" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
      <Modal title="新建班组" open={teamOpen} onCancel={() => setTeamOpen(false)} onOk={() => teamForm.submit()} confirmLoading={teamMut.isPending}>
        <Form form={teamForm} layout="vertical" onFinish={(v) => teamMut.mutate(v)}>
          <Form.Item name="name" label="班组名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="leader_name" label="负责人"><Input /></Form.Item>
          <Form.Item name="contact_phone" label="联系电话"><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function LaborWorkRecordsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['labor-work-records', id], queryFn: () => listLaborWorkRecords(id), enabled: !!id, retry: false })
  const contracts = useQuery({ queryKey: ['labor-contracts', id], queryFn: () => listLaborContracts(id), enabled: !!id, retry: false })
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => qc.invalidateQueries({ queryKey: ['labor-work-records', id] })
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createLaborWorkRecord(id, b),
    onSuccess: () => { message.success('工作量已记录'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (wid: string) => submitLaborWorkRecord(id, wid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ wid, approve }: { wid: string; approve: boolean }) => reviewLaborWorkRecord(id, wid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const approved = ((contracts.data?.items ?? []) as Record<string, unknown>[]).filter((c) => c.status === 'approved')
  return (
    <div>
      <Typography.Title level={4}>劳务工作量</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('labor.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>录入工作量</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '记录编号', dataIndex: 'record_no' },
              { title: '日期', dataIndex: 'work_date' },
              { title: '数量', dataIndex: 'quantity' },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'recorded' ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('labor.review') ? [
                      { label: '确认', primary: true, onClick: () => reviewMut.mutate({ wid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ wid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="录入工作量" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const c = approved.find((x) => String(x.id) === String(v.labor_contract_id))
            const item = ((c?.items as Record<string, unknown>[]) ?? [])[0]
            if (!c || !item) { message.error('劳务合同无明细'); return }
            createMut.mutate({ labor_contract_id: v.labor_contract_id, contract_item_id: String(item.id), work_date: v.work_date, quantity: String(v.quantity), description: v.description })
          }}
        >
          <Form.Item name="labor_contract_id" label="劳务合同" rules={[{ required: true }]}><Select options={approved.map((c) => ({ value: String(c.id), label: String(c.labor_contract_no) }))} /></Form.Item>
          <Form.Item name="work_date" label="工作日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
          <Form.Item name="quantity" label="工作量" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="description" label="工作内容"><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function LaborSettlementsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['labor-settlements', id], queryFn: () => listLaborSettlements(id), enabled: !!id, retry: false })
  const records = useQuery({ queryKey: ['labor-work-records', id], queryFn: () => listLaborWorkRecords(id), enabled: !!id, retry: false })
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['labor-settlements', id] })
    qc.invalidateQueries({ queryKey: ['project-payables', id] })
  }
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createLaborSettlement(id, b),
    onSuccess: () => { message.success('结算已创建'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const submitMut = useMutation({ mutationFn: (sid: string) => submitLaborSettlement(id, sid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ sid, approve }: { sid: string; approve: boolean }) => reviewLaborSettlement(id, sid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const confirmed = ((records.data?.items ?? []) as Record<string, unknown>[]).filter((r) => r.status === 'confirmed')
  return (
    <div>
      <Typography.Title level={4}>劳务结算</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('labor.settle') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>新建结算</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '结算编号', dataIndex: 'settlement_no' },
              { title: '金额', dataIndex: 'settlement_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('labor.review') ? [
                      { label: '确认结算', primary: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ sid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="新建劳务结算" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const rec = confirmed.find((r) => String(r.id) === String(v.record_id))
            if (!rec) { message.error('请选择已确认工作量'); return }
            createMut.mutate({ labor_contract_id: String(rec.labor_contract_id), items: [{ source_kind: 'work_record', source_id: String(rec.id), quantity: String(rec.quantity) }] })
          }}
        >
          <Form.Item name="record_id" label="已确认工作量" rules={[{ required: true }]}><Select options={confirmed.map((r) => ({ value: String(r.id), label: String(r.record_no) }))} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function PayablesPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['project-payables', id], queryFn: () => listPayables(id), enabled: !!id, retry: false })
  const summary = useQuery({ queryKey: ['payable-summary', id], queryFn: async () => (await import('../api/v010')).payableSummary(id), enabled: !!id, retry: false })
  const aging = useQuery({ queryKey: ['payable-aging', id], queryFn: async () => (await import('../api/v010')).payableAging(id), enabled: !!id, retry: false })
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['project-payables', id] })
    qc.invalidateQueries({ queryKey: ['payable-summary', id] })
    qc.invalidateQueries({ queryKey: ['project-payment-applications', id] })
  }
  const createMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createPaymentApplication(id, b),
    onSuccess: () => { message.success('付款申请已创建'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const payables = (q.data?.items ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Typography.Title level={4}>应付款</Typography.Title>
      <Card style={{ marginBottom: 16 }}>
        <Space size="large" wrap>
          <Statistic title="应付总额" value={money(summary.data?.total_payable)} />
          <Statistic title="已支付" value={money(summary.data?.paid_amount)} />
          <Statistic title="未支付" value={money(summary.data?.unpaid_amount)} />
          <Statistic title="已批准未付" value={money(summary.data?.approved_unpaid_amount)} />
        </Space>
        {Array.isArray(aging.data?.buckets) ? (
          <Space style={{ marginTop: 12 }} wrap>
            {(aging.data?.buckets as { label: string; amount: string }[]).map((b) => (
              <Tag key={b.label}>{b.label}: {money(b.amount)}</Tag>
            ))}
          </Space>
        ) : null}
      </Card>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('payables.manage') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>发起付款申请</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={payables}
            columns={[
              { title: '应付单号', dataIndex: 'payable_no' },
              { title: '来源', dataIndex: 'source_domain' },
              { title: '金额', dataIndex: 'total_amount', render: (v: unknown) => money(v) },
              { title: '已付', dataIndex: 'paid_amount', render: (v: unknown) => money(v) },
              { title: '到期日', dataIndex: 'due_date' },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
            ]}
          />
        </Card>
      )}
      <Modal title="发起付款申请" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={createMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            const payable = payables.find((p) => String(p.id) === String(v.payable_id))
            const item = ((payable?.items as Record<string, unknown>[]) ?? []).find((i) => i.status !== 'cancelled')
            if (!payable || !item) { message.error('应付无可申请明细'); return }
            createMut.mutate({ counterparty_id: String(payable.counterparty_id), items: [{ payable_item_id: String(item.id), applied_amount: String(v.amount) }] })
          }}
        >
          <Form.Item name="payable_id" label="应付单" rules={[{ required: true }]}><Select options={payables.filter((p) => p.status !== 'cancelled').map((p) => ({ value: String(p.id), label: `${String(p.payable_no)} (${money(p.total_amount)})` }))} /></Form.Item>
          <Form.Item name="amount" label="申请金额" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function PaymentApplicationsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['project-payment-applications', id], queryFn: () => listPaymentApplications(id), enabled: !!id, retry: false })
  const qc = useQueryClient()
  const invalidate = () => ['project-payment-applications', 'project-payables', 'project-supplier-payments', 'payable-summary'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  const submitMut = useMutation({ mutationFn: (aid: string) => submitPaymentApplication(id, aid), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  const reviewMut = useMutation({ mutationFn: ({ aid, approve }: { aid: string; approve: boolean }) => reviewPaymentApplication(id, aid, approve), onSuccess: invalidate, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>付款申请</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={(q.data?.items ?? []) as Record<string, unknown>[]}
            columns={[
              { title: '申请单号', dataIndex: 'application_no' },
              { title: '申请金额', dataIndex: 'total_applied_amount', render: (v: unknown) => money(v) },
              { title: '批准金额', dataIndex: 'total_approved_amount', render: (v: unknown) => money(v) },
              { title: '已支付', dataIndex: 'paid_amount', render: (v: unknown) => money(v) },
              { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={[
                    ...(r.status === 'draft' && hasPermission('payables.submit') ? [{ label: '提交', onClick: () => submitMut.mutate(String(r.id)) }] : []),
                    ...(r.status === 'submitted' && hasPermission('payables.review') ? [
                      { label: '批准', primary: true, onClick: () => reviewMut.mutate({ aid: String(r.id), approve: true }) },
                      { label: '驳回', danger: true, onClick: () => reviewMut.mutate({ aid: String(r.id), approve: false }) },
                    ] : []),
                  ]} />
                ),
              },
            ]}
          />
        </Card>
      )}
    </div>
  )
}

export function SupplierPaymentsPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const q = useQuery({ queryKey: ['project-supplier-payments', id], queryFn: () => listSupplierPayments(id), enabled: !!id, retry: false })
  const apps = useQuery({ queryKey: ['project-payment-applications', id], queryFn: () => listPaymentApplications(id), enabled: !!id, retry: false })
  const reversals = useQuery({ queryKey: ['payment-reversals', id], queryFn: () => listPaymentReversals(id), enabled: !!id, retry: false })
  void reversals
  const [open, setOpen] = useState(false)
  const [revOpen, setRevOpen] = useState(false)
  const [form] = Form.useForm()
  const [revForm] = Form.useForm()
  const qc = useQueryClient()
  const invalidate = () => ['project-supplier-payments', 'project-payment-applications', 'project-payables', 'payable-summary', 'payment-reversals'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  const payMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => registerSupplierPayment(id, b, crypto.randomUUID()),
    onSuccess: () => { message.success('支付已登记'); setOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const revMut = useMutation({
    mutationFn: (b: Record<string, unknown>) => createPaymentReversal(id, b),
    onSuccess: () => { message.success('支付已冲销'); setRevOpen(false); invalidate() },
    onError: (e) => message.error(errText(e)),
  })
  const approvedApps = ((apps.data?.items ?? []) as Record<string, unknown>[]).filter((a) => a.status === 'approved')
  const payments = (q.data?.items ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Typography.Title level={4}>支付登记</Typography.Title>
      {q.error ? <ErrorState error={q.error} /> : (
        <Card extra={hasPermission('payables.pay') ? <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>登记支付</Button> : null}>
          <Table
            rowKey="id"
            loading={q.isLoading}
            dataSource={payments}
            columns={[
              { title: '支付单号', dataIndex: 'payment_no' },
              { title: '支付日期', dataIndex: 'paid_at' },
              { title: '支付金额', dataIndex: 'amount', render: (v: unknown) => money(v) },
              { title: '已冲销', dataIndex: 'reversed_amount', render: (v: unknown) => money(v) },
              { title: '方式', dataIndex: 'payment_method' },
              {
                title: '操作',
                render: (_, r) => (
                  <ActionButtons actions={hasPermission('payables.reverse') ? [{ label: '冲销', danger: true, onClick: () => { revForm.setFieldsValue({ payment_id: String(r.id) }); setRevOpen(true) } }] : []} />
                ),
              },
            ]}
          />
        </Card>
      )}
      <Modal title="登记支付" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={payMut.isPending}>
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            payMut.mutate({ application_id: v.application_id, paid_at: v.paid_at, payment_method: v.payment_method ?? 'transfer', items: [{ payable_item_id: v.payable_item_id, amount: String(v.amount) }] })
          }}
        >
          <Form.Item name="application_id" label="已批准付款申请" rules={[{ required: true }]}><Select options={approvedApps.map((a) => ({ value: String(a.id), label: `${String(a.application_no)} (${money(a.total_approved_amount)})` }))} /></Form.Item>
          <Form.Item name="payable_item_id" label="应付明细ID" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="amount" label="支付金额" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="paid_at" label="支付日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
          <Form.Item name="payment_method" label="支付方式"><Input placeholder="transfer" /></Form.Item>
        </Form>
      </Modal>
      <Modal title="支付冲销" open={revOpen} onCancel={() => setRevOpen(false)} onOk={() => revForm.submit()} confirmLoading={revMut.isPending}>
        <Form
          form={revForm}
          layout="vertical"
          onFinish={(v) => {
            const p = payments.find((x) => String(x.id) === String(v.payment_id))
            if (!p) { message.error('支付单不存在'); return }
            revMut.mutate({ payment_id: v.payment_id, reversed_at: v.reversed_at, amount: String(v.amount), reason: v.reason })
          }}
        >
          <Form.Item name="payment_id" label="支付单" rules={[{ required: true }]}><Select options={payments.map((p) => ({ value: String(p.id), label: String(p.payment_no) }))} /></Form.Item>
          <Form.Item name="amount" label="冲销金额" rules={[{ required: true }]}><InputNumber stringMode style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="reversed_at" label="冲销日期" rules={[{ required: true }]}><Input placeholder="YYYY-MM-DD" /></Form.Item>
          <Form.Item name="reason" label="冲销原因" rules={[{ required: true }]}><Input /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export function CostReconciliationPage() {
  const { id = '' } = useParams()
  const message = useModal()
  const errText = useErr()
  const { hasPermission } = useAuth()
  const quadrants = useQuery({ queryKey: ['four-quadrants', id], queryFn: () => getFourQuadrants(id), enabled: !!id, retry: false })
  const runs = useQuery({ queryKey: ['reconciliations', id], queryFn: () => listReconciliations(id), enabled: !!id, retry: false })
  const issues = useQuery({ queryKey: ['reconciliation-issues', id], queryFn: () => listReconciliationIssues(id), enabled: !!id, retry: false })
  const qc = useQueryClient()
  const invalidate = () => ['reconciliations', 'reconciliation-issues'].forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }))
  const runMut = useMutation({ mutationFn: () => runReconciliation(id), onSuccess: () => { message.success('对账完成'); invalidate() }, onError: (e) => message.error(errText(e)) })
  return (
    <div>
      <Typography.Title level={4}>成本对账</Typography.Title>
      <Card>
        <Space size="large" wrap>
          <Statistic title="目标成本" value={money(quadrants.data?.budget_amount)} />
          <Statistic title="有效承诺" value={money(quadrants.data?.commitment_amount)} />
          <Statistic title="实际成本" value={money(quadrants.data?.actual_amount)} />
          <Statistic title="已支付" value={money(quadrants.data?.paid_amount)} />
          {hasPermission('cost.reconcile') ? <Button type="primary" loading={runMut.isPending} onClick={() => runMut.mutate()}>执行对账</Button> : null}
        </Space>
      </Card>
      <Card title="对账运行" style={{ marginTop: 16 }}>
        <Table
          rowKey="id"
          size="small"
          loading={runs.isLoading}
          dataSource={(runs.data?.items ?? []) as Record<string, unknown>[]}
          columns={[
            { title: '批次号', dataIndex: 'run_no' },
            { title: '状态', dataIndex: 'status' },
            { title: '差异数', render: (_, r) => String(((r.summary as Record<string, unknown>)?.issue_count) ?? '-') },
            { title: '创建时间', dataIndex: 'created_at' },
          ]}
        />
      </Card>
      <Card title="差异问题" style={{ marginTop: 16 }}>
        <Table
          rowKey="id"
          size="small"
          loading={issues.isLoading}
          dataSource={(issues.data?.items ?? []) as Record<string, unknown>[]}
          columns={[
            { title: '检查项', dataIndex: 'check_code' },
            { title: '级别', dataIndex: 'severity' },
            { title: '期望值', dataIndex: 'expected_amount' },
            { title: '实际值', dataIndex: 'actual_amount' },
            { title: '差额', dataIndex: 'difference_amount' },
            { title: '状态', dataIndex: 'status' },
          ]}
        />
      </Card>
    </div>
  )
}
