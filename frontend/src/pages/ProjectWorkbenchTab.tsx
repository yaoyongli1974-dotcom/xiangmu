import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Col, Empty, Row, Space, Statistic, Table, Tag, Typography } from 'antd'
import { getProjectExecutionWorkbench } from '../api/workbench'
import type { UUID } from '../api/types'
import { ErrorState, LoadingBlock } from '../components/States'
import { formatDate, projectStatus, taskStatus } from '../utils/format'

/**
 * 项目执行工作台（v0.5.0）：全部数据来自服务端聚合接口
 * GET /workbench/projects/{id}/execution，前端不做本地推导。
 */
export function ProjectWorkbenchTab({ projectId }: { projectId: UUID }) {
  const query = useQuery({
    queryKey: ['project-execution-workbench', projectId],
    queryFn: () => getProjectExecutionWorkbench(projectId),
  })

  if (query.isLoading) return <LoadingBlock tip="正在加载项目执行工作台…" />
  if (query.isError || !query.data) {
    return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  }

  const d = query.data
  const pct = (n: number) => `${n.toFixed(1)}%`

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={[12, 12]}>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="WBS 节点" value={d.wbs.active_nodes} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>未挂接 WBS 任务 {d.wbs.tasks_without_wbs}</Typography.Text>
          </Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="任务完成率" value={pct(d.tasks.completion_rate)} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>{d.tasks.completed}/{d.tasks.total} · 逾期 {d.tasks.overdue}</Typography.Text>
          </Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="工程量完成率" value={pct(d.quantities.completion_rate)} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {d.quantities.completed_quantity} / {d.quantities.approved_quantity} · 共 {d.quantities.total} 项
            </Typography.Text>
          </Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="进度偏差" value={`${d.project.delay_days} 天`} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>按自然日 · 计划完成 {formatDate(d.project.planned_end)}</Typography.Text>
          </Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="施工记录" value={d.records.confirmed} suffix={`/ ${d.records.confirmed + d.records.pending}`} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>待确认 {d.records.pending}</Typography.Text>
          </Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card size="small">
            <Statistic title="质量待办" value={d.issues.awaiting_rectification + d.issues.awaiting_reinspection} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>待整改 {d.issues.awaiting_rectification} · 待复检 {d.issues.awaiting_reinspection}</Typography.Text>
          </Card>
        </Col>
      </Row>

      <Row gutter={[12, 12]}>
        <Col xs={24} md={12}>
          <Card size="small" title="我的待办 · 施工任务">
            {d.my_todos.open_tasks.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有待办任务" />
            ) : (
              <Table
                rowKey="id"
                size="small"
                pagination={false}
                dataSource={d.my_todos.open_tasks}
                columns={[
                  { title: '编码', dataIndex: 'code', width: 90 },
                  { title: '名称', dataIndex: 'name', ellipsis: true },
                  { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => { const m = taskStatus(v); return <Tag color={m.color}>{m.label}</Tag> } },
                  { title: '截止', dataIndex: 'due_date', width: 110, render: (v: string | null) => formatDate(v) },
                ]}
              />
            )}
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card size="small" title="我的待办 · 工程量确认">
            {d.my_todos.pending_quantity_entries.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有待确认工程量申报" />
            ) : (
              <Table
                rowKey="id"
                size="small"
                pagination={false}
                dataSource={d.my_todos.pending_quantity_entries}
                columns={[
                  { title: '单号', dataIndex: 'entry_no', width: 180 },
                  { title: '数量', dataIndex: 'quantity', width: 100 },
                  { title: '申报时间', dataIndex: 'submitted_at', render: (v: string) => formatDate(v) },
                ]}
              />
            )}
          </Card>
        </Col>
      </Row>

      <Card size="small" title="风险提示">
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          {d.risks.overdue_tasks.length > 0 ? (
            <Alert
              type="warning"
              showIcon
              message={`逾期任务 ${d.risks.overdue_tasks.length} 项`}
              description={
                <Space direction="vertical" size={2}>
                  {d.risks.overdue_tasks.map((t) => (
                    <Typography.Text key={t.id} style={{ fontSize: 12 }}>
                      {t.code} {t.name}（截止 {formatDate(t.due_date)}）
                    </Typography.Text>
                  ))}
                </Space>
              }
            />
          ) : null}
          {d.risks.overdue_issues > 0 ? (
            <Alert type="error" showIcon message={`质量问题逾期 ${d.risks.overdue_issues} 项`} />
          ) : null}
          {d.risks.planned_over_approved ? (
            <Alert type="warning" showIcon message="工程量计划总量超过批准总量（存在未批准的工程量或数据异常）" />
          ) : null}
          {!d.risks.overdue_tasks.length && !d.risks.overdue_issues && !d.risks.planned_over_approved ? (
            <Alert type="success" showIcon message="暂无风险提示" />
          ) : null}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            项目 {d.project.name} · 状态 {projectStatus(d.project.status).label} · 实际开始 {formatDate(d.project.actual_start)} · 实际完成 {formatDate(d.project.actual_end)}
          </Typography.Text>
        </Space>
      </Card>
    </Space>
  )
}
