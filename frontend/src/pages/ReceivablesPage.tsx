import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  Alert,
  Button,
  Card,
  Col,
  Input,
  Result,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import { listContracts, listGlobalChanges } from '../api/contracts'
import { listProjects } from '../api/projects'
import type { Contract, ContractChange } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import {
  contractChangeStatus,
  contractStatus,
  formatDate,
  formatMoney,
} from '../utils/format'

function toAmount(value: string | number | null | undefined): number {
  const amount = typeof value === 'number' ? value : Number(value ?? 0)
  return Number.isFinite(amount) ? amount : 0
}

export function ReceivablesPage() {
  const { tenant, hasPermission } = useAuth()
  const tenantId = tenant?.id ?? 'none'
  const canReadPayment = hasPermission('payment.read')
  const canReadContract = hasPermission('contract.read')
  const canReadProjects = hasPermission('project.read')
  const enabled = Boolean(tenant?.id) && canReadPayment && canReadContract
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [keyword, setKeyword] = useState('')
  const [searchInput, setSearchInput] = useState('')

  const projectsQuery = useQuery({
    queryKey: ['projects', tenantId, 'receivables-filter'],
    queryFn: () => listProjects({ page: 1, page_size: 200 }),
    enabled: enabled && canReadProjects,
  })

  const contractsQuery = useQuery({
    queryKey: ['receivables-contracts', tenantId, page, pageSize, keyword],
    queryFn: () =>
      listContracts({
        page,
        page_size: pageSize,
        keyword: keyword || undefined,
      }),
    enabled,
  })

  const changesQuery = useQuery({
    queryKey: ['global-contract-changes', tenantId, 'submitted'],
    queryFn: () => listGlobalChanges({ page: 1, page_size: 5, status: 'submitted' }),
    enabled,
  })

  const projectNameMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const project of projectsQuery.data?.items ?? []) {
      map.set(project.id, project.name)
    }
    return map
  }, [projectsQuery.data])

  if (!canReadPayment) {
    return (
      <div className="page">
        <PageHeader title="收款管理" />
        <Alert
          type="info"
          showIcon
          message="缺少收款管理权限"
          description="当前账号没有「查看收付款」权限。菜单隐藏不影响服务端校验，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  if (!canReadContract) {
    return (
      <div className="page">
        <PageHeader title="收款管理" />
        <Alert
          type="info"
          showIcon
          message="缺少合同查看权限"
          description="收款与合同变更汇总依赖合同查看权限，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  const header = (
    <PageHeader
      title="收款管理"
      description="汇总可访问合同的当前金额、已收款与待收款，并可进入合同详情查看付款计划与收款记录。"
    />
  )

  const contractColumns: TableColumnsType<Contract> = [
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
      width: 160,
      render: (value: string) => projectNameMap.get(value) ?? '—',
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 96,
      render: (value: string) => {
        const meta = contractStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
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
      title: '收款进度',
      key: 'progress',
      width: 110,
      render: (_, record) => {
        const received = toAmount(record.received_amount)
        const current = toAmount(record.current_amount)
        if (current <= 0) return <Tag>无合同金额</Tag>
        if (received >= current) return <Tag color="green">已收讫</Tag>
        if (received > 0) return <Tag color="processing">部分收款</Tag>
        return <Tag>待收款</Tag>
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 190,
      fixed: 'right',
      render: (_, record) => (
        <Space size={8} wrap>
          <Link to={`/contracts/${record.id}?tab=plans`}>付款计划</Link>
          <Link to={`/contracts/${record.id}?tab=receipts`}>收款记录</Link>
        </Space>
      ),
    },
  ]

  const changeColumns: TableColumnsType<ContractChange> = [
    {
      title: '变更编号',
      dataIndex: 'change_no',
      key: 'change_no',
      width: 120,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '变更原因',
      dataIndex: 'change_reason',
      key: 'change_reason',
    },
    {
      title: '变更金额',
      dataIndex: 'amount_delta',
      key: 'amount_delta',
      width: 130,
      align: 'right',
      render: (value: string) => formatMoney(value),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 90,
      render: (value: string) => {
        const meta = contractChangeStatus(value)
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: '提交时间',
      dataIndex: 'submitted_at',
      key: 'submitted_at',
      width: 120,
      render: (value: string | null) => formatDate(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 110,
      render: (_, record) => (
        <Link to={`/contracts/${record.contract_id}?tab=changes`}>审核变更</Link>
      ),
    },
  ]

  if (contractsQuery.isLoading) {
    return (
      <div className="page">
        {header}
        <Card>
          <LoadingBlock tip="正在加载收款汇总…" />
        </Card>
      </div>
    )
  }

  if (contractsQuery.isError) {
    if (isApiError(contractsQuery.error) && contractsQuery.error.isForbidden) {
      return (
        <div className="page">
          {header}
          <Result
            status="403"
            title="无权查看收款数据"
            subTitle={errorMessage(contractsQuery.error, '当前账号没有查看收款汇总的权限。')}
          />
        </div>
      )
    }
    return (
      <div className="page">
        {header}
        <ErrorState
          error={contractsQuery.error}
          onRetry={() => void contractsQuery.refetch()}
          title="收款汇总加载失败"
        />
      </div>
    )
  }

  const items = contractsQuery.data?.items ?? []
  const currency = items[0]?.currency ?? 'CNY'
  const pageCurrent = items.reduce((sum, item) => sum + toAmount(item.current_amount), 0)
  const pageReceived = items.reduce((sum, item) => sum + toAmount(item.received_amount), 0)
  const pageOutstanding = items.reduce((sum, item) => sum + toAmount(item.outstanding_amount), 0)
  const hasFilters = Boolean(keyword)

  const resetFilters = () => {
    setSearchInput('')
    setKeyword('')
    setPage(1)
  }

  return (
    <div className="page">
      {header}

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
            style={{ width: 320 }}
            aria-label="搜索合同"
          />
          {hasFilters ? (
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置筛选
            </Button>
          ) : null}
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="合同总数" value={contractsQuery.data?.total ?? 0} suffix="份" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="本页当前合同金额" value={formatMoney(pageCurrent, currency)} />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="本页已收款" value={formatMoney(pageReceived, currency)} />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="本页待收款"
              value={formatMoney(pageOutstanding, currency)}
              valueStyle={{ color: pageOutstanding > 0 ? '#d46b08' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      <Card title="合同收款概览">
        {items.length === 0 ? (
          hasFilters ? (
            <EmptyState description="没有符合筛选条件的合同">
              <Button onClick={resetFilters} style={{ marginTop: 16 }}>
                清除筛选条件
              </Button>
            </EmptyState>
          ) : (
            <EmptyState description="暂无可查看的合同收款数据" />
          )
        ) : (
          <Table<Contract>
            rowKey="id"
            columns={contractColumns}
            dataSource={items}
            loading={contractsQuery.isFetching}
            scroll={{ x: 1320 }}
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

      <Card title="待审核合同变更">
        {changesQuery.isLoading ? (
          <LoadingBlock tip="正在加载待审核变更…" />
        ) : changesQuery.isError ? (
          <ErrorState
            error={changesQuery.error}
            onRetry={() => void changesQuery.refetch()}
            title="待审核变更加载失败"
          />
        ) : (changesQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState description="暂无待审核合同变更" />
        ) : (
          <Table<ContractChange>
            rowKey="id"
            size="small"
            columns={changeColumns}
            dataSource={changesQuery.data?.items ?? []}
            pagination={false}
            scroll={{ x: 820 }}
          />
        )}
      </Card>
    </div>
  )
}
