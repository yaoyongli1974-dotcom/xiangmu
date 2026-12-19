import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import type { Dayjs } from 'dayjs'
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Result,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import { listProjects } from '../api/projects'
import { getEnterpriseWorkbench } from '../api/workbench'
import { getEnterpriseCostRanking, getEnterpriseRiskRanking } from '../api/business'
import type { ProjectOperating, RiskItem } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import {
  formatDate,
  formatMoney,
  projectStatus,
  riskLevel,
  riskTypeLabel,
} from '../utils/format'

const METRIC_NOTE = '登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润'

const projectColumns: TableColumnsType<ProjectOperating> = [
  {
    title: '项目',
    key: 'name',
    fixed: 'left',
    width: 200,
    render: (_, record) => (
      <Space direction="vertical" size={0}>
        <Link to={`/projects/${record.id}`} className="project-link">
          {record.name}
        </Link>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {record.code}
        </Typography.Text>
      </Space>
    ),
  },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    width: 96,
    render: (value: string) => {
      const meta = projectStatus(value)
      return <Tag color={meta.color}>{meta.label}</Tag>
    },
  },
  {
    title: '项目经理',
    dataIndex: 'project_manager_name',
    key: 'manager',
    width: 110,
    render: (value: string | null) => value || '—',
  },
  {
    title: '当前合同金额',
    dataIndex: 'current_contract_amount',
    key: 'current',
    width: 150,
    align: 'right',
    render: (value: string, record) => formatMoney(value, record.currency),
  },
  {
    title: '已收款',
    dataIndex: 'received_amount',
    key: 'received',
    width: 140,
    align: 'right',
    render: (value: string, record) => formatMoney(value, record.currency),
  },
  {
    title: '待收款',
    dataIndex: 'outstanding_amount',
    key: 'outstanding',
    width: 140,
    align: 'right',
    render: (value: string, record) => formatMoney(value, record.currency),
  },
  {
    title: '确认成本',
    dataIndex: 'confirmed_cost',
    key: 'confirmed_cost',
    width: 140,
    align: 'right',
    render: (value: string, record) => formatMoney(value, record.currency),
  },
  {
    title: '登记口径毛利',
    dataIndex: 'registered_gross_margin',
    key: 'margin',
    width: 150,
    align: 'right',
    render: (value: string, record) => formatMoney(value, record.currency),
  },
  {
    title: '经营风险',
    key: 'risk',
    width: 110,
    render: (_, record) => (
      <Tag color={record.risk_status === 'risk' ? 'red' : 'green'}>
        {record.risk_status === 'risk' ? `风险 ${record.risk_count}` : '正常'}
      </Tag>
    ),
  },
]

const riskColumns: TableColumnsType<RiskItem> = [
  {
    title: '级别',
    dataIndex: 'level',
    key: 'level',
    width: 80,
    render: (value: string) => {
      const meta = riskLevel(value)
      return <Tag color={meta.color}>{meta.label}</Tag>
    },
  },
  {
    title: '风险类型',
    dataIndex: 'risk_type',
    key: 'risk_type',
    width: 170,
    render: (value: string) => riskTypeLabel(value),
  },
  {
    title: '项目',
    key: 'project',
    width: 180,
    render: (_, record) => <Link to={`/projects/${record.project_id}`}>{record.project_name}</Link>,
  },
  {
    title: '说明',
    dataIndex: 'message',
    key: 'message',
  },
  {
    title: '关联合同',
    key: 'contract',
    width: 100,
    render: (_, record) =>
      record.contract_id ? <Link to={`/contracts/${record.contract_id}`}>查看合同</Link> : '—',
  },
]

export function EnterpriseWorkbenchPage() {
  const { tenant, hasPermission } = useAuth()
  const tenantId = tenant?.id ?? 'none'
  const canRead = hasPermission('business.read')
  const canReadProjects = hasPermission('project.read')
  const [projectId, setProjectId] = useState<string | undefined>(undefined)
  const [dateRange, setDateRange] = useState<[Dayjs | null, Dayjs | null] | null>(null)
  const dateFrom = dateRange?.[0]?.format('YYYY-MM-DD')
  const dateTo = dateRange?.[1]?.format('YYYY-MM-DD')

  const projectsQuery = useQuery({
    queryKey: ['projects', tenantId, 'enterprise-filter'],
    queryFn: () => listProjects({ page: 1, page_size: 200 }),
    enabled: Boolean(tenant?.id) && canRead && canReadProjects,
  })

  const workbenchQuery = useQuery({
    queryKey: ['enterprise-workbench', tenantId, projectId ?? '', dateFrom ?? '', dateTo ?? ''],
    queryFn: () =>
      getEnterpriseWorkbench({
        project_id: projectId,
        date_from: dateFrom,
        date_to: dateTo,
      }),
    enabled: Boolean(tenant?.id) && canRead,
  })

  const costRankingQuery = useQuery({
    queryKey: ['enterprise-cost-ranking', tenantId, dateFrom ?? '', dateTo ?? ''],
    queryFn: () => getEnterpriseCostRanking({ metric: 'actual_over_budget', date_from: dateFrom, date_to: dateTo }),
    enabled: Boolean(tenant?.id) && canRead && workbenchQuery.isSuccess,
    retry: false,
  })
  const cashRankingQuery = useQuery({
    queryKey: ['enterprise-risk-ranking', tenantId, dateFrom ?? '', dateTo ?? ''],
    queryFn: () => getEnterpriseRiskRanking({ dimension: 'cash_pressure' }),
    enabled: Boolean(tenant?.id) && canRead && workbenchQuery.isSuccess,
    retry: false,
  })

  if (!canRead) {
    return (
      <div className="page">
        <PageHeader title="经营工作台" />
        <Alert
          type="info"
          showIcon
          message="缺少经营工作台权限"
          description="当前账号没有「查看企业经营」权限。菜单隐藏不影响服务端校验，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  const header = (
    <PageHeader
      title="经营工作台"
      description="按项目汇总合同、收款与成本数据，指标直接来自服务端聚合接口。"
    />
  )

  if (workbenchQuery.isLoading) {
    return (
      <div className="page">
        {header}
        <Card>
          <LoadingBlock tip="正在加载经营工作台数据…" />
        </Card>
      </div>
    )
  }

  if (workbenchQuery.isError) {
    if (isApiError(workbenchQuery.error) && workbenchQuery.error.isForbidden) {
      return (
        <div className="page">
          {header}
          <Result
            status="403"
            title="无权访问经营工作台"
            subTitle={errorMessage(workbenchQuery.error, '当前账号没有查看企业经营数据的权限。')}
          />
        </div>
      )
    }
    return (
      <div className="page">
        {header}
        <ErrorState
          error={workbenchQuery.error}
          onRetry={() => void workbenchQuery.refetch()}
          title="经营工作台加载失败"
        />
      </div>
    )
  }

  const data = workbenchQuery.data
  if (!data) {
    return (
      <div className="page">
        {header}
        <EmptyState description="暂无经营工作台数据" />
      </div>
    )
  }

  const overview = data.overview
  const currency = overview.currency || 'CNY'
  const metricNote = overview.metric_note || METRIC_NOTE
  const projectOptions = (projectsQuery.data?.items ?? []).map((project) => ({
    value: project.id,
    label: `${project.name}（${project.project_no || project.code}）`,
  }))
  const hasFilters = Boolean(projectId || dateRange)

  const resetFilters = () => {
    setProjectId(undefined)
    setDateRange(null)
  }

  return (
    <div className="page">
      {header}

      <Card className="filter-card">
        <Space wrap size="middle">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="全部项目"
            value={projectId}
            loading={projectsQuery.isLoading}
            onChange={(value: string | undefined) => setProjectId(value)}
            options={projectOptions}
            style={{ width: 260 }}
            aria-label="按项目筛选"
            disabled={!canReadProjects}
          />
          <DatePicker.RangePicker
            value={dateRange}
            onChange={(value) => setDateRange(value as [Dayjs | null, Dayjs | null] | null)}
            aria-label="按日期范围筛选"
          />
          {hasFilters ? (
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置筛选
            </Button>
          ) : null}
          {!canReadProjects ? (
            <Typography.Text type="secondary">当前账号缺少项目查看权限，无法按项目筛选</Typography.Text>
          ) : null}
        </Space>
      </Card>

      <Alert type="info" showIcon message="指标口径说明" description={metricNote} />

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="项目总数" value={overview.total_projects} suffix="个" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="在建项目" value={overview.active_projects} suffix="个" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="已完成项目" value={overview.completed_projects} suffix="个" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="经营风险"
              value={overview.risk_count}
              suffix="项"
              valueStyle={{ color: overview.risk_count > 0 ? '#cf1322' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="合同原始金额"
              value={formatMoney(overview.contract_original_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="合同变更金额"
              value={formatMoney(overview.contract_change_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="当前合同金额"
              value={formatMoney(overview.contract_current_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="计划收款金额"
              value={formatMoney(overview.planned_receipt_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="累计已收款"
              value={formatMoney(overview.received_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="待收款金额"
              value={formatMoney(overview.outstanding_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="累计确认成本"
              value={formatMoney(overview.confirmed_cost_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="未确认成本"
              value={formatMoney(overview.unconfirmed_cost_amount, currency)}
            />
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card size="small">
            <Statistic
              title="登记口径毛利"
              value={formatMoney(overview.registered_gross_margin, currency)}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {metricNote}
            </Typography.Text>
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card size="small" title="统计范围">
            <Space direction="vertical" size={4}>
              <Typography.Text>
                {overview.scope === 'tenant' ? '全租户项目' : '本人参与项目'}
              </Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                日期范围：{formatDate(overview.date_from)} 至 {formatDate(overview.date_to)}
              </Typography.Text>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card title="项目经营列表">
        {data.projects.length === 0 ? (
          <EmptyState description="暂无项目经营数据" />
        ) : (
          <Table<ProjectOperating>
            rowKey="id"
            columns={projectColumns}
            dataSource={data.projects}
            pagination={false}
            scroll={{ x: 1280 }}
          />
        )}
      </Card>

      <Card title={`经营风险（${data.risks.length}）`}>
        {data.risks.length === 0 ? (
          <EmptyState description="暂无经营风险" />
        ) : (
          <Table<RiskItem>
            rowKey={(record) => `${record.project_id}:${record.risk_type}:${record.message}`}
            columns={riskColumns}
            dataSource={data.risks}
            pagination={false}
            scroll={{ x: 900 }}
          />
        )}
      </Card>

      {overview.budget_amount !== undefined ? (
        <Row gutter={[16, 16]}>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="预算总额" value={formatMoney(overview.budget_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="承诺成本总额" value={formatMoney(overview.commitment_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="实际成本总额" value={formatMoney(overview.actual_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="已支付金额" value={formatMoney(overview.paid_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="应付未付金额" value={formatMoney(overview.unpaid_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="未履约承诺" value={formatMoney(overview.open_commitment_amount, currency)} /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="成本风险项目" value={overview.cost_risk_project_count ?? 0} suffix="个" /></Card>
          </Col>
          <Col xs={12} md={6}>
            <Card size="small"><Statistic title="高风险项目" value={overview.high_risk_project_count ?? 0} suffix="个" /></Card>
          </Col>
        </Row>
      ) : null}

      {costRankingQuery.data || cashRankingQuery.data ? (
        <Row gutter={[16, 16]}>
          <Col xs={24} lg={12}>
            <Card size="small" title="成本偏差排行">
              {(costRankingQuery.data?.items as { project_id?: string; name?: string; value?: string }[] | undefined ?? []).length === 0 ? (
                <EmptyState description="暂无成本偏差排行" />
              ) : (
                <Table
                  size="small"
                  rowKey={(r) => String(r.project_id)}
                  pagination={{ pageSize: 5 }}
                  dataSource={(costRankingQuery.data?.items ?? []) as Record<string, unknown>[]}
                  columns={[
                    { title: '项目', dataIndex: 'name' },
                    { title: '超预算金额', dataIndex: 'value', render: (v: unknown) => formatMoney(v as string, currency) },
                  ]}
                />
              )}
            </Card>
          </Col>
          <Col xs={24} lg={12}>
            <Card size="small" title="资金压力排行">
              {(cashRankingQuery.data?.items as unknown[] | undefined ?? []).length === 0 ? (
                <EmptyState description="暂无资金压力排行" />
              ) : (
                <Table
                  size="small"
                  rowKey={(r) => String(r.project_id)}
                  pagination={{ pageSize: 5 }}
                  dataSource={(cashRankingQuery.data?.items ?? []) as Record<string, unknown>[]}
                  columns={[
                    { title: '项目', dataIndex: 'name' },
                    { title: '应付未付', dataIndex: 'unpaid_amount', render: (v: unknown) => formatMoney(v as string, currency) },
                    { title: '逾期金额', dataIndex: 'overdue_amount', render: (v: unknown) => formatMoney(v as string, currency) },
                  ]}
                />
              )}
            </Card>
          </Col>
        </Row>
      ) : null}
    </div>
  )
}
