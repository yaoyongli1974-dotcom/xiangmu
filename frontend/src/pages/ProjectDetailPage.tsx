import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert,
  App,
  Button,
  Card,
  Descriptions,
  Form,
  Modal,
  Popconfirm,
  Result,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  type TableColumnsType,
} from 'antd'
import { ArrowLeftOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  addProjectMember,
  getProject,
  listProjectMembers,
  removeProjectMember,
} from '../api/projects'
import { listTenantMemberships } from '../api/members'
import { listRoles } from '../api/roles'
import type { Project, ProjectMember, Role } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { ErrorState, LoadingBlock } from '../components/States'
import { formatDate, formatDateTime, projectStatus, roleLabel, roleScopeLabel } from '../utils/format'

interface AddMemberValues {
  user_id: string
  role_codes: string[]
}

function ProjectOverview({ project }: { project: Project }) {
  const statusMeta = projectStatus(project.status)
  return (
    <Card>
      <Descriptions
        bordered
        column={{ xs: 1, sm: 1, md: 2 }}
        items={[
          { key: 'code', label: '项目编号', children: <Typography.Text code>{project.code}</Typography.Text> },
          { key: 'status', label: '状态', children: <Tag color={statusMeta.color}>{statusMeta.label}</Tag> },
          { key: 'name', label: '项目名称', children: project.name, span: 2 },
          { key: 'start', label: '开始日期', children: formatDate(project.start_date) },
          { key: 'end', label: '结束日期', children: formatDate(project.end_date) },
          { key: 'created', label: '创建时间', children: formatDateTime(project.created_at) },
          { key: 'id', label: '技术 ID', children: <Typography.Text copyable>{project.id}</Typography.Text> },
        ]}
      />
    </Card>
  )
}

export function ProjectDetailPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { id = '' } = useParams<{ id: string }>()
  const tenantId = tenant?.id ?? 'none'
  const [activeTab, setActiveTab] = useState('overview')
  const [addOpen, setAddOpen] = useState(false)
  const [adding, setAdding] = useState(false)
  const [addError, setAddError] = useState<unknown>(null)
  const [form] = Form.useForm<AddMemberValues>()

  const projectQuery = useQuery({
    queryKey: ['project', tenantId, id],
    queryFn: () => getProject(id),
    enabled: Boolean(id),
  })
  const membersQuery = useQuery({
    queryKey: ['project-members', tenantId, id],
    queryFn: () => listProjectMembers(id),
    enabled: Boolean(id),
  })
  const canReadRoles = hasPermission('role.read')
  const canReadTenantMembers = hasPermission('tenant.member.read')
  const canManageMembers = hasPermission('project.member.manage')

  const rolesQuery = useQuery({
    queryKey: ['roles', tenantId],
    queryFn: () => listRoles(),
    enabled: canReadRoles,
  })
  const tenantMembersQuery = useQuery({
    queryKey: ['tenant-memberships', tenantId],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id) && canReadTenantMembers,
  })

  const projectRoles = useMemo(
    () => (rolesQuery.data?.items ?? []).filter((role) => role.scope === 'project'),
    [rolesQuery.data],
  )
  const members = useMemo(() => membersQuery.data?.items ?? [], [membersQuery.data])
  const memberUserIds = useMemo(() => new Set(members.map((member) => member.user_id)), [members])
  const candidateUsers = useMemo(
    () =>
      (tenantMembersQuery.data?.items ?? []).filter(
        (membership) => membership.user && membership.status === 'active' && !memberUserIds.has(membership.user_id),
      ),
    [tenantMembersQuery.data, memberUserIds],
  )

  const removeMutation = useMutation({
    mutationFn: (userId: string) => removeProjectMember(id, userId),
    onSuccess: async () => {
      message.success('成员已移出项目')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['project-members', tenantId, id] }),
        queryClient.invalidateQueries({ queryKey: ['project', tenantId, id] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ])
    },
    onError: (error) => message.error(errorMessage(error, '移除成员失败')),
  })

  const openAdd = () => {
    setAddError(null)
    form.resetFields()
    setAddOpen(true)
  }

  const closeAdd = () => {
    setAddOpen(false)
    setAddError(null)
  }

  const handleAdd = async (values: AddMemberValues) => {
    setAdding(true)
    setAddError(null)
    try {
      await addProjectMember(id, { user_id: values.user_id, role_codes: values.role_codes })
      message.success('成员已添加到项目')
      closeAdd()
      await queryClient.invalidateQueries({ queryKey: ['project-members', tenantId, id] })
    } catch (error) {
      setAddError(error)
    } finally {
      setAdding(false)
    }
  }

  if (projectQuery.isLoading) {
    return (
      <div className="page">
        <LoadingBlock tip="正在加载项目详情…" />
      </div>
    )
  }

  if (projectQuery.isError) {
    if (isApiError(projectQuery.error) && projectQuery.error.isNotFound) {
      return (
        <Result
          status="404"
          title="项目不存在"
          subTitle="项目可能已被删除，或您没有访问该项目的权限。"
          extra={
            <Button type="primary" onClick={() => navigate('/projects')}>
              返回项目列表
            </Button>
          }
        />
      )
    }
    return (
      <div className="page">
        <ErrorState
          error={projectQuery.error}
          onRetry={() => void projectQuery.refetch()}
          title="项目详情加载失败"
        />
      </div>
    )
  }

  const project = projectQuery.data
  if (!project) {
    return (
      <Result
        status="404"
        title="项目不存在"
        extra={
          <Button type="primary" onClick={() => navigate('/projects')}>
            返回项目列表
          </Button>
        }
      />
    )
  }

  const memberColumns: TableColumnsType<ProjectMember> = [
    {
      title: '成员',
      key: 'user',
      render: (_, record) => (
        <div>
          <div>{record.user?.full_name ?? record.user_id}</div>
          <Typography.Text type="secondary">{record.user?.email ?? '—'}</Typography.Text>
        </div>
      ),
    },
    {
      title: '项目角色',
      key: 'roles',
      render: (_, record) =>
        record.roles.length > 0 ? (
          <Space size={[0, 4]} wrap>
            {record.roles.map((role) => (
              <Tag key={role.id || role.code}>
                {roleLabel(
                  role.code,
                  projectRoles.find((candidate) => candidate.code === role.code)?.name,
                )}
              </Tag>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">未分配</Typography.Text>
        ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) =>
        value === 'active' ? <Tag color="green">正常</Tag> : <Tag>{value}</Tag>,
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, record) =>
        canManageMembers ? (
          <Popconfirm
            title="移出项目成员"
            description="该成员将失去此项目的访问权限，历史记录仍由服务端保留。"
            okText="确认移出"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => removeMutation.mutate(record.user_id)}
          >
            <Button
              size="small"
              danger
              type="text"
              icon={<DeleteOutlined />}
              loading={removeMutation.isPending && removeMutation.variables === record.user_id}
              aria-label={`移出成员 ${record.user?.full_name ?? record.user_id}`}
            >
              移出
            </Button>
          </Popconfirm>
        ) : (
          <Typography.Text type="secondary">无操作权限</Typography.Text>
        ),
    },
  ]

  const roleLoadError =
    membersQuery.isError
      ? '项目成员加载失败，暂时无法添加成员。'
      : rolesQuery.isError || tenantMembersQuery.isError
        ? '项目角色或租户成员加载失败，暂时无法添加成员。'
        : null
  const addDisabledReason =
    !canManageMembers
      ? '当前账号没有「管理项目成员」权限。'
      : !canReadRoles || !canReadTenantMembers
        ? '当前账号缺少查看项目角色或租户成员的权限，无法选择成员。'
        : rolesQuery.isLoading || tenantMembersQuery.isLoading || membersQuery.isLoading
          ? '正在加载可添加的成员与项目角色…'
          : roleLoadError ??
            (projectRoles.length === 0
              ? '尚未创建项目范围角色，请先在「角色与权限」中创建 scope 为 project 的角色。'
              : candidateUsers.length === 0
                ? '没有可添加的租户成员，可能所有有效成员都已在项目中。'
                : null)

  const tabs = [
    {
      key: 'overview',
      label: '概览',
      children: <ProjectOverview project={project} />,
    },
    {
      key: 'members',
      label: `成员${membersQuery.data ? `（${membersQuery.data.total}）` : ''}`,
      children: (
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          {membersQuery.isError ? (
            <ErrorState
              error={membersQuery.error}
              onRetry={() => void membersQuery.refetch()}
              title="项目成员加载失败"
            />
          ) : null}
          {roleLoadError ? <Alert type="warning" showIcon message={roleLoadError} /> : null}
          <div className="toolbar">
            <Typography.Text type="secondary">
              项目成员与项目角色由服务端校验，仅租户成员可加入项目。
            </Typography.Text>
            <Tooltip title={addDisabledReason}>
              <span>
                <Button
                  type="primary"
                  icon={<PlusOutlined />}
                  disabled={Boolean(addDisabledReason) || membersQuery.isLoading}
                  onClick={openAdd}
                >
                  添加成员
                </Button>
              </span>
            </Tooltip>
          </div>
          <Table<ProjectMember>
            rowKey="id"
            columns={memberColumns}
            dataSource={members}
            loading={membersQuery.isLoading}
            pagination={false}
            scroll={{ x: 640 }}
          />
        </Space>
      ),
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title={project.name}
        description={`项目编号 ${project.code}`}
        extra={
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/projects')}>
            返回列表
          </Button>
        }
      />
      <Tabs activeKey={activeTab} onChange={setActiveTab} items={tabs} />

      <Modal
        title="添加项目成员"
        open={addOpen}
        onCancel={closeAdd}
        onOk={() => form.submit()}
        okText="添加"
        cancelText="取消"
        confirmLoading={adding}
        destroyOnClose
      >
        {addError ? (
          <Alert
            type="error"
            showIcon
            message="添加成员失败"
            description={errorMessage(addError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        {projectRoles.length === 0 ? (
          <Alert
            type="info"
            showIcon
            message="暂无可选项目角色"
            description="请先在角色与权限页面创建 scope 为 project 的角色，再添加项目成员。"
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<AddMemberValues>
          form={form}
          layout="vertical"
          onFinish={(values) => void handleAdd(values)}
          preserve={false}
        >
          <Form.Item label="租户成员" name="user_id" rules={[{ required: true, message: '请选择成员' }]}>
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="选择要加入项目的成员"
              options={candidateUsers.map((membership) => ({
                value: membership.user_id,
                label: membership.user
                  ? `${membership.user.full_name}（${membership.user.email}）`
                  : membership.user_id,
              }))}
            />
          </Form.Item>
          <Form.Item
            label="项目角色"
            name="role_codes"
            rules={[{ required: true, message: '请至少选择一个项目角色' }]}
            extra="角色决定该成员在项目内的权限；提交的是角色代码。"
          >
            <Select
              mode="multiple"
              placeholder="选择项目角色"
              options={projectRoles.map((role: Role) => ({
                value: role.code,
                label: `${role.name}（${roleScopeLabel(role.scope)}）`,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {projectQuery.isFetching ? (
        <Typography.Text type="secondary" className="sr-only" role="status">
          正在刷新项目详情
        </Typography.Text>
      ) : null}
    </div>
  )
}
