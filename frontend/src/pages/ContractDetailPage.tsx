import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import dayjs, { type Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  DatePicker,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Result,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  createContractChange,
  createPaymentPlan,
  getContract,
  getPaymentSummary,
  listContractChanges,
  listContractVersions,
  listPaymentPlans,
  listReceipts,
  registerReceipt,
  reviewContract,
  reviewContractChange,
  reverseReceipt,
  submitContract,
  submitContractChange,
  updateContract,
  updateContractChange,
  updatePaymentPlan,
} from '../api/contracts'
import type {
  ContractChange,
  ContractChangeCreateInput,
  ContractReviewInput,
  ContractUpdateInput,
  ContractVersion,
  PaymentPlan,
  PaymentPlanCreateInput,
  PaymentPlanUpdateInput,
  PaymentReceipt,
  PaymentReceiptCreateInput,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import {
  contractChangeStatus,
  contractStatus,
  contractTypeLabel,
  formatDate,
  formatDateTime,
  formatMoney,
  paymentMethodLabel,
  paymentPlanStatus,
  receiptStatus,
} from '../utils/format'

const CONTRACT_TYPE_OPTIONS = [
  { value: 'construction', label: '施工合同' },
  { value: 'subcontract', label: '分包合同' },
  { value: 'labor', label: '劳务合同' },
  { value: 'equipment_purchase', label: '设备采购合同' },
  { value: 'material_purchase', label: '材料采购合同' },
  { value: 'service', label: '服务合同' },
  { value: 'other', label: '其他合同' },
]

const CHANGE_TYPE_OPTIONS = [
  { value: 'amount', label: '金额变更' },
  { value: 'scope', label: '范围变更' },
  { value: 'schedule', label: '工期变更' },
  { value: 'other', label: '其他变更' },
]

const PAYMENT_METHOD_OPTIONS = [
  { value: 'transfer', label: '银行转账' },
  { value: 'cash', label: '现金' },
  { value: 'cheque', label: '支票' },
  { value: 'other', label: '其他' },
]

interface ContractEditValues {
  contract_name: string
  contract_type: string
  counterparty_name: string
  counterparty_type?: string
  signed_at?: Dayjs | null
  effective_at?: Dayjs | null
  expired_at?: Dayjs | null
  original_amount: number
  currency: string
  description?: string
}

interface ReviewValues {
  comment?: string
}

interface ChangeValues {
  change_no?: string
  change_type: string
  change_reason: string
  amount_delta: number
}

interface PlanValues {
  plan_no?: string
  installment_name: string
  planned_amount: number
  planned_date: Dayjs
  condition_description?: string
}

interface ReceiptValues {
  receipt_no: string
  payment_plan_id?: string
  received_amount: number
  received_at: Dayjs
  payment_method?: string
  reference_no?: string
  description?: string
}

interface ReverseValues {
  reason: string
}

type ReviewTarget = {
  target: 'contract' | 'change'
  id: string
  title: string
  approve: boolean
}

function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `receipt-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

const IDEMPOTENCY_FIELD_LABELS: Record<string, string> = {
  contract_id: '合同',
  payment_plan_id: '付款计划',
  receipt_no: '收据编号',
  received_amount: '收款金额',
  received_at: '收款日期',
  payment_method: '收款方式',
  reference_no: '参考单号',
  description: '备注',
  request_payload: '请求内容',
}

/** Mismatched business fields reported by a 409 idempotency_key_conflict. */
function idempotencyConflictFields(error: unknown): string[] {
  if (!isApiError(error) || !error.isIdempotencyConflict) {
    return []
  }
  const details = error.details
  if (!details || typeof details !== 'object') {
    return []
  }
  const fields = (details as { mismatched_fields?: unknown }).mismatched_fields
  if (!Array.isArray(fields)) {
    return []
  }
  return fields.map((field) => IDEMPOTENCY_FIELD_LABELS[String(field)] ?? String(field))
}

function toDateValue(value: string | null): Dayjs | undefined {
  return value ? dayjs(value) : undefined
}

function snapshotMoney(
  snapshot: Record<string, unknown>,
  key: string,
  currency: string,
): string {
  const value = snapshot[key]
  if (typeof value !== 'string' && typeof value !== 'number') return '—'
  return formatMoney(value, currency)
}

function snapshotStatus(snapshot: Record<string, unknown>): string {
  const value = snapshot.status
  return typeof value === 'string' ? value : ''
}

export function ContractDetailPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { id = '' } = useParams<{ id: string }>()
  const [searchParams] = useSearchParams()
  const tenantId = tenant?.id ?? 'none'
  const canRead = hasPermission('contract.read')
  const canManage = hasPermission('contract.manage')
  const canReview = hasPermission('contract.review')
  const canManagePayment = hasPermission('payment.manage')
  const [activeTab, setActiveTab] = useState(() => {
    const initial = searchParams.get('tab')
    return initial && ['info', 'changes', 'versions', 'plans', 'receipts'].includes(initial)
      ? initial
      : 'info'
  })

  const [editOpen, setEditOpen] = useState(false)
  const [savingContract, setSavingContract] = useState(false)
  const [editError, setEditError] = useState<unknown>(null)
  const [reviewTarget, setReviewTarget] = useState<ReviewTarget | null>(null)
  const [reviewing, setReviewing] = useState(false)
  const [reviewError, setReviewError] = useState<unknown>(null)
  const [changeOpen, setChangeOpen] = useState(false)
  const [editingChange, setEditingChange] = useState<ContractChange | null>(null)
  const [savingChange, setSavingChange] = useState(false)
  const [changeError, setChangeError] = useState<unknown>(null)
  const [planOpen, setPlanOpen] = useState(false)
  const [editingPlan, setEditingPlan] = useState<PaymentPlan | null>(null)
  const [savingPlan, setSavingPlan] = useState(false)
  const [planError, setPlanError] = useState<unknown>(null)
  const [receiptOpen, setReceiptOpen] = useState(false)
  const [receiptKey, setReceiptKey] = useState('')
  const [savingReceipt, setSavingReceipt] = useState(false)
  const [receiptError, setReceiptError] = useState<unknown>(null)
  const [reverseTarget, setReverseTarget] = useState<PaymentReceipt | null>(null)
  const [reversing, setReversing] = useState(false)
  const [reverseError, setReverseError] = useState<unknown>(null)

  const [editForm] = Form.useForm<ContractEditValues>()
  const [reviewForm] = Form.useForm<ReviewValues>()
  const [changeForm] = Form.useForm<ChangeValues>()
  const [planForm] = Form.useForm<PlanValues>()
  const [receiptForm] = Form.useForm<ReceiptValues>()
  const [reverseForm] = Form.useForm<ReverseValues>()

  const contractQuery = useQuery({
    queryKey: ['contract', tenantId, id],
    queryFn: () => getContract(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })
  const summaryQuery = useQuery({
    queryKey: ['contract-payment-summary', tenantId, id],
    queryFn: () => getPaymentSummary(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })
  const versionsQuery = useQuery({
    queryKey: ['contract-versions', tenantId, id],
    queryFn: () => listContractVersions(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })
  const changesQuery = useQuery({
    queryKey: ['contract-changes', tenantId, id],
    queryFn: () => listContractChanges(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })
  const plansQuery = useQuery({
    queryKey: ['contract-payment-plans', tenantId, id],
    queryFn: () => listPaymentPlans(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })
  const receiptsQuery = useQuery({
    queryKey: ['contract-receipts', tenantId, id],
    queryFn: () => listReceipts(id),
    enabled: Boolean(tenant?.id) && Boolean(id) && canRead,
  })

  const invalidateContract = () => {
    const keys = [
      ['contract', tenantId, id],
      ['contract-payment-summary', tenantId, id],
      ['contract-versions', tenantId, id],
      ['contract-changes', tenantId, id],
      ['contract-payment-plans', tenantId, id],
      ['contract-receipts', tenantId, id],
      ['contracts', tenantId],
      ['enterprise-workbench'],
    ]
    return Promise.all(keys.map((key) => queryClient.invalidateQueries({ queryKey: key })))
  }

  const submitMutation = useMutation({
    mutationFn: () => submitContract(id),
    onSuccess: async () => {
      message.success('合同已提交审核')
      await invalidateContract()
    },
    onError: (error) => message.error(errorMessage(error, '提交审核失败')),
  })

  const submitChangeMutation = useMutation({
    mutationFn: (changeId: string) => submitContractChange(changeId),
    onSuccess: async () => {
      message.success('合同变更已提交审核')
      await invalidateContract()
    },
    onError: (error) => message.error(errorMessage(error, '提交变更失败')),
  })

  const cancelPlanMutation = useMutation({
    mutationFn: (planId: string) => updatePaymentPlan(planId, { cancelled: true }),
    onSuccess: async () => {
      message.success('付款计划已取消')
      await invalidateContract()
    },
    onError: (error) => message.error(errorMessage(error, '取消付款计划失败')),
  })

  const planNameMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const plan of plansQuery.data ?? []) {
      map.set(plan.id, `${plan.installment_name}（${plan.plan_no}）`)
    }
    return map
  }, [plansQuery.data])

  if (!canRead) {
    return (
      <div className="page">
        <PageHeader title="合同详情" />
        <Alert
          type="info"
          showIcon
          message="缺少合同查看权限"
          description="当前账号没有「查看合同」权限，无法查看合同详情。"
        />
      </div>
    )
  }

  if (contractQuery.isLoading) {
    return (
      <div className="page">
        <LoadingBlock tip="正在加载合同详情…" />
      </div>
    )
  }

  if (contractQuery.isError) {
    if (isApiError(contractQuery.error) && contractQuery.error.isNotFound) {
      return (
        <Result
          status="404"
          title="合同不存在"
          subTitle="合同可能已被删除，或您没有访问该合同所在项目的权限。"
          extra={
            <Button type="primary" onClick={() => navigate('/contracts')}>
              返回合同列表
            </Button>
          }
        />
      )
    }
    if (isApiError(contractQuery.error) && contractQuery.error.isForbidden) {
      return (
        <Result
          status="403"
          title="无权查看合同"
          subTitle={errorMessage(contractQuery.error, '当前账号没有查看该合同的权限。')}
          extra={
            <Button type="primary" onClick={() => navigate('/contracts')}>
              返回合同列表
            </Button>
          }
        />
      )
    }
    return (
      <div className="page">
        <ErrorState
          error={contractQuery.error}
          onRetry={() => void contractQuery.refetch()}
          title="合同详情加载失败"
        />
      </div>
    )
  }

  const contract = contractQuery.data
  if (!contract) {
    return (
      <Result
        status="404"
        title="合同不存在"
        extra={
          <Button type="primary" onClick={() => navigate('/contracts')}>
            返回合同列表
          </Button>
        }
      />
    )
  }

  const statusMeta = contractStatus(contract.status)

  const openReview = (target: ReviewTarget) => {
    setReviewError(null)
    setReviewTarget(target)
  }

  const handleReview = async (values: ReviewValues) => {
    if (!reviewTarget) return
    setReviewing(true)
    setReviewError(null)
    try {
      const payload: ContractReviewInput = {
        approve: reviewTarget.approve,
        comment: values.comment?.trim() || null,
      }
      if (reviewTarget.target === 'contract') {
        await reviewContract(reviewTarget.id, payload)
        message.success(reviewTarget.approve ? '合同审核通过，已生效' : '合同已驳回')
      } else {
        await reviewContractChange(reviewTarget.id, payload)
        message.success(reviewTarget.approve ? '合同变更已批准' : '合同变更已驳回')
      }
      setReviewTarget(null)
      await invalidateContract()
    } catch (error) {
      setReviewError(error)
    } finally {
      setReviewing(false)
    }
  }

  const handleUpdateContract = async (values: ContractEditValues) => {
    setSavingContract(true)
    setEditError(null)
    try {
      const input: ContractUpdateInput = {
        contract_name: values.contract_name.trim(),
        contract_type: values.contract_type,
        counterparty_name: values.counterparty_name.trim(),
        counterparty_type: values.counterparty_type?.trim() || null,
        signed_at: values.signed_at?.format('YYYY-MM-DD') ?? null,
        effective_at: values.effective_at?.format('YYYY-MM-DD') ?? null,
        expired_at: values.expired_at?.format('YYYY-MM-DD') ?? null,
        original_amount: Number(values.original_amount).toFixed(2),
        currency: values.currency.trim().toUpperCase(),
        description: values.description?.trim() || null,
      }
      await updateContract(id, input)
      message.success('合同草稿已保存')
      setEditOpen(false)
      await invalidateContract()
    } catch (error) {
      setEditError(error)
    } finally {
      setSavingContract(false)
    }
  }

  const openChangeModal = (change: ContractChange | null) => {
    setChangeError(null)
    setEditingChange(change)
    setChangeOpen(true)
  }

  const handleSaveChange = async (values: ChangeValues) => {
    setSavingChange(true)
    setChangeError(null)
    try {
      const input: ContractChangeCreateInput = {
        change_no: values.change_no?.trim() || null,
        change_type: values.change_type || 'amount',
        change_reason: values.change_reason.trim(),
        amount_delta: Number(values.amount_delta).toFixed(2),
      }
      if (editingChange) {
        await updateContractChange(editingChange.id, input)
        message.success('合同变更草稿已更新')
      } else {
        await createContractChange(id, input)
        message.success('合同变更草稿已创建')
      }
      setChangeOpen(false)
      setEditingChange(null)
      await invalidateContract()
    } catch (error) {
      setChangeError(error)
    } finally {
      setSavingChange(false)
    }
  }

  const openPlanModal = (plan: PaymentPlan | null) => {
    setPlanError(null)
    setEditingPlan(plan)
    setPlanOpen(true)
  }

  const handleSavePlan = async (values: PlanValues) => {
    setSavingPlan(true)
    setPlanError(null)
    try {
      if (editingPlan) {
        const input: PaymentPlanUpdateInput = {
          installment_name: values.installment_name.trim(),
          planned_amount: Number(values.planned_amount).toFixed(2),
          planned_date: values.planned_date.format('YYYY-MM-DD'),
          condition_description: values.condition_description?.trim() || null,
        }
        await updatePaymentPlan(editingPlan.id, input)
        message.success('付款计划已更新')
      } else {
        const input: PaymentPlanCreateInput = {
          plan_no: values.plan_no?.trim() || null,
          installment_name: values.installment_name.trim(),
          planned_amount: Number(values.planned_amount).toFixed(2),
          planned_date: values.planned_date.format('YYYY-MM-DD'),
          condition_description: values.condition_description?.trim() || null,
        }
        await createPaymentPlan(id, input)
        message.success('付款计划已创建')
      }
      setPlanOpen(false)
      setEditingPlan(null)
      await invalidateContract()
    } catch (error) {
      setPlanError(error)
    } finally {
      setSavingPlan(false)
    }
  }

  const openReceiptModal = () => {
    setReceiptError(null)
    setReceiptKey(newIdempotencyKey())
    setReceiptOpen(true)
  }

  const handleRegisterReceipt = async (values: ReceiptValues) => {
    setSavingReceipt(true)
    setReceiptError(null)
    try {
      const input: PaymentReceiptCreateInput = {
        receipt_no: values.receipt_no.trim(),
        payment_plan_id: values.payment_plan_id || null,
        received_amount: Number(values.received_amount).toFixed(2),
        received_at: values.received_at.format('YYYY-MM-DD'),
        payment_method: values.payment_method || 'transfer',
        reference_no: values.reference_no?.trim() || null,
        description: values.description?.trim() || null,
      }
      await registerReceipt(id, input, receiptKey)
      message.success('收款已登记')
      setReceiptOpen(false)
      setReceiptKey(newIdempotencyKey())
      await invalidateContract()
    } catch (error) {
      if (isApiError(error) && error.isIdempotencyConflict) {
        // The key was already used for a different receipt payload: keep the user's
        // edited form values, and mint a fresh key so the next submit is a new request.
        await invalidateContract()
        setReceiptKey(newIdempotencyKey())
        setReceiptError(error)
        return
      }
      setReceiptError(error)
    } finally {
      setSavingReceipt(false)
    }
  }

  const openReverseModal = (receipt: PaymentReceipt) => {
    setReverseError(null)
    setReverseTarget(receipt)
  }

  const handleReverse = async (values: ReverseValues) => {
    if (!reverseTarget) return
    setReversing(true)
    setReverseError(null)
    try {
      await reverseReceipt(reverseTarget.id, values.reason.trim())
      message.success('收款记录已冲销')
      setReverseTarget(null)
      await invalidateContract()
    } catch (error) {
      setReverseError(error)
    } finally {
      setReversing(false)
    }
  }

  const canEditDraft = canManage && contract.status === 'draft'
  const canSubmitContract = canManage && contract.status === 'draft'
  const canReviewContract = canReview && contract.status === 'submitted'
  const canChangeContract = canManage && contract.status === 'active'
  const canCreatePlan = canManage && contract.status === 'active'
  const canCreateReceipt = canManage && contract.status === 'active'

  const editInitialValues: ContractEditValues = {
    contract_name: contract.contract_name,
    contract_type: contract.contract_type,
    counterparty_name: contract.counterparty_name,
    counterparty_type: contract.counterparty_type ?? '',
    signed_at: toDateValue(contract.signed_at),
    effective_at: toDateValue(contract.effective_at),
    expired_at: toDateValue(contract.expired_at),
    original_amount: Number(contract.original_amount),
    currency: contract.currency,
    description: contract.description ?? '',
  }

  const infoTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Card
        title="合同信息"
        extra={
          <Space wrap>
            {canEditDraft ? (
              <Button
                onClick={() => {
                  setEditError(null)
                  setEditOpen(true)
                }}
              >
                编辑草稿
              </Button>
            ) : null}
            {canSubmitContract ? (
              <Popconfirm
                title="提交合同审核"
                description="提交后合同进入待审核状态，草稿不可再编辑。"
                okText="确认提交"
                cancelText="取消"
                onConfirm={() => submitMutation.mutate()}
              >
                <Button type="primary" loading={submitMutation.isPending}>
                  提交审核
                </Button>
              </Popconfirm>
            ) : null}
            {canReviewContract ? (
              <>
                <Button
                  type="primary"
                  onClick={() =>
                    openReview({
                      target: 'contract',
                      id: contract.id,
                      title: `审核合同「${contract.contract_name}」`,
                      approve: true,
                    })
                  }
                >
                  审核通过
                </Button>
                <Button
                  danger
                  onClick={() =>
                    openReview({
                      target: 'contract',
                      id: contract.id,
                      title: `驳回合同「${contract.contract_name}」`,
                      approve: false,
                    })
                  }
                >
                  驳回
                </Button>
              </>
            ) : null}
          </Space>
        }
      >
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <Descriptions
            bordered
            size="small"
            column={{ xs: 1, sm: 1, md: 2 }}
            items={[
              {
                key: 'no',
                label: '合同编号',
                children: <Typography.Text code>{contract.contract_no}</Typography.Text>,
              },
              {
                key: 'status',
                label: '状态',
                children: <Tag color={statusMeta.color}>{statusMeta.label}</Tag>,
              },
              { key: 'name', label: '合同名称', children: contract.contract_name, span: 2 },
              {
                key: 'type',
                label: '合同类型',
                children: contractTypeLabel(contract.contract_type),
              },
              { key: 'counterparty', label: '相对方', children: contract.counterparty_name },
              {
                key: 'counterparty_type',
                label: '相对方类型',
                children: contract.counterparty_type ?? '—',
              },
              { key: 'currency', label: '币种', children: contract.currency },
              { key: 'created', label: '创建时间', children: formatDateTime(contract.created_at) },
              { key: 'signed_at', label: '签订日期', children: formatDate(contract.signed_at) },
              { key: 'effective_at', label: '生效日期', children: formatDate(contract.effective_at) },
              { key: 'expired_at', label: '到期日期', children: formatDate(contract.expired_at) },
              { key: 'updated', label: '更新时间', children: formatDateTime(contract.updated_at) },
              {
                key: 'description',
                label: '合同说明',
                children: contract.description ?? '—',
              },
            ]}
          />
          <Row gutter={[16, 16]}>
            <Col xs={12} md={8} lg={4}>
              <Card size="small">
                <Statistic
                  title="原始金额"
                  value={formatMoney(contract.original_amount, contract.currency)}
                />
              </Card>
            </Col>
            <Col xs={12} md={8} lg={4}>
              <Card size="small">
                <Statistic
                  title="变更金额"
                  value={formatMoney(contract.change_amount, contract.currency)}
                />
              </Card>
            </Col>
            <Col xs={12} md={8} lg={5}>
              <Card size="small">
                <Statistic
                  title="当前合同金额"
                  value={formatMoney(contract.current_amount, contract.currency)}
                />
              </Card>
            </Col>
            <Col xs={12} md={8} lg={5}>
              <Card size="small">
                <Statistic
                  title="已收款"
                  value={formatMoney(contract.received_amount, contract.currency)}
                />
              </Card>
            </Col>
            <Col xs={12} md={8} lg={6}>
              <Card size="small">
                <Statistic
                  title="待收款"
                  value={formatMoney(contract.outstanding_amount, contract.currency)}
                />
              </Card>
            </Col>
          </Row>
        </Space>
      </Card>

      <Card title="收付款汇总">
        {summaryQuery.isLoading ? (
          <LoadingBlock tip="正在加载收付款汇总…" />
        ) : summaryQuery.isError ? (
          <ErrorState
            error={summaryQuery.error}
            onRetry={() => void summaryQuery.refetch()}
            title="收付款汇总加载失败"
          />
        ) : summaryQuery.data ? (
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Statistic
                title="当前合同金额"
                value={formatMoney(summaryQuery.data.current_amount, summaryQuery.data.currency)}
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="计划收款"
                value={formatMoney(summaryQuery.data.planned_amount, summaryQuery.data.currency)}
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="累计已收款"
                value={formatMoney(summaryQuery.data.received_amount, summaryQuery.data.currency)}
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="待收款"
                value={formatMoney(summaryQuery.data.outstanding_amount, summaryQuery.data.currency)}
              />
            </Col>
          </Row>
        ) : (
          <EmptyState description="暂无收付款汇总" />
        )}
      </Card>
    </Space>
  )

  const changeColumns: TableColumnsType<ContractChange> = [
    {
      title: '变更编号',
      dataIndex: 'change_no',
      key: 'change_no',
      width: 120,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '类型',
      dataIndex: 'change_type',
      key: 'change_type',
      width: 100,
      render: (value: string) =>
        CHANGE_TYPE_OPTIONS.find((item) => item.value === value)?.label ?? value,
    },
    { title: '变更原因', dataIndex: 'change_reason', key: 'change_reason' },
    {
      title: '变更金额',
      dataIndex: 'amount_delta',
      key: 'amount_delta',
      width: 140,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '变更后金额',
      dataIndex: 'proposed_amount',
      key: 'proposed_amount',
      width: 140,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const meta = contractChangeStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '审核意见',
      dataIndex: 'review_comment',
      key: 'review_comment',
      width: 160,
      render: (value: string | null) => value || '—',
    },
    {
      title: '操作',
      key: 'actions',
      width: 180,
      fixed: 'right',
      render: (_, record) => (
        <Space size={4} wrap>
          {record.status === 'draft' && canManage ? (
            <>
              <Button size="small" type="link" onClick={() => openChangeModal(record)}>
                编辑
              </Button>
              <Popconfirm
                title="提交合同变更"
                description="提交后进入待审核状态，不可再编辑。"
                okText="确认提交"
                cancelText="取消"
                onConfirm={() => submitChangeMutation.mutate(record.id)}
              >
                <Button size="small" type="link" loading={submitChangeMutation.isPending}>
                  提交审核
                </Button>
              </Popconfirm>
            </>
          ) : null}
          {record.status === 'submitted' && canReview ? (
            <>
              <Button
                size="small"
                type="link"
                onClick={() =>
                  openReview({
                    target: 'change',
                    id: record.id,
                    title: `审核合同变更「${record.change_no}」`,
                    approve: true,
                  })
                }
              >
                审核通过
              </Button>
              <Button
                size="small"
                type="link"
                danger
                onClick={() =>
                  openReview({
                    target: 'change',
                    id: record.id,
                    title: `驳回合同变更「${record.change_no}」`,
                    approve: false,
                  })
                }
              >
                驳回
              </Button>
            </>
          ) : null}
          {record.status !== 'draft' && !(record.status === 'submitted' && canReview) ? (
            <Typography.Text type="secondary">—</Typography.Text>
          ) : null}
        </Space>
      ),
    },
  ]

  const changesTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <div className="toolbar">
        <Typography.Text type="secondary">
          仅生效中的合同可发起变更；变更批准后更新合同当前金额并生成版本记录。
        </Typography.Text>
        {canChangeContract ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openChangeModal(null)}>
            新增变更
          </Button>
        ) : canManage ? (
          <Typography.Text type="secondary">合同生效后可发起变更</Typography.Text>
        ) : null}
      </div>
      {changesQuery.isError ? (
        <ErrorState
          error={changesQuery.error}
          onRetry={() => void changesQuery.refetch()}
          title="合同变更加载失败"
        />
      ) : null}
      <Card>
        {changesQuery.isLoading ? (
          <LoadingBlock tip="正在加载合同变更…" />
        ) : (changesQuery.data?.length ?? 0) === 0 ? (
          <EmptyState description="暂无合同变更" />
        ) : (
          <Table<ContractChange>
            rowKey="id"
            size="small"
            columns={changeColumns}
            dataSource={changesQuery.data ?? []}
            loading={changesQuery.isFetching}
            pagination={false}
            scroll={{ x: 1200 }}
          />
        )}
      </Card>
    </Space>
  )

  const versionsTab = (
    <Card title="合同版本历史">
      {versionsQuery.isError ? (
        <ErrorState
          error={versionsQuery.error}
          onRetry={() => void versionsQuery.refetch()}
          title="版本历史加载失败"
        />
      ) : null}
      {versionsQuery.isLoading ? (
        <LoadingBlock tip="正在加载版本历史…" />
      ) : (versionsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState description="暂无合同版本">
          <Typography.Text type="secondary">
            合同审核生效或变更批准后会生成版本快照。
          </Typography.Text>
        </EmptyState>
      ) : (
        <Table<ContractVersion>
          rowKey="id"
          size="small"
          dataSource={versionsQuery.data ?? []}
          loading={versionsQuery.isFetching}
          pagination={false}
          scroll={{ x: 900 }}
          columns={[
            {
              title: '版本',
              dataIndex: 'version_no',
              width: 90,
              render: (value: number) => <Tag color="blue">v{value}</Tag>,
            },
            {
              title: '变更摘要',
              dataIndex: 'change_summary',
              render: (value: string | null) => value || '—',
            },
            {
              title: '原始金额',
              key: 'original_amount',
              width: 150,
              align: 'right',
              render: (_, record) =>
                snapshotMoney(record.snapshot, 'original_amount', contract.currency),
            },
            {
              title: '当前金额',
              key: 'current_amount',
              width: 150,
              align: 'right',
              render: (_, record) =>
                snapshotMoney(record.snapshot, 'current_amount', contract.currency),
            },
            {
              title: '状态',
              key: 'status',
              width: 100,
              render: (_, record) => {
                const status = snapshotStatus(record.snapshot)
                return status ? (
                  <Tag color={contractStatus(status).color}>{contractStatus(status).label}</Tag>
                ) : (
                  '—'
                )
              },
            },
            {
              title: '生成时间',
              dataIndex: 'created_at',
              width: 180,
              render: (value: string) => formatDateTime(value),
            },
          ]}
        />
      )}
    </Card>
  )

  const planColumns: TableColumnsType<PaymentPlan> = [
    {
      title: '计划编号',
      dataIndex: 'plan_no',
      key: 'plan_no',
      width: 120,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    { title: '期次名称', dataIndex: 'installment_name', key: 'installment_name', width: 160 },
    {
      title: '计划金额',
      dataIndex: 'planned_amount',
      key: 'planned_amount',
      width: 140,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '计划日期',
      dataIndex: 'planned_date',
      key: 'planned_date',
      width: 110,
      render: (value: string) => formatDate(value),
    },
    {
      title: '已收款',
      dataIndex: 'received_amount',
      key: 'received_amount',
      width: 130,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '待收款',
      dataIndex: 'remaining_amount',
      key: 'remaining_amount',
      width: 130,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (value: string) => {
        const meta = paymentPlanStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '收款条件',
      dataIndex: 'condition_description',
      key: 'condition_description',
      width: 180,
      ellipsis: true,
      render: (value: string | null) => value || '—',
    },
    {
      title: '操作',
      key: 'actions',
      width: 170,
      fixed: 'right',
      render: (_, record) =>
        canManagePayment && record.status !== 'cancelled' ? (
          <Space size={4} wrap>
            <Button size="small" type="link" onClick={() => openPlanModal(record)}>
              编辑
            </Button>
            <Popconfirm
              title="取消付款计划"
              description="取消后不可恢复；已有收款记录的付款计划无法取消。"
              okText="确认取消"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              onConfirm={() => cancelPlanMutation.mutate(record.id)}
            >
              <Button size="small" type="link" danger>
                取消计划
              </Button>
            </Popconfirm>
          </Space>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
  ]

  const plansTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <div className="toolbar">
        <Typography.Text type="secondary">
          付款计划累计金额不得超过当前合同金额；已收款的计划金额不可低于已收款金额。
        </Typography.Text>
        {canCreatePlan ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openPlanModal(null)}>
            新增付款计划
          </Button>
        ) : canManage ? (
          <Typography.Text type="secondary">合同生效后可创建付款计划</Typography.Text>
        ) : null}
      </div>
      {plansQuery.isError ? (
        <ErrorState
          error={plansQuery.error}
          onRetry={() => void plansQuery.refetch()}
          title="付款计划加载失败"
        />
      ) : null}
      <Card>
        {plansQuery.isLoading ? (
          <LoadingBlock tip="正在加载付款计划…" />
        ) : (plansQuery.data?.length ?? 0) === 0 ? (
          <EmptyState description="暂无付款计划" />
        ) : (
          <Table<PaymentPlan>
            rowKey="id"
            size="small"
            columns={planColumns}
            dataSource={plansQuery.data ?? []}
            loading={plansQuery.isFetching}
            pagination={false}
            scroll={{ x: 1200 }}
          />
        )}
      </Card>
    </Space>
  )

  const receiptColumns: TableColumnsType<PaymentReceipt> = [
    {
      title: '收据编号',
      dataIndex: 'receipt_no',
      key: 'receipt_no',
      width: 130,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '对应付款计划',
      dataIndex: 'payment_plan_id',
      key: 'payment_plan_id',
      width: 180,
      render: (value: string | null) => (value ? planNameMap.get(value) ?? value : '—'),
    },
    {
      title: '收款金额',
      dataIndex: 'received_amount',
      key: 'received_amount',
      width: 140,
      align: 'right',
      render: (value: string) => formatMoney(value, contract.currency),
    },
    {
      title: '收款日期',
      dataIndex: 'received_at',
      key: 'received_at',
      width: 110,
      render: (value: string) => formatDate(value),
    },
    {
      title: '收款方式',
      dataIndex: 'payment_method',
      key: 'payment_method',
      width: 110,
      render: (value: string) => paymentMethodLabel(value),
    },
    {
      title: '流水号',
      dataIndex: 'reference_no',
      key: 'reference_no',
      width: 140,
      render: (value: string | null) => value || '—',
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const meta = receiptStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '冲销原因',
      dataIndex: 'reversal_reason',
      key: 'reversal_reason',
      width: 160,
      render: (value: string | null) => value || '—',
    },
    {
      title: '操作',
      key: 'actions',
      width: 90,
      fixed: 'right',
      render: (_, record) =>
        record.status === 'active' && canManagePayment ? (
          <Button size="small" type="link" danger onClick={() => openReverseModal(record)}>
            冲销
          </Button>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
  ]

  const receiptsTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <div className="toolbar">
        <Typography.Text type="secondary">
          收款登记使用幂等键，重复提交不会重复入账；冲销后该笔收款不再计入有效合计。
        </Typography.Text>
        {canCreateReceipt ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={openReceiptModal}>
            登记收款
          </Button>
        ) : canManage ? (
          <Typography.Text type="secondary">合同生效后可登记收款</Typography.Text>
        ) : null}
      </div>
      {receiptsQuery.isError ? (
        <ErrorState
          error={receiptsQuery.error}
          onRetry={() => void receiptsQuery.refetch()}
          title="收款记录加载失败"
        />
      ) : null}
      <Card>
        {receiptsQuery.isLoading ? (
          <LoadingBlock tip="正在加载收款记录…" />
        ) : (receiptsQuery.data?.length ?? 0) === 0 ? (
          <EmptyState description="暂无收款记录" />
        ) : (
          <Table<PaymentReceipt>
            rowKey="id"
            size="small"
            columns={receiptColumns}
            dataSource={receiptsQuery.data ?? []}
            loading={receiptsQuery.isFetching}
            pagination={false}
            scroll={{ x: 1250 }}
          />
        )}
      </Card>
    </Space>
  )

  const planOptions = (plansQuery.data ?? [])
    .filter((plan) => plan.status !== 'cancelled' && plan.status !== 'received')
    .map((plan) => ({
      value: plan.id,
      label: `${plan.installment_name}（${plan.plan_no}，待收 ${formatMoney(plan.remaining_amount, contract.currency)}）`,
    }))

  return (
    <div className="page">
      <PageHeader
        title={contract.contract_name}
        description={`${contract.contract_no} · ${contractTypeLabel(contract.contract_type)} · ${statusMeta.label}`}
        extra={
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/contracts')}>
            返回合同列表
          </Button>
        }
      />

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          { key: 'info', label: '合同信息', children: infoTab },
          { key: 'changes', label: `合同变更${changesQuery.data ? `（${changesQuery.data.length}）` : ''}`, children: changesTab },
          { key: 'versions', label: `版本历史${versionsQuery.data ? `（${versionsQuery.data.length}）` : ''}`, children: versionsTab },
          { key: 'plans', label: `付款计划${plansQuery.data ? `（${plansQuery.data.length}）` : ''}`, children: plansTab },
          { key: 'receipts', label: `收款记录${receiptsQuery.data ? `（${receiptsQuery.data.length}）` : ''}`, children: receiptsTab },
        ]}
      />

      <Modal
        title="编辑合同草稿"
        open={editOpen}
        onCancel={() => setEditOpen(false)}
        onOk={() => editForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={savingContract}
        width={680}
        destroyOnClose
      >
        {editError ? (
          <Alert
            type="error"
            showIcon
            message="保存合同失败"
            description={errorMessage(editError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ContractEditValues>
          key={contract.id}
          form={editForm}
          layout="vertical"
          initialValues={editInitialValues}
          onFinish={(values) => void handleUpdateContract(values)}
          preserve={false}
        >
          <Form.Item label="合同编号">
            <Input value={contract.contract_no} disabled readOnly />
          </Form.Item>
          <Form.Item
            label="合同名称"
            name="contract_name"
            rules={[
              { required: true, message: '请输入合同名称' },
              { max: 200, message: '合同名称不能超过 200 个字符' },
            ]}
          >
            <Input />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="合同类型"
              name="contract_type"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择合同类型' }]}
            >
              <Select options={CONTRACT_TYPE_OPTIONS} />
            </Form.Item>
            <Form.Item
              label="相对方名称"
              name="counterparty_name"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入相对方名称' },
                { max: 200, message: '相对方名称不能超过 200 个字符' },
              ]}
            >
              <Input />
            </Form.Item>
          </Space>
          <Form.Item label="相对方类型" name="counterparty_type">
            <Input />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="签订日期" name="signed_at" style={{ flex: 1 }}>
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item label="生效日期" name="effective_at" style={{ flex: 1 }}>
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item
              label="到期日期"
              name="expired_at"
              style={{ flex: 1 }}
              dependencies={['effective_at']}
              rules={[
                ({ getFieldValue }) => ({
                  validator(_, value: Dayjs | null | undefined) {
                    const effective = getFieldValue('effective_at') as Dayjs | null | undefined
                    if (value && effective && value.isBefore(effective, 'day')) {
                      return Promise.reject(new Error('到期日期不能早于生效日期'))
                    }
                    return Promise.resolve()
                  },
                }),
              ]}
            >
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="合同原始金额（元）"
              name="original_amount"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入合同原始金额' },
                { type: 'number', min: 0, message: '合同金额不能为负数' },
              ]}
            >
              <InputNumber min={0} precision={2} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item
              label="币种"
              name="currency"
              style={{ width: 140 }}
              rules={[{ required: true, message: '请输入币种' }]}
            >
              <Input />
            </Form.Item>
          </Space>
          <Form.Item label="合同说明" name="description">
            <Input.TextArea rows={3} maxLength={2000} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={reviewTarget?.title ?? '审核'}
        open={Boolean(reviewTarget)}
        onCancel={() => setReviewTarget(null)}
        onOk={() => reviewForm.submit()}
        okText={reviewTarget?.approve ? '确认通过' : '确认驳回'}
        okButtonProps={{ danger: reviewTarget ? !reviewTarget.approve : false }}
        cancelText="取消"
        confirmLoading={reviewing}
        destroyOnClose
      >
        {reviewError ? (
          <Alert
            type="error"
            showIcon
            message="审核操作失败"
            description={errorMessage(reviewError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ReviewValues>
          key={`${reviewTarget?.target ?? ''}-${reviewTarget?.id ?? ''}-${String(reviewTarget?.approve)}`}
          form={reviewForm}
          layout="vertical"
          onFinish={(values) => void handleReview(values)}
          preserve={false}
        >
          <Alert
            type={reviewTarget?.approve ? 'success' : 'warning'}
            showIcon
            message={
              reviewTarget?.approve
                ? '确认审核通过后，合同/变更将按服务端状态机生效。'
                : '驳回后对方可修改并重新提交。'
            }
            style={{ marginBottom: 16 }}
          />
          <Form.Item
            label={reviewTarget?.approve ? '审核意见' : '驳回原因'}
            name="comment"
            rules={
              reviewTarget?.approve
                ? [{ max: 1000, message: '审核意见不能超过 1000 个字符' }]
                : [
                    { required: true, message: '请填写驳回原因' },
                    { max: 1000, message: '驳回原因不能超过 1000 个字符' },
                  ]
            }
          >
            <Input.TextArea rows={3} maxLength={1000} placeholder="填写审核意见" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingChange ? '编辑合同变更' : '新增合同变更'}
        open={changeOpen}
        onCancel={() => {
          setChangeOpen(false)
          setEditingChange(null)
        }}
        onOk={() => changeForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={savingChange}
        destroyOnClose
      >
        {changeError ? (
          <Alert
            type="error"
            showIcon
            message="保存合同变更失败"
            description={errorMessage(changeError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ChangeValues>
          key={editingChange?.id ?? 'new-change'}
          form={changeForm}
          layout="vertical"
          initialValues={
            editingChange
              ? {
                  change_no: editingChange.change_no,
                  change_type: editingChange.change_type,
                  change_reason: editingChange.change_reason,
                  amount_delta: Number(editingChange.amount_delta),
                }
              : { change_type: 'amount' }
          }
          onFinish={(values) => void handleSaveChange(values)}
          preserve={false}
        >
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="变更编号"
              name="change_no"
              style={{ flex: 1 }}
              extra="留空由服务端自动生成"
              rules={[{ max: 64, message: '变更编号不能超过 64 个字符' }]}
            >
              <Input placeholder="例如：CHG-0001" disabled={Boolean(editingChange)} />
            </Form.Item>
            <Form.Item
              label="变更类型"
              name="change_type"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择变更类型' }]}
            >
              <Select options={CHANGE_TYPE_OPTIONS} />
            </Form.Item>
          </Space>
          <Form.Item
            label="变更原因"
            name="change_reason"
            rules={[
              { required: true, message: '请输入变更原因' },
              { max: 1000, message: '变更原因不能超过 1000 个字符' },
            ]}
          >
            <Input.TextArea rows={3} maxLength={1000} placeholder="说明变更原因与范围" />
          </Form.Item>
          <Form.Item
            label="变更金额（元）"
            name="amount_delta"
            extra="正数表示增加合同金额，负数表示核减；批准后不得使合同金额为负。"
            rules={[{ required: true, message: '请输入变更金额' }]}
          >
            <InputNumber precision={2} style={{ width: '100%' }} placeholder="例如：20000.00 或 -10000.00" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingPlan ? '编辑付款计划' : '新增付款计划'}
        open={planOpen}
        onCancel={() => {
          setPlanOpen(false)
          setEditingPlan(null)
        }}
        onOk={() => planForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={savingPlan}
        destroyOnClose
      >
        {planError ? (
          <Alert
            type="error"
            showIcon
            message="保存付款计划失败"
            description={errorMessage(planError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<PlanValues>
          key={editingPlan?.id ?? 'new-plan'}
          form={planForm}
          layout="vertical"
          initialValues={
            editingPlan
              ? {
                  plan_no: editingPlan.plan_no,
                  installment_name: editingPlan.installment_name,
                  planned_amount: Number(editingPlan.planned_amount),
                  planned_date: dayjs(editingPlan.planned_date),
                  condition_description: editingPlan.condition_description ?? '',
                }
              : undefined
          }
          onFinish={(values) => void handleSavePlan(values)}
          preserve={false}
        >
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="计划编号"
              name="plan_no"
              style={{ flex: 1 }}
              extra="留空由服务端自动生成"
              rules={[{ max: 64, message: '计划编号不能超过 64 个字符' }]}
            >
              <Input placeholder="例如：PLAN-0001" disabled={Boolean(editingPlan)} />
            </Form.Item>
            <Form.Item
              label="期次名称"
              name="installment_name"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入期次名称' },
                { max: 200, message: '期次名称不能超过 200 个字符' },
              ]}
            >
              <Input placeholder="例如：首付款" />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="计划金额（元）"
              name="planned_amount"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入计划金额' },
                { type: 'number', min: 0.01, message: '计划金额必须大于 0' },
              ]}
            >
              <InputNumber min={0.01} precision={2} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item
              label="计划日期"
              name="planned_date"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择计划日期' }]}
            >
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Form.Item label="收款条件" name="condition_description">
            <Input.TextArea rows={3} maxLength={1000} placeholder="例如：合同签订并进场后 15 日内" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="登记收款"
        open={receiptOpen}
        onCancel={() => setReceiptOpen(false)}
        onOk={() => receiptForm.submit()}
        okText="确认登记"
        cancelText="取消"
        confirmLoading={savingReceipt}
        destroyOnClose
      >
        {receiptError ? (
          <Alert
            type="error"
            showIcon
            message={
              isApiError(receiptError) && receiptError.isIdempotencyConflict
                ? '幂等键冲突：该幂等键已用于不同的收款内容'
                : '登记收款失败'
            }
            description={
              isApiError(receiptError) && receiptError.isIdempotencyConflict
                ? `${errorMessage(receiptError)}${
                    idempotencyConflictFields(receiptError).length > 0
                      ? `（不一致字段：${idempotencyConflictFields(receiptError).join('、')}）`
                      : ''
                  }。原收款记录未被修改；已生成新的幂等键，请确认表单内容后重新提交。`
                : errorMessage(receiptError)
            }
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ReceiptValues>
          form={receiptForm}
          layout="vertical"
          initialValues={{ payment_method: 'transfer', received_at: dayjs() }}
          onFinish={(values) => void handleRegisterReceipt(values)}
          preserve={false}
        >
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="收据编号"
              name="receipt_no"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入收据编号' },
                { max: 64, message: '收据编号不能超过 64 个字符' },
              ]}
            >
              <Input placeholder="例如：SK-0001" autoFocus />
            </Form.Item>
            <Form.Item
              label="对应付款计划"
              name="payment_plan_id"
              style={{ flex: 1 }}
              extra="可选；关联后不得超出计划待收金额"
            >
              <Select allowClear placeholder="不关联付款计划" options={planOptions} />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="收款金额（元）"
              name="received_amount"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入收款金额' },
                { type: 'number', min: 0.01, message: '收款金额必须大于 0' },
              ]}
            >
              <InputNumber min={0.01} precision={2} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item
              label="收款日期"
              name="received_at"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择收款日期' }]}
            >
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="收款方式"
              name="payment_method"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择收款方式' }]}
            >
              <Select options={PAYMENT_METHOD_OPTIONS} />
            </Form.Item>
            <Form.Item label="银行流水号 / 凭证号" name="reference_no" style={{ flex: 1 }}>
              <Input maxLength={128} />
            </Form.Item>
          </Space>
          <Form.Item label="备注" name="description">
            <Input.TextArea rows={2} maxLength={1000} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="冲销收款记录"
        open={Boolean(reverseTarget)}
        onCancel={() => setReverseTarget(null)}
        onOk={() => reverseForm.submit()}
        okText="确认冲销"
        okButtonProps={{ danger: true }}
        cancelText="取消"
        confirmLoading={reversing}
        destroyOnClose
      >
        {reverseError ? (
          <Alert
            type="error"
            showIcon
            message="冲销失败"
            description={errorMessage(reverseError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        {reverseTarget ? (
          <Alert
            type="warning"
            showIcon
            message={`将冲销收据 ${reverseTarget.receipt_no}（${formatMoney(reverseTarget.received_amount, contract.currency)}）`}
            description="冲销后该笔收款不再计入合同已收款金额，操作会记录审计日志。"
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ReverseValues>
          key={reverseTarget?.id ?? 'reverse'}
          form={reverseForm}
          layout="vertical"
          onFinish={(values) => void handleReverse(values)}
          preserve={false}
        >
          <Form.Item
            label="冲销原因"
            name="reason"
            rules={[
              { required: true, message: '请填写冲销原因' },
              { max: 1000, message: '冲销原因不能超过 1000 个字符' },
            ]}
          >
            <Input.TextArea rows={3} maxLength={1000} placeholder="例如：银行退回、重复登记" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
