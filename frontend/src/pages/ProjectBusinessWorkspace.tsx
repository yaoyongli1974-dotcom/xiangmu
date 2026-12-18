import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { Alert, Card, Col, Descriptions, Empty, Result, Row, Space, Statistic, Table, Tabs, Tag, Typography } from 'antd'
import { errorMessage, isApiError } from '../api/client'
import {
  getBusinessSummary,
  getFourQuadrants,
  getQuadrantDetail,
  listPaymentApplications,
  listPayables,
  listSupplierPayments,
} from '../api/v010'
import { useAuth } from '../auth/AuthContext'
import { ErrorState, LoadingBlock } from '../components/States'

function money(v: unknown): string {
  return v === null || v === undefined ? '0.00' : String(v)
}

export function ProjectBusinessWorkspace() {
  const { id = '' } = useParams()
  const { hasPermission } = useAuth()
  const [quadrant, setQuadrant] = useState('budget')
  const canCost = hasPermission('cost.read')
  const canBusiness = hasPermission('business.read') || canCost
  const canPayables = hasPermission('payables.read')

  const quadrants = useQuery({
    queryKey: ['four-quadrants', id],
    queryFn: () => getFourQuadrants(id),
    enabled: !!id && canCost,
    retry: false,
  })
  const detail = useQuery({
    queryKey: ['quadrant-detail', id, quadrant],
    queryFn: () => getQuadrantDetail(id, quadrant),
    enabled: !!id && canCost,
    retry: false,
  })
  const summary = useQuery({
    queryKey: ['business-summary', id],
    queryFn: () => getBusinessSummary(id),
    enabled: !!id && canBusiness,
    retry: false,
  })
  const payables = useQuery({
    queryKey: ['project-payables', id],
    queryFn: () => listPayables(id),
    enabled: !!id && canPayables,
    retry: false,
  })
  const applications = useQuery({
    queryKey: ['project-payment-applications', id],
    queryFn: () => listPaymentApplications(id),
    enabled: !!id && canPayables,
    retry: false,
  })
  const payments = useQuery({
    queryKey: ['project-supplier-payments', id],
    queryFn: () => listSupplierPayments(id),
    enabled: !!id && canPayables,
    retry: false,
  })

  if (!canCost && !canBusiness && !canPayables) {
    return <Result status="403" title="无权查看项目经营数据" />
  }

  const q = quadrants.data ?? {}
  const detailColumns = [
    { title: '编号', dataIndex: 'entry_no', render: (v: unknown, r: Record<string, unknown>) => String(r.cost_no ?? r.payment_no ?? r.source_domain ?? v ?? r.id ?? '') },
    { title: '名称/来源', dataIndex: 'name', render: (v: unknown, r: Record<string, unknown>) => String(v ?? r.source_domain ?? r.cost_name ?? r.source_id ?? '') },
    { title: '金额', dataIndex: 'amount', render: (v: unknown, r: Record<string, unknown>) => money(v ?? r.commitment_amount ?? r.net_amount ?? r.amount) },
    { title: '状态', dataIndex: 'status', render: (v: unknown) => (v ? <Tag>{String(v)}</Tag> : '-') },
  ]

  return (
    <div>
      <Typography.Title level={4}>项目经营分析</Typography.Title>
      {quadrants.error ? (
        <Alert type="error" message={isApiError(quadrants.error) ? errorMessage(quadrants.error) : '加载四区失败'} />
      ) : quadrants.isLoading ? (
        <LoadingBlock />
      ) : (
        <Row gutter={[16, 16]}>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="目标成本" value={money(q.budget_amount)} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="有效承诺" value={money(q.commitment_amount)} suffix={<Tag color={q.commitment_over_budget ? 'red' : 'green'}>{q.commitment_over_budget ? '超预算' : '正常'}</Tag>} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="实际成本" value={money(q.actual_amount)} suffix={<Tag color={q.actual_over_budget ? 'red' : 'green'}>{q.actual_over_budget ? '超预算' : '正常'}</Tag>} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="已支付" value={money(q.paid_amount)} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="预算余额" value={money(q.budget_remaining)} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="未履约承诺" value={money(q.open_commitment_amount)} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="未支付应付" value={money(q.unpaid_amount)} /></Card></Col>
          <Col xs={24} md={8} lg={6}><Card><Statistic title="待审批承诺" value={money(q.pending_commitment_amount)} /></Card></Col>
        </Row>
      )}
      {summary.data && Array.isArray(summary.data.risks) && (summary.data.risks as unknown[]).length > 0 ? (
        <Alert style={{ marginTop: 16 }} type="warning" message="经营风险提示" description={(summary.data.risks as { message?: string }[]).map((r) => r.message).join('；')} />
      ) : null}
      <Space style={{ marginTop: 16 }} wrap>
        <Link to={`/projects/${id}?tab=business`}>返回项目经营</Link>
      </Space>
      <Tabs
        style={{ marginTop: 16 }}
        activeKey={quadrant}
        onChange={(k) => setQuadrant(k)}
        items={[
          { key: 'budget', label: '预算明细' },
          { key: 'commitment', label: '承诺明细' },
          { key: 'actual', label: '实际成本' },
          { key: 'paid', label: '已支付' },
          { key: 'legacy_manual', label: '历史手工成本' },
        ]}
      />
      {detail.error ? (
        <ErrorState error={detail.error} />
      ) : (
        <Table
          size="small"
          rowKey={(r) => String((r as Record<string, unknown>).id ?? Math.random())}
          loading={detail.isLoading}
          columns={detailColumns}
          dataSource={(detail.data?.items ?? []) as Record<string, unknown>[]}
          locale={{ emptyText: <Empty description="暂无数据" /> }}
          pagination={{ pageSize: 10 }}
        />
      )}
      {canPayables ? (
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col xs={24} lg={12}>
            <Card title="应付款" extra={<Link to={`/projects/${id}/payables`}>查看全部</Link>}>
              {payables.error ? <ErrorState error={payables.error} /> : (
                <Table
                  size="small"
                  loading={payables.isLoading}
                  rowKey="id"
                  pagination={{ pageSize: 5 }}
                  dataSource={(payables.data?.items ?? []) as Record<string, unknown>[]}
                  columns={[
                    { title: '应付单号', dataIndex: 'payable_no' },
                    { title: '金额', dataIndex: 'total_amount', render: (v: unknown) => money(v) },
                    { title: '已付', dataIndex: 'paid_amount', render: (v: unknown) => money(v) },
                    { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
                  ]}
                />
              )}
            </Card>
          </Col>
          <Col xs={24} lg={12}>
            <Card title="付款申请" extra={<Link to={`/projects/${id}/payment-applications`}>查看全部</Link>}>
              {applications.error ? <ErrorState error={applications.error} /> : (
                <Table
                  size="small"
                  loading={applications.isLoading}
                  rowKey="id"
                  pagination={{ pageSize: 5 }}
                  dataSource={(applications.data?.items ?? []) as Record<string, unknown>[]}
                  columns={[
                    { title: '申请单号', dataIndex: 'application_no' },
                    { title: '申请金额', dataIndex: 'total_applied_amount', render: (v: unknown) => money(v) },
                    { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
                  ]}
                />
              )}
            </Card>
          </Col>
          <Col xs={24} lg={12}>
            <Card title="支付记录" extra={<Link to={`/projects/${id}/payments`}>查看全部</Link>}>
              {payments.error ? <ErrorState error={payments.error} /> : (
                <Table
                  size="small"
                  loading={payments.isLoading}
                  rowKey="id"
                  pagination={{ pageSize: 5 }}
                  dataSource={(payments.data?.items ?? []) as Record<string, unknown>[]}
                  columns={[
                    { title: '支付单号', dataIndex: 'payment_no' },
                    { title: '金额', dataIndex: 'amount', render: (v: unknown) => money(v) },
                    { title: '冲销', dataIndex: 'reversed_amount', render: (v: unknown) => money(v) },
                  ]}
                />
              )}
            </Card>
          </Col>
        </Row>
      ) : null}
      {summary.data ? (
        <Card style={{ marginTop: 16 }} title="经营摘要">
          <Descriptions column={2} size="small">
            <Descriptions.Item label="应付总额">{money(summary.data.payable_total_amount)}</Descriptions.Item>
            <Descriptions.Item label="已批准未支付">{money(summary.data.approved_unpaid_amount)}</Descriptions.Item>
            <Descriptions.Item label="已申请付款">{money(summary.data.applied_payment_amount)}</Descriptions.Item>
            <Descriptions.Item label="业务驱动实际成本">{money(summary.data.business_actual_amount)}</Descriptions.Item>
            <Descriptions.Item label="历史手工实际成本">{money(summary.data.legacy_manual_actual_amount)}</Descriptions.Item>
            <Descriptions.Item label="已履约承诺">{money(summary.data.fulfilled_commitment_amount)}</Descriptions.Item>
          </Descriptions>
        </Card>
      ) : null}
    </div>
  )
}
