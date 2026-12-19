import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
  Modal,
  Result,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd'
import { errorMessage, isApiError } from '../api/client'
import {
  getBusinessSummary,
  getFourQuadrants,
  getQuadrantDetail,
  listPaymentApplications,
  listPayables,
  listSupplierPayments,
} from '../api/v010'
import {
  assignBusinessAlert,
  evaluateBusinessAlerts,
  getBusinessAlert,
  getCashPlanningAging,
  getCashPlanningForecast,
  getCashPlanningOverview,
  getChangeImpactDetail,
  getProjectBusinessOverview,
  getProjectCostTrend,
  getProjectCostVariance,
  getProjectProfitForecast,
  getProjectWbsCostDetail,
  getProjectWbsCosts,
  listBusinessAlerts,
  listChangeImpacts,
  resolveBusinessAlert,
} from '../api/business'
import { useAuth } from '../auth/AuthContext'
import { ErrorState, LoadingBlock } from '../components/States'

function money(v: unknown): string {
  return v === null || v === undefined ? '0.00' : String(v)
}

function fmt(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v)
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function pct(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  return `${(Number(v) * 100).toFixed(2)}%`
}

const ALERT_TAB_KEYS = ['overview', 'variance', 'alerts', 'cash-planning', 'wbs-costs', 'change-impacts', 'forecast']

// --- 经营总览 ---------------------------------------------------------------

function OverviewTab({ id }: { id: string }) {
  const q = useQuery({
    queryKey: ['business-overview', id],
    queryFn: () => getProjectBusinessOverview(id),
    enabled: !!id,
    retry: false,
  })
  if (q.error) return <ErrorState error={q.error} />
  if (q.isLoading) return <LoadingBlock />
  const d = (q.data ?? {}) as Record<string, unknown>
  return (
    <div>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="当前有效合同额" value={fmt(d.current_contract_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="有效预算" value={fmt(d.budget_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="承诺成本" value={fmt(d.commitment_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="实际成本" value={fmt(d.actual_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="已支付" value={fmt(d.paid_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="应付未付" value={fmt(d.unpaid_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="未履约承诺" value={fmt(d.open_commitment_amount)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="预算剩余" value={fmt(d.budget_remaining)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="预计完工成本 (EAC)" value={fmt(d.eac)} suffix={<Tag>basis={String(d.basis ?? 'commitment')}</Tag>} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="预计毛利" value={fmt(d.forecast_gross_margin)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="预计毛利率" value={pct(d.forecast_gross_margin_rate)} /></Card></Col>
        <Col xs={24} md={8} lg={6}><Card><Statistic title="数据完整度" value={d.data_completeness ? Object.values(d.data_completeness as Record<string, boolean>).filter(Boolean).length : 0} /></Card></Col>
      </Row>
      {d.forecast_metric_note ? (
        <Alert style={{ marginTop: 16 }} type="info" message={String(d.forecast_metric_note)} />
      ) : null}
      {d.data_completeness ? (
        <Card style={{ marginTop: 16 }} title="数据完整度" size="small">
          <Descriptions column={2} size="small">
            {Object.entries(d.data_completeness as Record<string, unknown>).map(([k, v]) => (
              <Descriptions.Item key={k} label={k}>{v ? '是' : '否'}</Descriptions.Item>
            ))}
          </Descriptions>
        </Card>
      ) : null}
      <TrendSection id={id} />
    </div>
  )
}

function TrendSection({ id }: { id: string }) {
  const q = useQuery({
    queryKey: ['business-cost-trend', id],
    queryFn: () => getProjectCostTrend(id, { granularity: 'month' }),
    enabled: !!id,
    retry: false,
  })
  if (q.error) return <Alert style={{ marginTop: 16 }} type="warning" message="成本趋势加载失败" />
  const items = ((q.data?.items ?? []) as Record<string, unknown>[])
  if (!items.length) return null
  return (
    <Card style={{ marginTop: 16 }} title="实际成本趋势（月度）" size="small">
      <Table
        size="small"
        rowKey={(r) => String(r.period)}
        pagination={{ pageSize: 6 }}
        dataSource={items}
        columns={[
          { title: '期间', dataIndex: 'period' },
          { title: '业务实际成本', dataIndex: 'business_actual_amount', render: (v: unknown) => money(v) },
          { title: '历史手工成本', dataIndex: 'legacy_manual_actual_amount', render: (v: unknown) => money(v) },
          { title: '实际成本合计', dataIndex: 'actual_amount', render: (v: unknown) => money(v) },
        ]}
      />
    </Card>
  )
}

// --- 成本偏差 ---------------------------------------------------------------

function VarianceTab({ id }: { id: string }) {
  const [dimension, setDimension] = useState('category')
  const q = useQuery({
    queryKey: ['business-cost-variance', id, dimension],
    queryFn: () => getProjectCostVariance(id, { dimension }),
    enabled: !!id,
    retry: false,
  })
  if (q.error) return <ErrorState error={q.error} />
  const summary = (q.data?.summary ?? {}) as Record<string, unknown>
  const rows = (q.data?.rows ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Space style={{ marginBottom: 12 }}>
        <Typography.Text>维度</Typography.Text>
        <Select
          value={dimension}
          style={{ width: 160 }}
          onChange={setDimension}
          options={[
            { value: 'category', label: '成本科目' },
            { value: 'wbs', label: 'WBS' },
            { value: 'source', label: '业务来源' },
            { value: 'project', label: '项目' },
          ]}
        />
      </Space>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={6}><Card size="small"><Statistic title="预算" value={anys(summary.budget_amount)} /></Card></Col>
        <Col xs={24} md={6}><Card size="small"><Statistic title="承诺" value={anys(summary.commitment_amount)} /></Card></Col>
        <Col xs={24} md={6}><Card size="small"><Statistic title="实际" value={anys(summary.actual_amount)} /></Card></Col>
        <Col xs={24} md={6}><Card size="small"><Statistic title="实际/预算" value={pct(summary.actual_budget_ratio)} /></Card></Col>
      </Row>
      <Table
        style={{ marginTop: 12 }}
        size="small"
        rowKey={(r) => String(r.key)}
        loading={q.isLoading}
        dataSource={rows}
        pagination={{ pageSize: 10 }}
        columns={[
          { title: '名称', dataIndex: 'name' },
          { title: '预算', dataIndex: 'budget_amount', render: (v: unknown) => money(v) },
          { title: '承诺', dataIndex: 'commitment_amount', render: (v: unknown) => money(v) },
          { title: '实际', dataIndex: 'actual_amount', render: (v: unknown) => money(v) },
          { title: '预算-承诺', dataIndex: 'budget_vs_commitment', render: (v: unknown) => money(v) },
          { title: '预算-实际', dataIndex: 'budget_vs_actual', render: (v: unknown) => money(v) },
          { title: '承诺-实际', dataIndex: 'commitment_vs_actual', render: (v: unknown) => money(v) },
          { title: '承诺超预算', dataIndex: 'over_budget', render: (v: unknown) => (v ? <Tag color="red">是</Tag> : <Tag color="green">否</Tag>) },
        ]}
      />
    </div>
  )
}

function anys(v: unknown): string {
  return v === null || v === undefined ? '—' : fmt(v)
}

// --- 成本预警 ---------------------------------------------------------------

function AlertsTab({ id }: { id: string }) {
  const message = App.useApp().message
  const { hasPermission } = useAuth()
  const canManage = hasPermission('business.alert.manage')
  const qc = useQueryClient()
  const [selected, setSelected] = useState<string | null>(null)
  const [assignOpen, setAssignOpen] = useState(false)
  const [assignee, setAssignee] = useState('')
  const [note, setNote] = useState('')
  const q = useQuery({
    queryKey: ['business-alerts', id],
    queryFn: () => listBusinessAlerts(id),
    enabled: !!id,
    retry: false,
  })
  const detail = useQuery({
    queryKey: ['business-alert', id, selected],
    queryFn: () => getBusinessAlert(id, selected ?? ''),
    enabled: !!id && !!selected,
    retry: false,
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['business-alerts', id] })
  const evalMut = useMutation({
    mutationFn: () => evaluateBusinessAlerts(id),
    onSuccess: (res) => {
      message.success(`评估完成：新触发 ${String(res.triggered ?? 0)}，刷新 ${String(res.refreshed ?? 0)}`)
      refresh()
    },
    onError: (e) => message.error(isApiError(e) ? errorMessage(e) : '评估失败'),
  })
  const assignMut = useMutation({
    mutationFn: () => assignBusinessAlert(id, selected ?? '', { assignee_user_id: assignee, note: note || undefined }),
    onSuccess: () => {
      message.success('已指派')
      setAssignOpen(false)
      setNote('')
      refresh()
      qc.invalidateQueries({ queryKey: ['business-alert', id, selected] })
    },
    onError: (e) => message.error(isApiError(e) ? errorMessage(e) : '指派失败'),
  })
  const resolveMut = useMutation({
    mutationFn: (action: 'resolve' | 'close' | 'escalate' | 'reopen') =>
      resolveBusinessAlert(id, selected ?? '', { action, note: note || undefined }),
    onSuccess: () => {
      message.success('已处理')
      setNote('')
      refresh()
      qc.invalidateQueries({ queryKey: ['business-alert', id, selected] })
    },
    onError: (e) => message.error(isApiError(e) ? errorMessage(e) : '处理失败'),
  })

  if (q.error) return <ErrorState error={q.error} />
  const items = (q.data?.items ?? []) as Record<string, unknown>[]
  const detailData = (detail.data ?? {}) as Record<string, unknown>
  const events = (detailData.events ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Space style={{ marginBottom: 12 }}>
        {canManage ? (
          <Button type="primary" loading={evalMut.isPending} onClick={() => evalMut.mutate()}>
            立即评估
          </Button>
        ) : null}
      </Space>
      <Table
        size="small"
        rowKey="id"
        loading={q.isLoading}
        dataSource={items}
        pagination={{ pageSize: 10 }}
        onRow={(r) => ({ onClick: () => setSelected(String(r.id)) })}
        columns={[
          { title: '规则', dataIndex: 'rule_code' },
          {
            title: '严重度',
            dataIndex: 'severity',
            render: (v: unknown) => {
              const s = String(v)
              return <Tag color={s === 'high' ? 'red' : s === 'medium' ? 'orange' : 'blue'}>{s}</Tag>
            },
          },
          { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
          { title: '触发次数', dataIndex: 'trigger_count' },
          { title: '当前值', dataIndex: 'last_value', render: (v: unknown) => money(v) },
          { title: '阈值', dataIndex: 'threshold', render: (v: unknown) => money(v) },
          { title: '最近触发', dataIndex: 'last_triggered_at' },
          { title: '处理人', dataIndex: 'assignee_user_id', render: (v: unknown) => (v ? String(v).slice(0, 8) : '—') },
        ]}
      />
      {selected ? (
        <Card style={{ marginTop: 16 }} title={`预警详情 ${selected.slice(0, 8)}…`}>
          {detail.error ? <ErrorState error={detail.error} /> : (
            <>
              <Descriptions column={2} size="small">
                <Descriptions.Item label="规则">{String(detailData.rule_code ?? '')}</Descriptions.Item>
                <Descriptions.Item label="状态">{String(detailData.status ?? '')}</Descriptions.Item>
                <Descriptions.Item label="处理人">{String(detailData.assignee_user_id ?? '—')}</Descriptions.Item>
                <Descriptions.Item label="处理意见">{String(detailData.resolve_note ?? '—')}</Descriptions.Item>
              </Descriptions>
              {canManage ? (
                <Space style={{ marginTop: 12 }} wrap>
                  <Button onClick={() => setAssignOpen(true)}>指派</Button>
                  <Button type="primary" onClick={() => resolveMut.mutate('resolve')}>处理</Button>
                  <Button onClick={() => resolveMut.mutate('escalate')}>升级</Button>
                  <Button onClick={() => resolveMut.mutate('reopen')}>重新打开</Button>
                  <Button danger onClick={() => resolveMut.mutate('close')}>关闭</Button>
                  <Input placeholder="处理意见" value={note} onChange={(e) => setNote(e.target.value)} style={{ width: 220 }} />
                </Space>
              ) : null}
              <Table
                style={{ marginTop: 12 }}
                size="small"
                rowKey={(r) => String(r.id)}
                dataSource={events}
                pagination={{ pageSize: 10 }}
                columns={[
                  { title: '事件', dataIndex: 'event_type' },
                  { title: '变更前', dataIndex: 'from_status', render: (v: unknown) => String(v ?? '—') },
                  { title: '变更后', dataIndex: 'to_status' },
                  { title: '备注', dataIndex: 'note', render: (v: unknown) => String(v ?? '') },
                  { title: '时间', dataIndex: 'created_at' },
                ]}
              />
            </>
          )}
        </Card>
      ) : null}
      <Modal title="指派预警" open={assignOpen} onCancel={() => setAssignOpen(false)} onOk={() => assignMut.mutate()} confirmLoading={assignMut.isPending} okButtonProps={{ disabled: !assignee }}>
        <Space direction="vertical" style={{ width: '100%' }}>
          <Input placeholder="处理人用户 ID" value={assignee} onChange={(e) => setAssignee(e.target.value)} />
          <Input placeholder="备注" value={note} onChange={(e) => setNote(e.target.value)} />
        </Space>
      </Modal>
    </div>
  )
}

// --- 资金计划 ---------------------------------------------------------------

function CashPlanningTab({ id }: { id: string }) {
  const [groupBy, setGroupBy] = useState('none')
  const [asOf, setAsOf] = useState('')
  const params = { as_of: asOf || undefined, group_by: groupBy }
  const overview = useQuery({
    queryKey: ['cash-overview', id],
    queryFn: () => getCashPlanningOverview(id),
    enabled: !!id,
    retry: false,
  })
  const aging = useQuery({
    queryKey: ['cash-aging', id, groupBy, asOf],
    queryFn: () => getCashPlanningAging(id, params),
    enabled: !!id,
    retry: false,
  })
  const forecast = useQuery({
    queryKey: ['cash-forecast', id, asOf],
    queryFn: () => getCashPlanningForecast(id, { as_of: asOf || undefined }),
    enabled: !!id,
    retry: false,
  })
  const o = (overview.data ?? {}) as Record<string, unknown>
  const a = (aging.data ?? {}) as Record<string, unknown>
  const f = (forecast.data ?? {}) as Record<string, unknown>
  const buckets = (a.buckets ?? []) as Record<string, unknown>[]
  const horizons = (f.horizons ?? []) as Record<string, unknown>[]
  const byGroup = (a.by_group ?? []) as Record<string, unknown>[]
  return (
    <div>
      <Space style={{ marginBottom: 12 }} wrap>
        <Typography.Text>账龄截止日</Typography.Text>
        <Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} style={{ width: 160 }} />
        <Typography.Text>分组</Typography.Text>
        <Select
          value={groupBy}
          onChange={setGroupBy}
          style={{ width: 140 }}
          options={[
            { value: 'none', label: '不分组' },
            { value: 'partner', label: '往来方' },
            { value: 'cost_type', label: '成本类型' },
            { value: 'source_domain', label: '来源域' },
          ]}
        />
      </Space>
      {overview.error ? <ErrorState error={overview.error} /> : (
        <Row gutter={[16, 16]}>
          <Col xs={24} md={8}><Card size="small"><Statistic title="实际应付未付" value={fmt(o.actual_payable_unpaid)} /></Card></Col>
          <Col xs={24} md={8}><Card size="small"><Statistic title="已批准未支付" value={fmt(o.approved_unpaid_amount)} /></Card></Col>
          <Col xs={24} md={8}><Card size="small"><Statistic title="申请中" value={fmt(o.pending_application_amount)} /></Card></Col>
          <Col xs={24} md={8}><Card size="small"><Statistic title="逾期应付" value={fmt(o.overdue_payable_amount)} /></Card></Col>
          <Col xs={24} md={8}><Card size="small"><Statistic title="未履约承诺" value={fmt(o.open_commitment_amount)} /></Card></Col>
          <Col xs={24} md={8}><Card size="small"><Statistic title="已支付" value={fmt(o.paid_amount)} /></Card></Col>
        </Row>
      )}
      <Card style={{ marginTop: 16 }} title="应付账龄" size="small">
        {aging.error ? <ErrorState error={aging.error} /> : (
          <Table
            size="small"
            rowKey={(r) => String(r.label)}
            loading={aging.isLoading}
            dataSource={buckets}
            pagination={false}
            columns={[
              { title: '账龄区间', dataIndex: 'label' },
              { title: '金额', dataIndex: 'amount', render: (v: unknown) => money(v) },
            ]}
          />
        )}
        {groupBy !== 'none' && byGroup.length ? (
          <Table
            style={{ marginTop: 12 }}
            size="small"
            rowKey={(r) => String(r.key)}
            dataSource={byGroup}
            pagination={{ pageSize: 10 }}
            columns={[
              { title: '分组', dataIndex: 'name' },
              { title: '未付金额', dataIndex: 'amount', render: (v: unknown) => money(v) },
              { title: '逾期金额', dataIndex: 'overdue_amount', render: (v: unknown) => money(v) },
            ]}
          />
        ) : null}
      </Card>
      <Card style={{ marginTop: 16 }} title="资金需求预测（30/60/90 天，管理辅助，非确定付款承诺）" size="small">
        {forecast.error ? <ErrorState error={forecast.error} /> : (
          <Table
            size="small"
            rowKey={(r) => String(r.days)}
            loading={forecast.isLoading}
            dataSource={horizons}
            pagination={false}
            columns={[
              { title: '周期', dataIndex: 'days', render: (v: unknown) => `${String(v)} 天` },
              { title: '到期应付', dataIndex: 'due_now', render: (v: unknown) => money(v) },
              { title: '已批准未付', dataIndex: 'approved_unpaid', render: (v: unknown) => money(v) },
              { title: '预计付款', dataIndex: 'forecast', render: (v: unknown) => money(v) },
              { title: '合计资金需求', dataIndex: 'total', render: (v: unknown) => <strong>{money(v)}</strong> },
            ]}
          />
        )}
        {f.assumption ? <Alert style={{ marginTop: 12 }} type="info" message={`预测假设：${String(f.assumption)}`} /> : null}
        {f.data_completeness ? (
          <Descriptions style={{ marginTop: 12 }} column={3} size="small">
            {Object.entries(f.data_completeness as Record<string, unknown>).map(([k, v]) => (
              <Descriptions.Item key={k} label={k}>{v ? '是' : '否'}</Descriptions.Item>
            ))}
          </Descriptions>
        ) : null}
      </Card>
    </div>
  )
}

// --- WBS 成本 ---------------------------------------------------------------

function WbsCostsTab({ id }: { id: string }) {
  const [selected, setSelected] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ['wbs-costs', id],
    queryFn: () => getProjectWbsCosts(id),
    enabled: !!id,
    retry: false,
  })
  const detail = useQuery({
    queryKey: ['wbs-cost-detail', id, selected],
    queryFn: () => getProjectWbsCostDetail(id, selected ?? ''),
    enabled: !!id && !!selected,
    retry: false,
  })
  if (q.error) return <ErrorState error={q.error} />
  const d = (q.data ?? {}) as Record<string, unknown>
  const nodes = (d.nodes ?? []) as Record<string, unknown>[]
  const unallocated = (d.unallocated ?? []) as Record<string, unknown>[]
  const legacy = (d.legacy_manual ?? []) as Record<string, unknown>[]
  const dd = (detail.data ?? {}) as Record<string, unknown>
  return (
    <div>
      <Table
        size="small"
        rowKey={(r) => String(r.wbs_node_id)}
        loading={q.isLoading}
        dataSource={nodes}
        pagination={{ pageSize: 10 }}
        onRow={(r) => ({ onClick: () => setSelected(String(r.wbs_node_id)) })}
        columns={[
          { title: '编码', dataIndex: 'code' },
          { title: '名称', dataIndex: 'name', render: (v: unknown, r) => `${'  '.repeat(Math.max(0, Number(r.level ?? 1) - 1))}${String(v)}` },
          { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
          { title: '预算', dataIndex: 'budget_amount', render: (v: unknown) => money(v) },
          { title: '承诺', dataIndex: 'commitment_amount', render: (v: unknown) => money(v) },
          { title: '实际', dataIndex: 'actual_amount', render: (v: unknown) => money(v) },
          { title: '成本偏差', dataIndex: 'actual_variance', render: (v: unknown) => money(v) },
          { title: '消耗率', dataIndex: 'cost_consumption_rate', render: (v: unknown) => pct(v) },
          { title: '进度', dataIndex: 'planned_progress', render: () => <Tag>暂无可靠进度数据</Tag> },
        ]}
      />
      {unallocated.length ? (
        <Card style={{ marginTop: 12 }} title="未分配成本" size="small">
          <Table
            size="small"
            rowKey={(r) => String(r.code)}
            pagination={false}
            dataSource={unallocated}
            columns={[
              { title: '项目', dataIndex: 'name' },
              { title: '预算', dataIndex: 'budget_amount', render: (v: unknown) => money(v) },
              { title: '承诺', dataIndex: 'commitment_amount', render: (v: unknown) => money(v) },
              { title: '实际', dataIndex: 'actual_amount', render: (v: unknown) => money(v) },
            ]}
          />
        </Card>
      ) : null}
      {legacy.length ? (
        <Card style={{ marginTop: 12 }} title="未分配（历史手工成本）" size="small">
          <Table
            size="small"
            rowKey={(r) => String(r.code)}
            pagination={false}
            dataSource={legacy}
            columns={[
              { title: '项目', dataIndex: 'name' },
              { title: '实际', dataIndex: 'actual_amount', render: (v: unknown) => money(v) },
              { title: '说明', dataIndex: 'progress_note' },
            ]}
          />
        </Card>
      ) : null}
      {selected ? (
        <Card style={{ marginTop: 12 }} title="WBS 成本明细" size="small">
          {detail.error ? <ErrorState error={detail.error} /> : (
            <>
              <Descriptions column={3} size="small">
                <Descriptions.Item label="名称">{String((dd.node as Record<string, unknown> | undefined)?.name ?? '')}</Descriptions.Item>
                <Descriptions.Item label="预算">{money((dd.summary as Record<string, unknown> | undefined)?.budget_amount)}</Descriptions.Item>
                <Descriptions.Item label="实际">{money((dd.summary as Record<string, unknown> | undefined)?.actual_amount)}</Descriptions.Item>
              </Descriptions>
              <Table
                style={{ marginTop: 8 }}
                size="small"
                rowKey={(r) => String(r.id ?? r.entry_no ?? Math.random())}
                pagination={{ pageSize: 5 }}
                dataSource={(dd.cost_entries ?? []) as Record<string, unknown>[]}
                columns={[
                  { title: '成本单号', dataIndex: 'entry_no' },
                  { title: '来源', dataIndex: 'source_domain' },
                  { title: '金额', dataIndex: 'amount', render: (v: unknown) => money(v) },
                  { title: '时间', dataIndex: 'occurred_at' },
                ]}
              />
            </>
          )}
        </Card>
      ) : null}
    </div>
  )
}

// --- 变更影响 ---------------------------------------------------------------

function ChangeImpactsTab({ id }: { id: string }) {
  const [domain, setDomain] = useState('')
  const q = useQuery({
    queryKey: ['change-impacts', id, domain],
    queryFn: () => listChangeImpacts(id, { domain: domain || undefined }),
    enabled: !!id,
    retry: false,
  })
  const [selected, setSelected] = useState<{ domain: string; changeId: string } | null>(null)
  const detail = useQuery({
    queryKey: ['change-impact-detail', id, selected?.domain, selected?.changeId],
    queryFn: () => getChangeImpactDetail(id, selected?.domain ?? '', selected?.changeId ?? ''),
    enabled: !!id && !!selected,
    retry: false,
  })
  if (q.error) return <ErrorState error={q.error} />
  const body = (q.data ?? {}) as Record<string, unknown>
  const items = (body.items ?? []) as Record<string, unknown>[]
  const dd = (detail.data ?? {}) as Record<string, unknown>
  return (
    <div>
      <Space style={{ marginBottom: 12 }}>
        <Typography.Text>业务域</Typography.Text>
        <Select
          value={domain}
          onChange={setDomain}
          style={{ width: 160 }}
          options={[
            { value: '', label: '全部' },
            { value: 'contract', label: '合同变更' },
            { value: 'purchase_order', label: '采购订单变更' },
            { value: 'subcontract', label: '分包合同变更' },
            { value: 'labor_contract', label: '劳务合同变更' },
          ]}
        />
      </Space>
      <Table
        size="small"
        rowKey={(r) => `${String(r.domain)}-${String(r.change_id)}`}
        loading={q.isLoading}
        dataSource={items}
        pagination={{ pageSize: 10 }}
        onRow={(r) => ({ onClick: () => setSelected({ domain: String(r.domain), changeId: String(r.change_id) }) })}
        columns={[
          { title: '域', dataIndex: 'domain' },
          { title: '变更编号', dataIndex: 'change_no' },
          { title: '归属单据', dataIndex: 'parent_no' },
          { title: '变更金额', dataIndex: 'change_amount', render: (v: unknown) => money(v) },
          { title: '变更后金额', dataIndex: 'effective_amount', render: (v: unknown) => money(v) },
          { title: '状态', dataIndex: 'status', render: (v: unknown) => <Tag>{String(v)}</Tag> },
          { title: '生效时间', dataIndex: 'effective_at', render: (v: unknown) => String(v ?? '—') },
        ]}
      />
      {selected ? (
        <Card style={{ marginTop: 12 }} title="变更详情" size="small">
          {detail.error ? <ErrorState error={detail.error} /> : (
            <Descriptions column={2} size="small">
              <Descriptions.Item label="原因">{String(dd.reason ?? '')}</Descriptions.Item>
              <Descriptions.Item label="生效来源">{String(dd.effective_at_source ?? '')}</Descriptions.Item>
              <Descriptions.Item label="变更前快照">{JSON.stringify(dd.before_snapshot ?? {})}</Descriptions.Item>
              <Descriptions.Item label="变更后快照">{JSON.stringify(dd.after_snapshot ?? {})}</Descriptions.Item>
            </Descriptions>
          )}
        </Card>
      ) : null}
    </div>
  )
}

// --- 经营预测 ---------------------------------------------------------------

function ForecastTab({ id }: { id: string }) {
  const q = useQuery({
    queryKey: ['profit-forecast', id],
    queryFn: () => getProjectProfitForecast(id),
    enabled: !!id,
    retry: false,
  })
  if (q.error) return <ErrorState error={q.error} />
  if (q.isLoading) return <LoadingBlock />
  const d = (q.data ?? {}) as Record<string, unknown>
  const assumptions = Array.isArray(d.assumptions) ? (d.assumptions as unknown[]).map(String) : []
  return (
    <div>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}><Card><Statistic title="当前有效合同额" value={fmt(d.current_contract_amount)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="有效预算" value={fmt(d.budget_amount)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="承诺成本" value={fmt(d.commitment_amount)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="实际成本" value={fmt(d.actual_amount)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="未履约承诺" value={fmt(d.open_commitment_amount)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="预计完工成本 (EAC)" value={fmt(d.eac)} suffix={<Tag>{String(d.basis ?? 'commitment')}</Tag>} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="预计项目毛利" value={fmt(d.forecast_gross_margin)} /></Card></Col>
        <Col xs={24} md={8}><Card><Statistic title="预计毛利率" value={pct(d.forecast_gross_margin_rate)} /></Card></Col>
      </Row>
      {d.metric_note ? <Alert style={{ marginTop: 16 }} type="info" message={String(d.metric_note)} /> : null}
      {assumptions.length ? (
        <Card style={{ marginTop: 16 }} title="预测假设" size="small">
          <ul>{assumptions.map((x) => <li key={x}>{x}</li>)}</ul>
        </Card>
      ) : null}
      {d.data_completeness ? (
        <Card style={{ marginTop: 16 }} title="数据完整度" size="small">
          <Descriptions column={2} size="small">
            {Object.entries(d.data_completeness as Record<string, unknown>).map(([k, v]) => (
              <Descriptions.Item key={k} label={k}>{v ? '是' : '否'}</Descriptions.Item>
            ))}
          </Descriptions>
        </Card>
      ) : null}
    </div>
  )
}

export function ProjectBusinessWorkspace() {
  const { id = '' } = useParams()
  const { hasPermission } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const [quadrant, setQuadrant] = useState('budget')
  const canCost = hasPermission('cost.read')
  // F-4 fix: business endpoints are gated strictly by business.read (never cost.read)
  const canBusiness = hasPermission('business.read')
  const canAlerts = hasPermission('business.alert.read')
  const canCash = hasPermission('business.cashflow.read')
  const canPayables = hasPermission('payables.read')

  const tabParam = searchParams.get('tab') ?? 'overview'
  const activeTab = ALERT_TAB_KEYS.includes(tabParam) ? tabParam : 'overview'

  useEffect(() => {
    if (!searchParams.get('tab')) {
      // keep default tab without rewriting url
      return
    }
  }, [searchParams])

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

  if (!canCost && !canBusiness && !canAlerts && !canCash && !canPayables) {
    return <Result status="403" title="无权查看项目经营数据" />
  }

  const q = quadrants.data ?? {}
  const detailColumns = [
    { title: '编号', dataIndex: 'entry_no', render: (v: unknown, r: Record<string, unknown>) => String(r.cost_no ?? r.payment_no ?? r.source_domain ?? v ?? r.id ?? '') },
    { title: '名称/来源', dataIndex: 'name', render: (v: unknown, r: Record<string, unknown>) => String(v ?? r.source_domain ?? r.cost_name ?? r.source_id ?? '') },
    { title: '金额', dataIndex: 'amount', render: (v: unknown, r: Record<string, unknown>) => money(v ?? r.commitment_amount ?? r.net_amount ?? r.amount) },
    { title: '状态', dataIndex: 'status', render: (v: unknown) => (v ? <Tag>{String(v)}</Tag> : '-') },
  ]

  const businessTabItems = [
    ...(canBusiness
      ? [
          { key: 'overview', label: '经营总览', children: <OverviewTab id={id} /> },
          { key: 'variance', label: '成本偏差', children: <VarianceTab id={id} /> },
          { key: 'forecast', label: '经营预测', children: <ForecastTab id={id} /> },
          { key: 'wbs-costs', label: 'WBS 成本', children: <WbsCostsTab id={id} /> },
          { key: 'change-impacts', label: '变更影响', children: <ChangeImpactsTab id={id} /> },
        ]
      : []),
    ...(canAlerts ? [{ key: 'alerts', label: '成本预警', children: <AlertsTab id={id} /> }] : []),
    ...(canCash ? [{ key: 'cash-planning', label: '资金计划', children: <CashPlanningTab id={id} /> }] : []),
  ]

  return (
    <div>
      <Typography.Title level={4}>项目经营分析</Typography.Title>
      {canCost ? (
        quadrants.error ? (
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
        )
      ) : (
        <Alert
          type="info"
          message="当前账号无 cost.read 权限，四区成本卡片不可见；经营驾驶舱由 business.read 控制。"
        />
      )}
      {canBusiness && summary.data && Array.isArray(summary.data.risks) && (summary.data.risks as unknown[]).length > 0 ? (
        <Alert style={{ marginTop: 16 }} type="warning" message="经营风险提示" description={(summary.data.risks as { message?: string }[]).map((r) => r.message).join('；')} />
      ) : null}
      <Space style={{ marginTop: 16 }} wrap>
        <Link to={`/projects/${id}?tab=business`}>返回项目经营</Link>
      </Space>
      {businessTabItems.length ? (
        <Tabs
          style={{ marginTop: 16 }}
          activeKey={activeTab}
          onChange={(k) => {
            const next = new URLSearchParams(searchParams)
            if (k === 'overview') next.delete('tab')
            else next.set('tab', k)
            setSearchParams(next, { replace: true })
          }}
          items={businessTabItems}
        />
      ) : null}
      {canCost ? (
        <Card style={{ marginTop: 16 }} title="四区明细" size="small">
          <Tabs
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
        </Card>
      ) : null}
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
      {canBusiness && summary.data ? (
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
