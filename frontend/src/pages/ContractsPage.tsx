import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import type { Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Result,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { PlusOutlined, ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import { createContract, listContracts } from '../api/contracts'
import { listProjects } from '../api/projects'
import type { Contract, ContractCreateInput, ContractType } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { contractStatus, contractTypeLabel, formatMoney } from '../utils/format'

interface ContractFormValues {
  project_id: string
  contract_no: string
  contract_name: string
  contract_type?: ContractType
  counterparty_name: string
  counterparty_type?: string
  signed_at?: Dayjs | null
  effective_at?: Dayjs | null
  expired_at?: Dayjs | null
  original_amount: number
  currency?: string
  description?: string
}

const CONTRACT_TYPE_OPTIONS = [
  { value: 'construction', label: '施工合同' },
  { value: 'subcontract', label: '分包合同' },
  { value: 'labor', label: '劳务合同' },
  { value: 'equipment_purchase', label: '设备采购合同' },
  { value: 'material_purchase', label: '材料采购合同' },
  { value: 'service', label: '服务合同' },
  { value: 'other', label: '其他合同' },
]

const CONTRACT_STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'submitted', label: '待审核' },
  { value: 'active', label: '生效中' },
  { value: 'rejected', label: '已驳回' },
  { value: 'cancelled', label: '已取消' },
  { value: 'expired', label: '已到期' },
]

export function ContractsPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const tenantId = tenant?.id ?? 'none'
  const canRead = hasPermission('contract.read')
  const canManage = hasPermission('contract.manage')
  const canReadProjects = hasPermission('project.read')
  const initialProject = searchParams.get('project_id') ?? undefined
  const initialCreate = searchParams.get('create') === '1' && canManage
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [projectId, setProjectId] = useState<string | undefined>(initialProject)
  const [status, setStatus] = useState<string | undefined>(undefined)
  const [keyword, setKeyword] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [modalOpen, setModalOpen] = useState(initialCreate)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<unknown>(null)
  const [form] = Form.useForm<ContractFormValues>()

  const hasFilters = Boolean(keyword || status || projectId)

  const projectsQuery = useQuery({
    queryKey: ['projects', tenantId, 'contract-filter'],
    queryFn: () => listProjects({ page: 1, page_size: 200 }),
    enabled: Boolean(tenant?.id) && canRead && canReadProjects,
  })

  const contractsQuery = useQuery({
    queryKey: [
      'contracts',
      tenantId,
      page,
      pageSize,
      projectId ?? '',
      status ?? '',
      keyword,
    ],
    queryFn: () =>
      listContracts({
        page,
        page_size: pageSize,
        project_id: projectId,
        status,
        keyword: keyword || undefined,
      }),
    enabled: Boolean(tenant?.id) && canRead,
  })

  const projectOptions = useMemo(
    () =>
      (projectsQuery.data?.items ?? []).map((project) => ({
        value: project.id,
        label: `${project.name}（${project.project_no || project.code}）`,
      })),
    [projectsQuery.data],
  )
  const projectNameMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const project of projectsQuery.data?.items ?? []) {
      map.set(project.id, project.name)
    }
    return map
  }, [projectsQuery.data])

  const openCreate = () => {
    setCreateError(null)
    form.resetFields()
    form.setFieldsValue({
      project_id: projectId,
      contract_type: 'construction',
      currency: 'CNY',
    })
    setModalOpen(true)
  }

  const closeCreate = () => {
    setModalOpen(false)
    setCreateError(null)
  }

  const handleCreate = async (values: ContractFormValues) => {
    setCreating(true)
    setCreateError(null)
    try {
      const input: ContractCreateInput = {
        contract_no: values.contract_no.trim(),
        contract_name: values.contract_name.trim(),
        contract_type: values.contract_type ?? 'construction',
        counterparty_name: values.counterparty_name.trim(),
        counterparty_type: values.counterparty_type?.trim() || null,
        signed_at: values.signed_at?.format('YYYY-MM-DD') ?? null,
        effective_at: values.effective_at?.format('YYYY-MM-DD') ?? null,
        expired_at: values.expired_at?.format('YYYY-MM-DD') ?? null,
        original_amount: Number(values.original_amount).toFixed(2),
        currency: values.currency?.trim().toUpperCase() || 'CNY',
        description: values.description?.trim() || null,
      }
      const created = await createContract(values.project_id, input)
      message.success(`合同「${created.contract_name}」已创建`)
      closeCreate()
      await queryClient.invalidateQueries({ queryKey: ['contracts', tenantId] })
      if (created.id) {
        navigate(`/contracts/${created.id}`)
      }
    } catch (error) {
      setCreateError(error)
    } finally {
      setCreating(false)
    }
  }

  const resetFilters = () => {
    setSearchInput('')
    setKeyword('')
    setStatus(undefined)
    setProjectId(undefined)
    setPage(1)
  }

  if (!canRead) {
    return (
      <div className="page">
        <PageHeader title="合同管理" />
        <Alert
          type="info"
          showIcon
          message="缺少合同查看权限"
          description="当前账号没有「查看合同」权限。菜单隐藏不影响服务端校验，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  const columns: TableColumnsType<Contract> = [
    {
      title: '合同编号',
      dataIndex: 'contract_no',
      key: 'contract_no',
      width: 140,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '合同名称',
      key: 'contract_name',
      width: 220,
      render: (_, record) => (
        <Link to={`/contracts/${record.id}`} className="project-link">
          {record.contract_name}
        </Link>
      ),
    },
    {
      title: '所属项目',
      dataIndex: 'project_id',
      key: 'project_id',
      width: 180,
      render: (value: string) => projectNameMap.get(value) ?? '—',
    },
    {
      title: '合同类型',
      dataIndex: 'contract_type',
      key: 'contract_type',
      width: 130,
      render: (value: string) => contractTypeLabel(value),
    },
    {
      title: '相对方',
      dataIndex: 'counterparty_name',
      key: 'counterparty_name',
      width: 160,
      ellipsis: true,
    },
    {
      title: '当前合同金额',
      dataIndex: 'current_amount',
      key: 'current_amount',
      width: 150,
      align: 'right',
      render: (value: string, record) => formatMoney(value, record.currency),
    },
    {
      title: '已收款',
      dataIndex: 'received_amount',
      key: 'received_amount',
      width: 140,
      align: 'right',
      render: (value: string, record) => formatMoney(value, record.currency),
    },
    {
      title: '待收款',
      dataIndex: 'outstanding_amount',
      key: 'outstanding_amount',
      width: 140,
      align: 'right',
      render: (value: string, record) => formatMoney(value, record.currency),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const meta = contractStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      fixed: 'right',
      render: (_, record) => <Link to={`/contracts/${record.id}`}>查看详情</Link>,
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title="合同管理"
        description="合同、变更、付款计划与收款记录均来自服务端受控接口。"
        extra={
          canManage ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新建合同
            </Button>
          ) : (
            <Typography.Text type="secondary">当前账号无管理合同权限</Typography.Text>
          )
        }
      />

      <Card className="filter-card">
        <Space wrap size="middle">
          <Input.Search
            allowClear
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            onSearch={(value) => {
              setKeyword(value.trim())
              setPage(1)
            }}
            placeholder="搜索合同名称、编号或相对方"
            enterButton={<SearchOutlined />}
            style={{ width: 300 }}
            aria-label="搜索合同"
          />
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="全部项目"
            value={projectId}
            onChange={(value: string | undefined) => {
              setProjectId(value)
              setPage(1)
            }}
            options={projectOptions}
            loading={projectsQuery.isLoading}
            style={{ width: 240 }}
            aria-label="按项目筛选"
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
            options={CONTRACT_STATUS_OPTIONS}
            style={{ width: 140 }}
            aria-label="按状态筛选"
          />
          {hasFilters ? (
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置筛选
            </Button>
          ) : null}
        </Space>
      </Card>

      {contractsQuery.isError ? (
        isApiError(contractsQuery.error) && contractsQuery.error.isForbidden ? (
          <Result
            status="403"
            title="无权查看合同"
            subTitle={errorMessage(contractsQuery.error, '当前账号没有查看合同数据的权限。')}
          />
        ) : (
          <ErrorState
            error={contractsQuery.error}
            onRetry={() => void contractsQuery.refetch()}
            title="合同列表加载失败"
          />
        )
      ) : null}

      <Card>
        {contractsQuery.isLoading ? (
          <LoadingBlock tip="正在加载合同…" />
        ) : (contractsQuery.data?.items.length ?? 0) === 0 ? (
          hasFilters ? (
            <EmptyState description="没有符合筛选条件的合同">
              <Button onClick={resetFilters} style={{ marginTop: 16 }}>
                清除筛选条件
              </Button>
            </EmptyState>
          ) : (
            <EmptyState description="暂无合同">
              {canManage ? (
                <Button
                  type="primary"
                  icon={<PlusOutlined />}
                  onClick={openCreate}
                  style={{ marginTop: 16 }}
                >
                  创建第一份合同
                </Button>
              ) : (
                <Typography.Text type="secondary">当前账号无管理合同权限。</Typography.Text>
              )}
            </EmptyState>
          )
        ) : (
          <Table<Contract>
            rowKey="id"
            columns={columns}
            dataSource={contractsQuery.data?.items ?? []}
            loading={contractsQuery.isFetching}
            scroll={{ x: 1400 }}
            pagination={{
              current: contractsQuery.data?.page ?? page,
              pageSize: contractsQuery.data?.page_size ?? pageSize,
              total: contractsQuery.data?.total ?? 0,
              showSizeChanger: true,
              pageSizeOptions: [10, 20, 50, 100],
              showTotal: (total) => `共 ${total} 份合同`,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage)
                setPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>

      <Modal
        title="新建合同"
        open={modalOpen}
        onCancel={closeCreate}
        onOk={() => form.submit()}
        okText="创建合同"
        cancelText="取消"
        confirmLoading={creating}
        width={680}
        destroyOnClose
      >
        {createError ? (
          <Alert
            type="error"
            showIcon
            message="创建合同失败"
            description={errorMessage(createError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ContractFormValues>
          form={form}
          layout="vertical"
          initialValues={{
            project_id: initialProject,
            contract_type: 'construction',
            currency: 'CNY',
          }}
          onFinish={(values) => void handleCreate(values)}
          preserve={false}
        >
          <Form.Item
            label="所属项目"
            name="project_id"
            rules={[{ required: true, message: '请选择所属项目' }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="选择项目"
              options={projectOptions}
              loading={projectsQuery.isLoading}
            />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="合同编号"
              name="contract_no"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入合同编号' },
                { max: 64, message: '合同编号不能超过 64 个字符' },
              ]}
            >
              <Input placeholder="例如：HT-2026-001" autoFocus />
            </Form.Item>
            <Form.Item
              label="合同类型"
              name="contract_type"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请选择合同类型' }]}
            >
              <Select options={CONTRACT_TYPE_OPTIONS} />
            </Form.Item>
          </Space>
          <Form.Item
            label="合同名称"
            name="contract_name"
            rules={[
              { required: true, message: '请输入合同名称' },
              { max: 200, message: '合同名称不能超过 200 个字符' },
            ]}
          >
            <Input placeholder="例如：弱电总包合同" />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              label="相对方名称"
              name="counterparty_name"
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请输入相对方名称' },
                { max: 200, message: '相对方名称不能超过 200 个字符' },
              ]}
            >
              <Input placeholder="例如：业主单位" />
            </Form.Item>
            <Form.Item label="相对方类型" name="counterparty_type" style={{ flex: 1 }}>
              <Input placeholder="例如：建设单位" />
            </Form.Item>
          </Space>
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
                {
                  type: 'number',
                  min: 0,
                  message: '合同金额不能为负数',
                },
              ]}
            >
              <InputNumber min={0} precision={2} style={{ width: '100%' }} placeholder="例如：100000.00" />
            </Form.Item>
            <Form.Item
              label="币种"
              name="currency"
              style={{ width: 140 }}
              rules={[{ min: 3, max: 8, message: '币种代码长度需为 3–8 位' }]}
            >
              <Input placeholder="CNY" />
            </Form.Item>
          </Space>
          <Form.Item label="合同说明" name="description">
            <Input.TextArea rows={3} maxLength={2000} placeholder="合同范围与备注" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
