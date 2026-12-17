import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import dayjs, { type Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import { listProjectContracts } from '../api/contracts'
import {
  confirmCostRecord,
  createCostCategory,
  createCostRecord,
  getProjectCostSummary,
  listCostCategories,
  listCostHistory,
  listCostRecords,
  reverseCostRecord,
  submitCostRecord,
  updateCostCategory,
  updateCostRecord,
} from '../api/cost'
import { listProjects } from '../api/projects'
import type {
  CostCategory,
  CostCategoryCreateInput,
  CostCategoryTotal,
  CostCategoryUpdateInput,
  CostHistory,
  CostRecord,
  CostRecordCreateInput,
  CostRecordUpdateInput,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import {
  costCategoryStatus,
  costHistoryActionLabel,
  costRecordStatus,
  costSourceTypeLabel,
  formatDate,
  formatDateTime,
  formatMoney,
} from '../utils/format'

const COST_STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'submitted', label: '待确认' },
  { value: 'confirmed', label: '已确认' },
  { value: 'reversed', label: '已冲销' },
]

interface CategoryValues {
  code: string
  name: string
  description?: string
  sort_no?: number
  status?: 'active' | 'archived'
}

interface RecordValues {
  cost_category_id: string
  contract_id?: string
  cost_no?: string
  cost_name: string
  amount: number
  occurred_at: Dayjs
  description?: string
}

interface ReverseValues {
  reason: string
}

export function CostsPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const tenantId = tenant?.id ?? 'none'
  const canRead = hasPermission('cost.read')
  const canManage = hasPermission('cost.manage')
  const canConfirm = hasPermission('cost.confirm')
  const canReadProjects = hasPermission('project.read')
  const canReadContracts = hasPermission('contract.read')

  const [activeTab, setActiveTab] = useState('records')
  const [projectId, setProjectId] = useState<string | undefined>(undefined)
  const [status, setStatus] = useState<string | undefined>(undefined)
  const [categoryFilter, setCategoryFilter] = useState<string | undefined>(undefined)
  const [dateRange, setDateRange] = useState<[Dayjs | null, Dayjs | null] | null>(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const dateFrom = dateRange?.[0]?.format('YYYY-MM-DD')
  const dateTo = dateRange?.[1]?.format('YYYY-MM-DD')

  const [categoryOpen, setCategoryOpen] = useState(false)
  const [editingCategory, setEditingCategory] = useState<CostCategory | null>(null)
  const [savingCategory, setSavingCategory] = useState(false)
  const [categoryError, setCategoryError] = useState<unknown>(null)
  const [recordOpen, setRecordOpen] = useState(false)
  const [editingRecord, setEditingRecord] = useState<CostRecord | null>(null)
  const [savingRecord, setSavingRecord] = useState(false)
  const [recordError, setRecordError] = useState<unknown>(null)
  const [reverseTarget, setReverseTarget] = useState<CostRecord | null>(null)
  const [reversing, setReversing] = useState(false)
  const [reverseError, setReverseError] = useState<unknown>(null)
  const [historyRecord, setHistoryRecord] = useState<CostRecord | null>(null)

  const [categoryForm] = Form.useForm<CategoryValues>()
  const [recordForm] = Form.useForm<RecordValues>()
  const [reverseForm] = Form.useForm<ReverseValues>()

  const projectsQuery = useQuery({
    queryKey: ['projects', tenantId, 'cost-filter'],
    queryFn: () => listProjects({ page: 1, page_size: 200 }),
    enabled: Boolean(tenant?.id) && canRead && canReadProjects,
  })

  const categoriesQuery = useQuery({
    queryKey: ['cost-categories', tenantId],
    queryFn: () => listCostCategories(),
    enabled: Boolean(tenant?.id) && canRead,
  })

  const recordsQuery = useQuery({
    queryKey: [
      'cost-records',
      tenantId,
      projectId ?? '',
      page,
      pageSize,
      status ?? '',
      categoryFilter ?? '',
      dateFrom ?? '',
      dateTo ?? '',
    ],
    queryFn: () =>
      listCostRecords(projectId ?? '', {
        page,
        page_size: pageSize,
        status,
        category_id: categoryFilter,
        date_from: dateFrom,
        date_to: dateTo,
      }),
    enabled: Boolean(tenant?.id) && canRead && Boolean(projectId),
  })

  const summaryQuery = useQuery({
    queryKey: ['project-cost-summary', tenantId, projectId ?? '', dateFrom ?? '', dateTo ?? ''],
    queryFn: () =>
      getProjectCostSummary(projectId ?? '', {
        date_from: dateFrom,
        date_to: dateTo,
      }),
    enabled: Boolean(tenant?.id) && canRead && Boolean(projectId),
  })

  const contractsQuery = useQuery({
    queryKey: ['project-contracts', tenantId, projectId ?? '', 'cost-options'],
    queryFn: () => listProjectContracts(projectId ?? '', { page: 1, page_size: 200 }),
    enabled:
      Boolean(tenant?.id) && canRead && Boolean(projectId) && canReadContracts,
  })

  const historyQuery = useQuery({
    queryKey: ['cost-history', tenantId, historyRecord?.id ?? ''],
    queryFn: () => listCostHistory(historyRecord?.id ?? ''),
    enabled: Boolean(tenant?.id) && canRead && Boolean(historyRecord),
  })

  const submitMutation = useMutation({
    mutationFn: (recordId: string) => submitCostRecord(recordId),
    onSuccess: async () => {
      message.success('成本记录已提交确认')
      await invalidateRecords()
    },
    onError: (error) => message.error(errorMessage(error, '提交成本记录失败')),
  })

  const confirmMutation = useMutation({
    mutationFn: (recordId: string) => confirmCostRecord(recordId),
    onSuccess: async () => {
      message.success('成本记录已确认')
      await invalidateRecords()
    },
    onError: (error) => message.error(errorMessage(error, '确认成本记录失败')),
  })

  function invalidateRecords() {
    return Promise.all([
      queryClient.invalidateQueries({ queryKey: ['cost-records', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['project-cost-summary', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['cost-history', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['enterprise-workbench'] }),
    ])
  }

  if (!canRead) {
    return (
      <div className="page">
        <PageHeader title="成本管理" />
        <Alert
          type="info"
          showIcon
          message="缺少成本查看权限"
          description="当前账号没有「查看成本」权限。菜单隐藏不影响服务端校验，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  const categories = categoriesQuery.data ?? []
  const activeCategories = categories.filter((category) => category.status === 'active')
  const categoryOptions = categories.map((category) => ({
    value: category.id,
    label: `${category.name}（${category.code}）`,
  }))
  const activeCategoryOptions = activeCategories.map((category) => ({
    value: category.id,
    label: `${category.name}（${category.code}）`,
  }))
  const projectOptions = (projectsQuery.data?.items ?? []).map((project) => ({
    value: project.id,
    label: `${project.name}（${project.project_no || project.code}）`,
  }))
  const contractOptions = (contractsQuery.data?.items ?? []).map((contract) => ({
    value: contract.id,
    label: `${contract.contract_name}（${contract.contract_no}）`,
  }))
  const hasFilters = Boolean(status || categoryFilter || dateRange)

  const resetFilters = () => {
    setStatus(undefined)
    setCategoryFilter(undefined)
    setDateRange(null)
    setPage(1)
  }

  const openCategoryModal = (category: CostCategory | null) => {
    setCategoryError(null)
    setEditingCategory(category)
    setCategoryOpen(true)
  }

  const handleSaveCategory = async (values: CategoryValues) => {
    setSavingCategory(true)
    setCategoryError(null)
    try {
      if (editingCategory) {
        const input: CostCategoryUpdateInput = {
          name: values.name.trim(),
          description: values.description?.trim() || null,
          sort_no: values.sort_no ?? 0,
        }
        if (values.status) input.status = values.status
        await updateCostCategory(editingCategory.id, input)
        message.success('成本类别已更新')
      } else {
        const input: CostCategoryCreateInput = {
          code: values.code.trim(),
          name: values.name.trim(),
          description: values.description?.trim() || null,
          sort_no: values.sort_no ?? 0,
        }
        await createCostCategory(input)
        message.success('成本类别已创建')
      }
      setCategoryOpen(false)
      setEditingCategory(null)
      await queryClient.invalidateQueries({ queryKey: ['cost-categories', tenantId] })
    } catch (error) {
      setCategoryError(error)
    } finally {
      setSavingCategory(false)
    }
  }

  const openRecordModal = (record: CostRecord | null) => {
    setRecordError(null)
    setEditingRecord(record)
    setRecordOpen(true)
  }

  const handleSaveRecord = async (values: RecordValues) => {
    if (!projectId) return
    setSavingRecord(true)
    setRecordError(null)
    try {
      if (editingRecord) {
        const input: CostRecordUpdateInput = {
          cost_category_id: values.cost_category_id,
          contract_id: values.contract_id || null,
          cost_name: values.cost_name.trim(),
          amount: Number(values.amount).toFixed(2),
          occurred_at: values.occurred_at.format('YYYY-MM-DD'),
          description: values.description?.trim() || null,
        }
        await updateCostRecord(editingRecord.id, input)
        message.success('成本记录已更新')
      } else {
        const input: CostRecordCreateInput = {
          contract_id: values.contract_id || null,
          cost_category_id: values.cost_category_id,
          cost_no: values.cost_no?.trim() || null,
          cost_name: values.cost_name.trim(),
          amount: Number(values.amount).toFixed(2),
          currency: 'CNY',
          occurred_at: values.occurred_at.format('YYYY-MM-DD'),
          source_type: 'manual',
          description: values.description?.trim() || null,
        }
        await createCostRecord(projectId, input)
        message.success('成本记录草稿已创建')
      }
      setRecordOpen(false)
      setEditingRecord(null)
      await invalidateRecords()
    } catch (error) {
      setRecordError(error)
    } finally {
      setSavingRecord(false)
    }
  }

  const openReverseModal = (record: CostRecord) => {
    setReverseError(null)
    setReverseTarget(record)
  }

  const handleReverse = async (values: ReverseValues) => {
    if (!reverseTarget) return
    setReversing(true)
    setReverseError(null)
    try {
      await reverseCostRecord(reverseTarget.id, values.reason.trim())
      message.success('成本记录已冲销')
      setReverseTarget(null)
      await invalidateRecords()
    } catch (error) {
      setReverseError(error)
    } finally {
      setReversing(false)
    }
  }

  const recordColumns: TableColumnsType<CostRecord> = [
    {
      title: '成本编号',
      dataIndex: 'cost_no',
      key: 'cost_no',
      width: 120,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    { title: '成本名称', dataIndex: 'cost_name', key: 'cost_name', width: 190 },
    {
      title: '成本类别',
      dataIndex: 'cost_category_name',
      key: 'cost_category_name',
      width: 140,
      render: (value: string | null) => value || '—',
    },
    {
      title: '金额',
      dataIndex: 'amount',
      key: 'amount',
      width: 140,
      align: 'right',
      render: (value: string, record) => formatMoney(value, record.currency),
    },
    {
      title: '发生日期',
      dataIndex: 'occurred_at',
      key: 'occurred_at',
      width: 110,
      render: (value: string) => formatDate(value),
    },
    {
      title: '来源',
      dataIndex: 'source_type',
      key: 'source_type',
      width: 100,
      render: (value: string) => costSourceTypeLabel(value),
    },
    {
      title: '关联合同',
      dataIndex: 'contract_id',
      key: 'contract_id',
      width: 110,
      render: (value: string | null) =>
        value ? (
          canReadContracts ? (
            <Link to={`/contracts/${value}`}>查看合同</Link>
          ) : (
            '已关联'
          )
        ) : (
          '—'
        ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const meta = costRecordStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 210,
      fixed: 'right',
      render: (_, record) => (
        <Space size={4} wrap>
          {record.status === 'draft' && canManage ? (
            <>
              <Button size="small" type="link" onClick={() => openRecordModal(record)}>
                编辑
              </Button>
              <Popconfirm
                title="提交成本记录"
                description="提交后进入待确认状态，草稿不可再编辑。"
                okText="确认提交"
                cancelText="取消"
                onConfirm={() => submitMutation.mutate(record.id)}
              >
                <Button size="small" type="link" loading={submitMutation.isPending}>
                  提交
                </Button>
              </Popconfirm>
            </>
          ) : null}
          {record.status === 'submitted' && canConfirm ? (
            <Popconfirm
              title="确认成本记录"
              description="确认后计入项目累计确认成本。"
              okText="确认入账"
              cancelText="取消"
              onConfirm={() => confirmMutation.mutate(record.id)}
            >
              <Button size="small" type="link" loading={confirmMutation.isPending}>
                确认
              </Button>
            </Popconfirm>
          ) : null}
          {record.status === 'confirmed' && canConfirm ? (
            <Button size="small" type="link" danger onClick={() => openReverseModal(record)}>
              冲销
            </Button>
          ) : null}
          <Button size="small" type="link" onClick={() => setHistoryRecord(record)}>
            历史
          </Button>
        </Space>
      ),
    },
  ]

  const categoryColumns: TableColumnsType<CostCategory> = [
    {
      title: '类别编码',
      dataIndex: 'code',
      key: 'code',
      width: 140,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    { title: '类别名称', dataIndex: 'name', key: 'name', width: 180 },
    {
      title: '说明',
      dataIndex: 'description',
      key: 'description',
      render: (value: string | null) => value || '—',
    },
    {
      title: '排序',
      dataIndex: 'sort_no',
      key: 'sort_no',
      width: 80,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const meta = costCategoryStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, record) =>
        canManage ? (
          <Button size="small" type="link" onClick={() => openCategoryModal(record)}>
            编辑
          </Button>
        ) : (
          <Typography.Text type="secondary">无权限</Typography.Text>
        ),
    },
  ]

  const summary = summaryQuery.data
  const summaryCurrency = summary?.currency ?? 'CNY'

  const recordsTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Card className="filter-card">
        <Space wrap size="middle">
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="请选择项目"
            value={projectId}
            loading={projectsQuery.isLoading}
            onChange={(value: string | undefined) => {
              setProjectId(value)
              setPage(1)
            }}
            options={projectOptions}
            style={{ width: 260 }}
            aria-label="选择项目"
            disabled={!canReadProjects}
          />
          <Select
            allowClear
            placeholder="全部状态"
            value={status}
            onChange={(value: string | undefined) => {
              setStatus(value)
              setPage(1)
            }}
            options={COST_STATUS_OPTIONS}
            style={{ width: 130 }}
            aria-label="按状态筛选"
          />
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="全部成本类别"
            value={categoryFilter}
            onChange={(value: string | undefined) => {
              setCategoryFilter(value)
              setPage(1)
            }}
            options={categoryOptions}
            style={{ width: 200 }}
            aria-label="按成本类别筛选"
          />
          <DatePicker.RangePicker
            value={dateRange}
            onChange={(value) => {
              setDateRange(value as [Dayjs | null, Dayjs | null] | null)
              setPage(1)
            }}
            aria-label="按发生日期筛选"
          />
          {hasFilters ? (
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置筛选
            </Button>
          ) : null}
          {canManage ? (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              disabled={!projectId}
              onClick={() => openRecordModal(null)}
            >
              新增成本记录
            </Button>
          ) : null}
          {!canReadProjects ? (
            <Typography.Text type="secondary">当前账号缺少项目查看权限，无法选择项目</Typography.Text>
          ) : null}
        </Space>
      </Card>

      {categoriesQuery.isError ? (
        <ErrorState
          error={categoriesQuery.error}
          onRetry={() => void categoriesQuery.refetch()}
          title="成本类别加载失败"
        />
      ) : null}

      {!projectId ? (
        <Card>
          <EmptyState description="请选择项目查看成本记录与汇总" />
        </Card>
      ) : (
        <>
          <Card title="项目成本汇总">
            {summaryQuery.isLoading ? (
              <LoadingBlock tip="正在加载成本汇总…" />
            ) : summaryQuery.isError ? (
              <ErrorState
                error={summaryQuery.error}
                onRetry={() => void summaryQuery.refetch()}
                title="成本汇总加载失败"
              />
            ) : summary ? (
              <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                <Row gutter={[16, 16]}>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="已确认成本"
                      value={formatMoney(summary.confirmed_cost, summaryCurrency)}
                    />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="未确认成本"
                      value={formatMoney(summary.unconfirmed_cost, summaryCurrency)}
                    />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="已冲销成本"
                      value={formatMoney(summary.reversed_cost, summaryCurrency)}
                    />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="登记总成本"
                      value={formatMoney(summary.total_registered_cost, summaryCurrency)}
                    />
                  </Col>
                </Row>
                <Table<CostCategoryTotal>
                  rowKey="category_id"
                  size="small"
                  dataSource={summary.by_category}
                  pagination={false}
                  scroll={{ x: 640 }}
                  locale={{ emptyText: <EmptyState description="暂无成本类别汇总" /> }}
                  columns={[
                    {
                      title: '类别编码',
                      dataIndex: 'category_code',
                      key: 'category_code',
                      width: 140,
                      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
                    },
                    { title: '类别名称', dataIndex: 'category_name', key: 'category_name' },
                    {
                      title: '已确认金额',
                      dataIndex: 'confirmed_amount',
                      key: 'confirmed_amount',
                      align: 'right',
                      width: 180,
                      render: (value: string) => formatMoney(value, summaryCurrency),
                    },
                    {
                      title: '未确认金额',
                      dataIndex: 'unconfirmed_amount',
                      key: 'unconfirmed_amount',
                      align: 'right',
                      width: 180,
                      render: (value: string) => formatMoney(value, summaryCurrency),
                    },
                  ]}
                />
              </Space>
            ) : (
              <EmptyState description="暂无成本汇总" />
            )}
          </Card>

          {recordsQuery.isError ? (
            <ErrorState
              error={recordsQuery.error}
              onRetry={() => void recordsQuery.refetch()}
              title="成本记录加载失败"
            />
          ) : null}

          <Card title="成本记录">
            {recordsQuery.isLoading ? (
              <LoadingBlock tip="正在加载成本记录…" />
            ) : (recordsQuery.data?.items.length ?? 0) === 0 ? (
              hasFilters ? (
                <EmptyState description="没有符合筛选条件的成本记录">
                  <Button onClick={resetFilters} style={{ marginTop: 16 }}>
                    清除筛选条件
                  </Button>
                </EmptyState>
              ) : (
                <EmptyState description="该项目暂无成本记录">
                  {canManage ? (
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => openRecordModal(null)}
                      style={{ marginTop: 16 }}
                    >
                      登记第一笔成本
                    </Button>
                  ) : null}
                </EmptyState>
              )
            ) : (
              <Table<CostRecord>
                rowKey="id"
                size="small"
                columns={recordColumns}
                dataSource={recordsQuery.data?.items ?? []}
                loading={recordsQuery.isFetching}
                scroll={{ x: 1250 }}
                pagination={{
                  current: recordsQuery.data?.page ?? page,
                  pageSize: recordsQuery.data?.page_size ?? pageSize,
                  total: recordsQuery.data?.total ?? 0,
                  showSizeChanger: true,
                  pageSizeOptions: [10, 20, 50, 100],
                  showTotal: (total) => `共 ${total} 条成本记录`,
                  onChange: (nextPage, nextSize) => {
                    setPage(nextPage)
                    setPageSize(nextSize)
                  },
                }}
              />
            )}
          </Card>
        </>
      )}
    </Space>
  )

  const categoriesTab = (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <div className="toolbar">
        <Typography.Text type="secondary">
          成本类别用于归集项目成本；已归档类别不可再用于新记录，历史记录仍保留。
        </Typography.Text>
        {canManage ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openCategoryModal(null)}>
            新增类别
          </Button>
        ) : null}
      </div>
      {categoriesQuery.isError ? (
        <ErrorState
          error={categoriesQuery.error}
          onRetry={() => void categoriesQuery.refetch()}
          title="成本类别加载失败"
        />
      ) : null}
      <Card>
        {categoriesQuery.isLoading ? (
          <LoadingBlock tip="正在加载成本类别…" />
        ) : categories.length === 0 ? (
          <EmptyState description="暂无成本类别" />
        ) : (
          <Table<CostCategory>
            rowKey="id"
            size="small"
            columns={categoryColumns}
            dataSource={categories}
            loading={categoriesQuery.isFetching}
            pagination={false}
            scroll={{ x: 820 }}
          />
        )}
      </Card>
    </Space>
  )

  return (
    <div className="page">
      <PageHeader
        title="成本管理"
        description="维护成本类别并登记、提交、确认与冲销项目成本，汇总数据由服务端计算。"
      />

      <Card styles={{ body: { padding: 0 } }}>
        <Space direction="vertical" size={0} style={{ width: '100%' }}>
          <div style={{ padding: '0 16px' }}>
            <Space size="large">
              <Button
                type={activeTab === 'records' ? 'primary' : 'text'}
                onClick={() => setActiveTab('records')}
              >
                成本记录
              </Button>
              <Button
                type={activeTab === 'categories' ? 'primary' : 'text'}
                onClick={() => setActiveTab('categories')}
              >
                成本类别
              </Button>
            </Space>
          </div>
        </Space>
      </Card>

      {activeTab === 'records' ? recordsTab : categoriesTab}

      <Modal
        title={editingCategory ? '编辑成本类别' : '新增成本类别'}
        open={categoryOpen}
        onCancel={() => {
          setCategoryOpen(false)
          setEditingCategory(null)
        }}
        onOk={() => categoryForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={savingCategory}
        destroyOnClose
      >
        {categoryError ? (
          <Alert
            type="error"
            showIcon
            message="保存成本类别失败"
            description={errorMessage(categoryError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<CategoryValues>
          key={editingCategory?.id ?? 'new-category'}
          form={categoryForm}
          layout="vertical"
          initialValues={
            editingCategory
              ? {
                  code: editingCategory.code,
                  name: editingCategory.name,
                  description: editingCategory.description ?? '',
                  sort_no: editingCategory.sort_no,
                  status: editingCategory.status === 'archived' ? 'archived' : 'active',
                }
              : { sort_no: 0, status: 'active' }
          }
          onFinish={(values) => void handleSaveCategory(values)}
          preserve={false}
        >
          <Form.Item
            label="类别编码"
            name="code"
            extra="以字母或数字开头，仅允许字母、数字、下划线、点或连字符。"
            rules={[
              { required: true, message: '请输入类别编码' },
              { max: 64, message: '类别编码不能超过 64 个字符' },
              {
                pattern: /^[A-Za-z0-9][A-Za-z0-9_.-]*$/,
                message: '需以字母或数字开头，仅含字母、数字、下划线、点或连字符',
              },
            ]}
          >
            <Input placeholder="例如：LABOR" disabled={Boolean(editingCategory)} />
          </Form.Item>
          <Form.Item
            label="类别名称"
            name="name"
            rules={[
              { required: true, message: '请输入类别名称' },
              { max: 100, message: '类别名称不能超过 100 个字符' },
            ]}
          >
            <Input placeholder="例如：人工成本" />
          </Form.Item>
          <Form.Item label="类别说明" name="description">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="排序" name="sort_no" style={{ flex: 1 }}>
              <InputNumber precision={0} style={{ width: '100%' }} />
            </Form.Item>
            {editingCategory ? (
              <Form.Item label="状态" name="status" style={{ flex: 1 }}>
                <Select
                  options={[
                    { value: 'active', label: '启用' },
                    { value: 'archived', label: '已归档' },
                  ]}
                />
              </Form.Item>
            ) : null}
          </Space>
        </Form>
      </Modal>

      <Modal
        title={editingRecord ? '编辑成本记录草稿' : '新增成本记录'}
        open={recordOpen}
        onCancel={() => {
          setRecordOpen(false)
          setEditingRecord(null)
        }}
        onOk={() => recordForm.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={savingRecord}
        width={640}
        destroyOnClose
      >
        {recordError ? (
          <Alert
            type="error"
            showIcon
            message="保存成本记录失败"
            description={errorMessage(recordError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<RecordValues>
          key={editingRecord?.id ?? 'new-record'}
          form={recordForm}
          layout="vertical"
          initialValues={
            editingRecord
              ? {
                  cost_category_id: editingRecord.cost_category_id,
                  contract_id: editingRecord.contract_id ?? undefined,
                  cost_no: editingRecord.cost_no,
                  cost_name: editingRecord.cost_name,
                  amount: Number(editingRecord.amount),
                  occurred_at: dayjs(editingRecord.occurred_at),
                  description: editingRecord.description ?? '',
                }
              : { occurred_at: dayjs() }
          }
          onFinish={(values) => void handleSaveRecord(values)}
          preserve={false}
        >
          {editingRecord ? (
            <Form.Item label="成本编号">
              <Input value={editingRecord.cost_no} disabled readOnly />
            </Form.Item>
          ) : (
            <Form.Item
              label="成本编号（可选）"
              name="cost_no"
              extra="留空由服务端自动生成；同一项目内不可重复。"
              rules={[{ max: 64, message: '成本编号不能超过 64 个字符' }]}
            >
              <Input placeholder="例如：COST-0001" />
            </Form.Item>
          )}
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="成本类别"
              name="cost_category_id"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择成本类别' }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="选择启用的成本类别"
                options={activeCategoryOptions}
                loading={categoriesQuery.isLoading}
              />
            </Form.Item>
            <Form.Item label="关联合同（可选）" name="contract_id" style={{ flex: 1 }}>
              <Select
                allowClear
                showSearch
                optionFilterProp="label"
                placeholder={canReadContracts ? '不关联合同' : '无合同查看权限'}
                options={contractOptions}
                loading={contractsQuery.isLoading}
                disabled={!canReadContracts}
              />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="成本名称"
              name="cost_name"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入成本名称' },
                { max: 200, message: '成本名称不能超过 200 个字符' },
              ]}
            >
              <Input placeholder="例如：现场人工费" />
            </Form.Item>
            <Form.Item
              label="金额（元）"
              name="amount"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入成本金额' },
                { type: 'number', min: 0.01, message: '成本金额必须大于 0' },
              ]}
            >
              <InputNumber min={0.01} precision={2} style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Form.Item
            label="发生日期"
            name="occurred_at"
            rules={[{ required: true, message: '请选择发生日期' }]}
          >
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea rows={2} maxLength={1000} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="冲销成本记录"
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
            message={`将冲销成本「${reverseTarget.cost_name}」（${formatMoney(reverseTarget.amount, reverseTarget.currency)}）`}
            description="冲销后该成本不再计入累计确认成本，操作会记录审计日志。"
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ReverseValues>
          key={reverseTarget?.id ?? 'reverse-cost'}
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
            <Input.TextArea rows={3} maxLength={1000} placeholder="例如：重复登记、票据作废" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={historyRecord ? `成本记录历史 · ${historyRecord.cost_name}` : '成本记录历史'}
        open={Boolean(historyRecord)}
        onCancel={() => setHistoryRecord(null)}
        footer={null}
        width={760}
        destroyOnClose
      >
        {historyQuery.isLoading ? (
          <LoadingBlock tip="正在加载操作历史…" />
        ) : historyQuery.isError ? (
          <ErrorState
            error={historyQuery.error}
            onRetry={() => void historyQuery.refetch()}
            title="操作历史加载失败"
          />
        ) : (historyQuery.data?.length ?? 0) === 0 ? (
          <EmptyState description="暂无操作历史" />
        ) : (
          <Table<CostHistory>
            rowKey="id"
            size="small"
            dataSource={historyQuery.data ?? []}
            pagination={false}
            scroll={{ x: 640 }}
            columns={[
              {
                title: '动作',
                dataIndex: 'action',
                width: 90,
                render: (value: string) => <Tag>{costHistoryActionLabel(value)}</Tag>,
              },
              {
                title: '状态快照',
                key: 'status',
                width: 100,
                render: (_, record) => {
                  const status = record.snapshot.status
                  if (typeof status !== 'string') return '—'
                  const meta = costRecordStatus(status)
                  return <Tag color={meta.color}>{meta.label}</Tag>
                },
              },
              {
                title: '金额快照',
                key: 'amount',
                width: 140,
                align: 'right',
                render: (_, record) => {
                  const amount = record.snapshot.amount
                  if (typeof amount !== 'string' && typeof amount !== 'number') return '—'
                  const currency =
                    typeof record.snapshot.currency === 'string'
                      ? record.snapshot.currency
                      : 'CNY'
                  return formatMoney(amount, currency)
                },
              },
              {
                title: '操作人',
                dataIndex: 'actor_user_id',
                width: 130,
                render: (value: string | null) => (value ? value.slice(0, 8) : '—'),
              },
              {
                title: '时间',
                dataIndex: 'created_at',
                width: 160,
                render: (value: string) => formatDateTime(value),
              },
            ]}
          />
        )}
      </Modal>
    </div>
  )
}
