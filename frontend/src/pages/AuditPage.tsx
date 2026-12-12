import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import { listAuditEvents } from '../api/audit'
import type { AuditEvent } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { formatDateTime } from '../utils/format'

interface AuditFilterValues {
  action?: string
  actor?: string
}

export function AuditPage() {
  const { tenant } = useAuth()
  const tenantId = tenant?.id ?? 'none'
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [filters, setFilters] = useState<AuditFilterValues>({})
  const [form] = Form.useForm<AuditFilterValues>()

  const auditQuery = useQuery({
    queryKey: ['audit', tenantId, page, pageSize, filters.action ?? '', filters.actor ?? ''],
    queryFn: () =>
      listAuditEvents({
        page,
        page_size: pageSize,
        action: filters.action,
        actor: filters.actor,
      }),
  })

  const hasFilters = Boolean(filters.action || filters.actor)
  const items = auditQuery.data?.items ?? []
  // The current backend audit endpoint exposes action/resource/result filters
  // but not an actor filter yet. Filtering by actor is therefore applied to the
  // loaded page, and the UI states this limitation explicitly.
  const actorTerm = filters.actor?.trim().toLowerCase() ?? ''
  const visibleItems = actorTerm
    ? items.filter((event) => {
        const haystack = [event.actor_user_id, event.actor?.full_name, event.actor?.email]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
        return haystack.includes(actorTerm)
      })
    : items

  const submitFilters = (values: AuditFilterValues) => {
    setFilters({ action: values.action?.trim(), actor: values.actor?.trim() })
    setPage(1)
  }

  const resetFilters = () => {
    form.resetFields()
    setFilters({})
    setPage(1)
  }

  const columns: TableColumnsType<AuditEvent> = [
    {
      title: '发生时间',
      dataIndex: 'occurred_at',
      key: 'occurred_at',
      width: 180,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: '操作人',
      key: 'actor',
      width: 200,
      render: (_, record) => (
        <div>
          <div>{record.actor?.full_name ?? record.actor_user_id ?? '系统'}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.actor?.email ?? (record.actor_user_id ? '用户 ID' : '—')}
          </Typography.Text>
        </div>
      ),
    },
    {
      title: '动作',
      dataIndex: 'action',
      key: 'action',
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '资源',
      key: 'resource',
      render: (_, record) => (
        <div>
          <div>{record.resource_type}</div>
          {record.resource_id ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {record.resource_id}
            </Typography.Text>
          ) : null}
        </div>
      ),
    },
    {
      title: '结果',
      dataIndex: 'result',
      key: 'result',
      width: 100,
      render: (value: string) =>
        value === 'success' ? <Tag color="green">成功</Tag> : <Tag color="red">{value}</Tag>,
    },
    {
      title: '请求编号',
      dataIndex: 'request_id',
      key: 'request_id',
      width: 180,
      render: (value: string | null) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {value ?? '—'}
        </Typography.Text>
      ),
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title="审计日志"
        description="审计事件由服务端追加写入，前端只读，不提供修改或删除操作。"
      />

      <Alert
        type="info"
        showIcon
        message="只读视图"
        description="审计日志不可在前端修改或删除；服务端同样拒绝更新与删除审计记录。"
        style={{ marginBottom: 16 }}
      />
      {actorTerm ? (
        <Alert
          type="warning"
          showIcon
          message="操作人筛选说明"
          description="当前服务端审计接口尚未提供操作人过滤参数；此条件仅对已加载的当前页结果生效。动作筛选由服务端执行。"
        />
      ) : null}

      <Card className="filter-card">
        <Form<AuditFilterValues> form={form} layout="inline" onFinish={submitFilters}>
          <Form.Item label="动作" name="action">
            <Input allowClear placeholder="例如 project.create" style={{ width: 220 }} />
          </Form.Item>
          <Form.Item label="操作人" name="actor" extra="按用户 UUID 或姓名/邮箱匹配当前页">
            <Input allowClear placeholder="用户 UUID / 姓名 / 邮箱" style={{ width: 240 }} />
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" htmlType="submit" icon={<SearchOutlined />}>
                查询
              </Button>
              {hasFilters ? (
                <Button icon={<ReloadOutlined />} onClick={resetFilters}>
                  重置筛选
                </Button>
              ) : null}
            </Space>
          </Form.Item>
        </Form>
      </Card>

      {auditQuery.isError ? (
        <ErrorState
          error={auditQuery.error}
          onRetry={() => void auditQuery.refetch()}
          title="审计日志加载失败"
        />
      ) : null}

      <Card>
        {auditQuery.isLoading ? (
          <LoadingBlock tip="正在加载审计日志…" />
        ) : visibleItems.length === 0 ? (
          <EmptyState
            description={
              actorTerm && items.length > 0
                ? '当前页没有匹配该操作人的审计事件'
                : hasFilters
                  ? '没有符合筛选条件的审计事件'
                  : '暂无审计事件'
            }
          />
        ) : (
          <Table<AuditEvent>
            rowKey={(record) => String(record.id)}
            columns={columns}
            dataSource={visibleItems}
            loading={auditQuery.isFetching}
            scroll={{ x: 900 }}
            expandable={{
              expandedRowRender: (record) => (
                <Typography.Paragraph
                  style={{ margin: 0, whiteSpace: 'pre-wrap', fontFamily: 'monospace', fontSize: 12 }}
                >
                  {JSON.stringify(
                    {
                      metadata: record.metadata,
                      source_ip: record.source_ip,
                      reason: record.reason,
                      occurred_at: record.occurred_at,
                    },
                    null,
                    2,
                  )}
                </Typography.Paragraph>
              ),
              rowExpandable: (record) =>
                Object.keys(record.metadata).length > 0 || Boolean(record.source_ip || record.reason),
            }}
            pagination={{
              current: auditQuery.data?.page ?? page,
              pageSize: auditQuery.data?.page_size ?? pageSize,
              total: auditQuery.data?.total ?? 0,
              showSizeChanger: true,
              pageSizeOptions: [10, 20, 50, 100],
              showTotal: (total) => `共 ${total} 条事件`,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage)
                setPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>
    </div>
  )
}
