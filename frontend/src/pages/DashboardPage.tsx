import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  List,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import {
  AppstoreOutlined,
  ArrowRightOutlined,
  ClockCircleOutlined,
  ExclamationCircleOutlined,
  ProjectOutlined,
} from '@ant-design/icons'
import { getWorkbenchSummary } from '../api/workbench'
import type { WorkbenchSummary } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { ErrorState, LoadingBlock } from '../components/States'
import { formatDate, projectStatus } from '../utils/format'

type RecentProject = WorkbenchSummary['recent_projects'][number]

const recentColumns: TableColumnsType<RecentProject> = [
  {
    title: '项目',
    key: 'name',
    render: (_, record) => (
      <Link to={`/projects/${record.id}`}>{record.name}</Link>
    ),
  },
  {
    title: '编号',
    dataIndex: 'code',
    key: 'code',
    width: 150,
    render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
  },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    width: 100,
    render: (value: string) => {
      const meta = projectStatus(value)
      return <Tag color={meta.color}>{meta.label}</Tag>
    },
  },
  {
    title: '更新时间',
    dataIndex: 'updated_at',
    key: 'updated_at',
    width: 130,
    render: (value: string | null) => formatDate(value),
  },
]

export function DashboardPage() {
  const { tenant, hasPermission } = useAuth()
  const tenantId = tenant?.id ?? 'none'
  const canRead = hasPermission('workbench.read')

  const summaryQuery = useQuery({
    queryKey: ['workbench', tenantId],
    queryFn: () => getWorkbenchSummary(),
    enabled: Boolean(tenant?.id) && canRead,
  })

  if (!canRead) {
    return (
      <div className="page">
        <PageHeader title={`${tenant?.name ?? '当前租户'} · 工作台`} />
        <Alert
          type="info"
          showIcon
          message="缺少工作台权限"
          description="当前账号没有「查看工作台统计」权限。菜单隐藏不影响服务端校验，请联系租户管理员分配角色。"
        />
      </div>
    )
  }

  if (summaryQuery.isLoading) {
    return (
      <div className="page">
        <PageHeader title={`${tenant?.name ?? '当前租户'} · 工作台`} />
        <Card>
          <LoadingBlock tip="正在加载工作台数据…" />
        </Card>
      </div>
    )
  }

  if (summaryQuery.isError) {
    return (
      <div className="page">
        <PageHeader title={`${tenant?.name ?? '当前租户'} · 工作台`} />
        <ErrorState
          error={summaryQuery.error}
          onRetry={() => void summaryQuery.refetch()}
          title="工作台统计加载失败"
        />
      </div>
    )
  }

  const data = summaryQuery.data
  const total = data?.total_projects ?? 0
  const empty = total === 0 && (data?.recent_projects.length ?? 0) === 0

  return (
    <div className="page">
      <PageHeader
        title={`${tenant?.name ?? '当前租户'} · 工作台`}
        description="项目与协同概况，数据来自实时数据库统计。"
      />

      {empty ? (
        <Card>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="当前租户还没有项目数据"
          >
            <Space direction="vertical" size="middle">
              <Typography.Text type="secondary">
                先完善组织架构，再创建项目并分配任务与问题，工作台会自动汇总统计。
              </Typography.Text>
              <Space wrap>
                {hasPermission('org.read') ? (
                  <Link to="/organizations">
                    <Button icon={<AppstoreOutlined />}>管理组织架构</Button>
                  </Link>
                ) : null}
                {hasPermission('project.create') ? (
                  <Link to="/projects">
                    <Button type="primary" icon={<ProjectOutlined />}>
                      创建项目
                    </Button>
                  </Link>
                ) : null}
              </Space>
            </Space>
          </Empty>
        </Card>
      ) : (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Card>
                <Statistic title="项目总数" value={total} prefix={<ProjectOutlined />} suffix="个" />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="进行中"
                  value={data?.active_projects ?? 0}
                  valueStyle={{ color: '#3f8600' }}
                  suffix="个"
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic title="已完成" value={data?.completed_projects ?? 0} suffix="个" />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="已计划"
                  value={data?.planned_projects ?? 0}
                  valueStyle={{ color: '#1677ff' }}
                  suffix="个"
                />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="逾期任务"
                  value={data?.overdue_tasks ?? 0}
                  prefix={<ClockCircleOutlined />}
                  valueStyle={{ color: (data?.overdue_tasks ?? 0) > 0 ? '#cf1322' : undefined }}
                  suffix="个"
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic title="我的待办任务" value={data?.my_open_tasks ?? 0} suffix="个" />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="待处理问题"
                  value={data?.pending_issues ?? 0}
                  prefix={<ExclamationCircleOutlined />}
                  valueStyle={{ color: (data?.pending_issues ?? 0) > 0 ? '#fa8c16' : undefined }}
                  suffix="个"
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic title="我的问题" value={data?.my_open_issues ?? 0} suffix="个" />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={14}>
              <Card
                title="最近项目动态"
                extra={
                  hasPermission('project.read') ? (
                    <Link to="/projects">
                      全部项目 <ArrowRightOutlined />
                    </Link>
                  ) : null
                }
              >
                <Table<RecentProject>
                  rowKey="id"
                  size="small"
                  columns={recentColumns}
                  dataSource={data?.recent_projects ?? []}
                  pagination={false}
                  locale={{ emptyText: '暂无项目' }}
                />
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card title="近期里程碑（30 天内）">
                {(data?.upcoming_milestone_list.length ?? 0) === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="30 天内没有里程碑" />
                ) : (
                  <List
                    size="small"
                    dataSource={data?.upcoming_milestone_list ?? []}
                    renderItem={(item) => (
                      <List.Item>
                        <Space direction="vertical" size={0}>
                          <Link to={`/projects/${item.project_id}`}>{item.name}</Link>
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            {item.project_name} · 目标 {formatDate(item.target_date)}
                          </Typography.Text>
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
              </Card>
            </Col>
          </Row>
        </>
      )}
    </div>
  )
}
