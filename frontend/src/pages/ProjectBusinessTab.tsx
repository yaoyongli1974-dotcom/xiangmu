import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  Alert,
  Button,
  Card,
  Col,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { PlusOutlined } from '@ant-design/icons'
import { listProjectContracts } from '../api/contracts'
import { getProjectBusiness } from '../api/workbench'
import type { Contract, UUID } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import {
  contractStatus,
  contractTypeLabel,
  formatMoney,
} from '../utils/format'

const METRIC_NOTE = '登记口径毛利=当前合同金额-累计确认成本，不等同于财务会计利润'

export function ProjectBusinessTab({ projectId }: { projectId: UUID }) {
  const { tenant, hasPermission } = useAuth()
  const tenantId = tenant?.id ?? 'none'
  const canReadBusiness = hasPermission('workbench.read')
  const canReadContracts = hasPermission('contract.read')
  const canManageContract = hasPermission('contract.manage')

  const businessQuery = useQuery({
    queryKey: ['project-business', tenantId, projectId],
    queryFn: () => getProjectBusiness(projectId),
    enabled: Boolean(tenant?.id) && Boolean(projectId) && canReadBusiness,
  })

  const contractsQuery = useQuery({
    queryKey: ['project-contracts', tenantId, projectId],
    queryFn: () => listProjectContracts(projectId, { page: 1, page_size: 100 }),
    enabled: Boolean(tenant?.id) && Boolean(projectId) && canReadContracts,
  })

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
      title: '类型',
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
      render: (_, record) => <Link to={`/contracts/${record.id}`}>查看详情</Link>,
    },
  ]

  const business = businessQuery.data
  const currency = business?.currency ?? 'CNY'

  return (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      {canReadBusiness ? (
        <Card
          title="项目经营汇总"
          extra={<Link to="/enterprise-workbench">查看经营工作台</Link>}
        >
          {businessQuery.isLoading ? (
            <LoadingBlock tip="正在加载项目经营汇总…" />
          ) : businessQuery.isError ? (
            <ErrorState
              error={businessQuery.error}
              onRetry={() => void businessQuery.refetch()}
              title="项目经营汇总加载失败"
            />
          ) : business ? (
            <Space direction="vertical" size="middle" style={{ width: '100%' }}>
              <Alert
                type="info"
                showIcon
                message="指标口径说明"
                description={business.metric_note || METRIC_NOTE}
              />
              <Row gutter={[16, 16]}>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="当前合同金额"
                      value={formatMoney(business.current_contract_amount, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="合同变更金额"
                      value={formatMoney(business.contract_change_amount, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="计划收款金额"
                      value={formatMoney(business.planned_receipt_amount, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="累计已收款"
                      value={formatMoney(business.received_amount, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="待收款金额"
                      value={formatMoney(business.outstanding_amount, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="累计确认成本"
                      value={formatMoney(business.confirmed_cost, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="未确认成本"
                      value={formatMoney(business.unconfirmed_cost, currency)}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="登记口径毛利"
                      value={formatMoney(business.registered_gross_margin, currency)}
                    />
                  </Card>
                </Col>
              </Row>
              <Typography.Text type="secondary">
                经营风险：{business.risk_count} 项
              </Typography.Text>
            </Space>
          ) : (
            <EmptyState description="暂无项目经营汇总" />
          )}
        </Card>
      ) : (
        <Alert
          type="info"
          showIcon
          message="缺少工作台查看权限"
          description="当前账号没有「查看工作台统计」权限，无法查看项目经营汇总。"
        />
      )}

      <Card
        title="项目合同"
        extra={
          canManageContract ? (
            <Link to={`/contracts?project_id=${projectId}&create=1`}>
              <Button type="primary" icon={<PlusOutlined />}>
                新建合同
              </Button>
            </Link>
          ) : null
        }
      >
        {!canReadContracts ? (
          <Alert
            type="info"
            showIcon
            message="缺少合同查看权限"
            description="当前账号没有「查看合同」权限，无法查看项目合同列表。"
          />
        ) : contractsQuery.isError ? (
          <ErrorState
            error={contractsQuery.error}
            onRetry={() => void contractsQuery.refetch()}
            title="项目合同加载失败"
          />
        ) : contractsQuery.isLoading ? (
          <LoadingBlock tip="正在加载项目合同…" />
        ) : (contractsQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState description="该项目暂无合同">
            {canManageContract ? (
              <Link to={`/contracts?project_id=${projectId}&create=1`}>
                <Button type="primary" icon={<PlusOutlined />} style={{ marginTop: 16 }}>
                  创建第一份合同
                </Button>
              </Link>
            ) : null}
          </EmptyState>
        ) : (
          <Table<Contract>
            rowKey="id"
            size="small"
            columns={columns}
            dataSource={contractsQuery.data?.items ?? []}
            loading={contractsQuery.isFetching}
            pagination={false}
            scroll={{ x: 1250 }}
          />
        )}
      </Card>
      <Card title="项目经营" size="small" style={{ marginTop: 16 }}>
        <Space wrap>
          <Link to={`/projects/${projectId}/business`}>四区总览</Link>
          <Link to={`/projects/${projectId}/budget`}>项目预算</Link>
          <Link to={`/projects/${projectId}/procurement/requests`}>采购需求</Link>
          <Link to={`/projects/${projectId}/procurement/orders`}>采购订单</Link>
          <Link to={`/projects/${projectId}/procurement/receipts`}>采购验收</Link>
          <Link to={`/projects/${projectId}/subcontracts`}>分包合同</Link>
          <Link to={`/projects/${projectId}/subcontracts/measurements`}>分包计量</Link>
          <Link to={`/projects/${projectId}/subcontracts/settlements`}>分包结算</Link>
          <Link to={`/projects/${projectId}/materials`}>材料目录</Link>
          <Link to={`/projects/${projectId}/materials/stock`}>仓库库存</Link>
          <Link to={`/projects/${projectId}/materials/returns`}>材料退库</Link>
          <Link to={`/projects/${projectId}/labor`}>劳务合同</Link>
          <Link to={`/projects/${projectId}/labor/work-records`}>劳务工作量</Link>
          <Link to={`/projects/${projectId}/labor/settlements`}>劳务结算</Link>
          <Link to={`/projects/${projectId}/payables`}>应付款</Link>
          <Link to={`/projects/${projectId}/payment-applications`}>付款申请</Link>
          <Link to={`/projects/${projectId}/payments`}>支付登记</Link>
          <Link to={`/projects/${projectId}/cost/reconciliation`}>成本对账</Link>
        </Space>
      </Card>
    </Space>
  )
}
