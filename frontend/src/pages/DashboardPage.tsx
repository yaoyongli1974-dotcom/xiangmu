import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Alert, Button, Card, Col, Empty, Row, Space, Statistic, Typography } from 'antd'
import {
  AppstoreOutlined,
  ArrowRightOutlined,
  ProjectOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import { listProjects } from '../api/projects'
import { listTenantMemberships } from '../api/members'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { ErrorState, LoadingBlock } from '../components/States'

export function DashboardPage() {
  const { tenant, hasPermission } = useAuth()
  const tenantId = tenant?.id ?? 'none'

  const canReadMembers = hasPermission('tenant.member.read')

  const projectsQuery = useQuery({
    queryKey: ['dashboard', 'projects', tenantId],
    queryFn: () => listProjects({ page: 1, page_size: 1 }),
  })
  const membersQuery = useQuery({
    queryKey: ['dashboard', 'members', tenantId],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id) && canReadMembers,
  })

  const loading = projectsQuery.isLoading || (canReadMembers && membersQuery.isLoading)
  const projectCount = projectsQuery.data?.total ?? 0
  const memberCount = canReadMembers ? (membersQuery.data?.total ?? 0) : null
  const bothEmpty =
    !loading &&
    !projectsQuery.isError &&
    projectCount === 0 &&
    (memberCount === null || memberCount === 0)
  const errors = [
    projectsQuery.isError ? { key: 'projects', error: projectsQuery.error, retry: projectsQuery.refetch } : null,
    membersQuery.isError ? { key: 'members', error: membersQuery.error, retry: membersQuery.refetch } : null,
  ].filter((item): item is NonNullable<typeof item> => item !== null)

  return (
    <div className="page">
      <PageHeader
        title={`${tenant?.name ?? '当前租户'} · 工作台`}
        description="租户内的项目与成员概况，数据来自实时接口。"
      />

      {errors.map((item) => (
        <ErrorState
          key={item.key}
          error={item.error}
          onRetry={() => void item.retry()}
          title={item.key === 'projects' ? '项目统计加载失败' : '成员统计加载失败'}
        />
      ))}

      {loading ? (
        <Card>
          <LoadingBlock tip="正在加载工作台数据…" />
        </Card>
      ) : bothEmpty ? (
        <Card>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="当前租户还没有项目和成员数据"
          >
            <Space direction="vertical" size="middle">
              <Typography.Text type="secondary">
                先完善组织架构，再创建项目并邀请成员，工作台会自动展示统计。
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
            <Col xs={24} md={12}>
              <Card>
                <Statistic
                  title="项目总数"
                  value={projectCount}
                  prefix={<ProjectOutlined />}
                  suffix="个"
                />
                <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
                  {projectCount === 0
                    ? '当前租户尚未创建项目。'
                    : '按当前租户及您的项目成员范围统计。'}
                </Typography.Paragraph>
                {hasPermission('project.read') ? (
                  <Link to="/projects" className="card-link">
                    查看项目 <ArrowRightOutlined />
                  </Link>
                ) : null}
              </Card>
            </Col>
            <Col xs={24} md={12}>
              <Card>
                <Statistic
                  title="租户成员"
                  value={memberCount ?? '—'}
                  prefix={<TeamOutlined />}
                  suffix={memberCount === null ? undefined : '人'}
                />
                <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
                  {memberCount === null
                    ? '当前账号没有「查看租户成员」权限，无法展示成员数量。'
                    : memberCount === 0
                      ? '当前租户尚无成员记录。'
                      : '包含所有状态的租户成员。'}
                </Typography.Paragraph>
              </Card>
            </Col>
          </Row>

          <Card style={{ marginTop: 16 }}>
            <Space direction="vertical" size="small">
              <Typography.Title level={5} style={{ margin: 0 }}>
                开始工作
              </Typography.Title>
              <Space wrap>
                {hasPermission('project.read') ? (
                  <Link to="/projects">
                    <Button icon={<ProjectOutlined />}>项目列表</Button>
                  </Link>
                ) : null}
                {hasPermission('org.read') ? (
                  <Link to="/organizations">
                    <Button icon={<AppstoreOutlined />}>组织架构</Button>
                  </Link>
                ) : null}
                {hasPermission('audit.read') ? (
                  <Link to="/settings/audit">
                    <Button>查看审计日志</Button>
                  </Link>
                ) : null}
              </Space>
              {!hasPermission('project.read') && !hasPermission('org.read') ? (
                <Alert
                  type="info"
                  showIcon
                  message="当前账号的菜单权限较少"
                  description="若需要访问项目或组织功能，请联系租户管理员分配角色。菜单隐藏仅为界面展示，服务端始终会校验权限。"
                />
              ) : null}
            </Space>
          </Card>
        </>
      )}
    </div>
  )
}
