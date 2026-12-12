import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Divider,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  type TableColumnsType,
} from 'antd'
import { PlusOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import { createRole, listPermissions, listRoles } from '../api/roles'
import type { Permission, Role } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { permissionLabel, permissionResource, roleLabel, roleScopeLabel } from '../utils/format'

interface RoleFormValues {
  code: string
  name: string
  scope: 'tenant' | 'project'
  permission_codes: string[]
}

const RESOURCE_LABELS: Record<string, string> = {
  user: '用户',
  tenant: '租户',
  membership: '租户成员',
  organization: '组织',
  project: '项目',
  project_member: '项目成员',
  role: '角色',
  permission: '权限',
  audit: '审计',
  document: '文档',
  file: '文件',
  invitation: '邀请',
  org: '组织',
}

function resourceLabel(resource: string): string {
  return RESOURCE_LABELS[resource] ?? resource
}

export function RolesPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const tenantId = tenant?.id ?? 'none'
  const [modalOpen, setModalOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<unknown>(null)
  const [selectedRole, setSelectedRole] = useState<Role | null>(null)
  const [form] = Form.useForm<RoleFormValues>()

  const rolesQuery = useQuery({
    queryKey: ['roles', tenantId],
    queryFn: () => listRoles(),
  })
  const canReadCatalog = hasPermission('permission.read')
  const permissionsQuery = useQuery({
    queryKey: ['permissions', tenantId],
    queryFn: listPermissions,
    enabled: canReadCatalog,
  })

  const permissionGroups = useMemo(() => {
    const groups = new Map<string, Permission[]>()
    for (const permission of permissionsQuery.data?.items ?? []) {
      const resource = permissionResource(permission.code)
      const bucket = groups.get(resource) ?? []
      bucket.push(permission)
      groups.set(resource, bucket)
    }
    return Array.from(groups.entries())
      .sort(([a], [b]) => resourceLabel(a).localeCompare(resourceLabel(b), 'zh-CN'))
      .map(([resource, permissions]) => ({
        resource,
        label: resourceLabel(resource),
        permissions: permissions.sort((a, b) => a.code.localeCompare(b.code)),
    }))
  }, [permissionsQuery.data])

  const openCreate = () => {
    setCreateError(null)
    form.resetFields()
    form.setFieldsValue({ scope: 'tenant', permission_codes: [] })
    setModalOpen(true)
  }

  const closeCreate = () => {
    setModalOpen(false)
    setCreateError(null)
  }

  const handleCreate = async (values: RoleFormValues) => {
    setCreating(true)
    setCreateError(null)
    try {
      await createRole({
        code: values.code.trim(),
        name: values.name.trim(),
        scope: values.scope,
        permission_codes: values.permission_codes,
      })
      message.success('角色已创建')
      closeCreate()
      await queryClient.invalidateQueries({ queryKey: ['roles', tenantId] })
    } catch (error) {
      setCreateError(error)
    } finally {
      setCreating(false)
    }
  }

  const columns: TableColumnsType<Role> = [
    {
      title: '角色名称',
      key: 'name',
      render: (_, record) => (
        <Space>
          <SafetyCertificateOutlined />
          <span>{roleLabel(record.code, record.name)}</span>
          {record.is_builtin ? <Tag color="gold">内置</Tag> : <Tag>自定义</Tag>}
        </Space>
      ),
    },
    {
      title: '角色代码',
      key: 'code',
      render: (_, record) => <Typography.Text code>{record.code}</Typography.Text>,
    },
    {
      title: '适用范围',
      dataIndex: 'scope',
      key: 'scope',
      width: 120,
      render: (scope: string) => <Tag color={scope === 'project' ? 'blue' : 'purple'}>{roleScopeLabel(scope)}</Tag>,
    },
    {
      title: '权限数',
      key: 'permission_count',
      width: 100,
      render: (_, record) => (
        <Typography.Text>{record.permissions.length || record.permission_ids.length}</Typography.Text>
      ),
    },
    {
      title: '操作',
      key: 'actions',
      width: 120,
      render: (_, record) => (
        <Button type="link" onClick={() => setSelectedRole(record)}>
          查看权限
        </Button>
      ),
    },
  ]

  const selectedPermissions = useMemo(() => {
    if (!selectedRole) return []
    const catalog = permissionsQuery.data?.items ?? []
    const byId = new Map(catalog.map((permission) => [permission.id, permission]))
    const byCode = new Map(catalog.map((permission) => [permission.code, permission]))
    if (selectedRole.permissions.length > 0) {
      return selectedRole.permissions.map(
        (permission) =>
          byCode.get(permission.code) ?? byId.get(permission.id) ?? permission,
      )
    }
    return selectedRole.permission_ids
      .map((id) => byId.get(id) ?? byCode.get(id))
      .filter((permission): permission is Permission => Boolean(permission))
  }, [selectedRole, permissionsQuery.data])

  const selectedGroups = useMemo(() => {
    const groups = new Map<string, Permission[]>()
    for (const permission of selectedPermissions) {
      const resource = permissionResource(permission.code)
      const bucket = groups.get(resource) ?? []
      bucket.push(permission)
      groups.set(resource, bucket)
    }
    return Array.from(groups.entries()).map(([resource, permissions]) => ({
      resource,
      label: resourceLabel(resource),
      permissions,
    }))
  }, [selectedPermissions])

  const canManageRoles = hasPermission('role.manage')
  const createDisabled =
    !canManageRoles ||
    !canReadCatalog ||
    permissionsQuery.isError ||
    permissionsQuery.isLoading
  const createDisabledReason = !canManageRoles
    ? '当前账号只有查看角色的权限，无法创建角色。'
    : !canReadCatalog
      ? '当前账号没有「查看权限目录」权限，无法选择权限。'
      : permissionsQuery.isLoading
        ? '正在加载权限目录…'
        : permissionsQuery.isError
          ? '权限目录加载失败，无法选择权限。请先重试加载。'
          : undefined

  return (
    <div className="page">
      <PageHeader
        title="角色与权限"
        description="租户角色用于租户管理，项目角色用于项目成员授权。权限由服务端强制校验。"
        extra={
          <Tooltip title={createDisabledReason}>
            <span>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                disabled={createDisabled}
                onClick={openCreate}
              >
                新建角色
              </Button>
            </span>
          </Tooltip>
        }
      />

      {rolesQuery.isError ? (
        <ErrorState
          error={rolesQuery.error}
          onRetry={() => void rolesQuery.refetch()}
          title="角色列表加载失败"
        />
      ) : null}
      {permissionsQuery.isError ? (
        <ErrorState
          error={permissionsQuery.error}
          onRetry={() => void permissionsQuery.refetch()}
          title="权限目录加载失败"
        />
      ) : null}

      <Card title="角色列表">
        {rolesQuery.isLoading ? (
          <LoadingBlock tip="正在加载角色…" />
        ) : (rolesQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState description="当前租户尚无角色">
            {!createDisabled ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate} style={{ marginTop: 16 }}>
                创建第一个角色
              </Button>
            ) : null}
          </EmptyState>
        ) : (
          <Table<Role>
            rowKey="id"
            columns={columns}
            dataSource={rolesQuery.data?.items ?? []}
            pagination={false}
            scroll={{ x: 640 }}
          />
        )}
      </Card>

      <Modal
        title="新建角色"
        open={modalOpen}
        onCancel={closeCreate}
        onOk={() => form.submit()}
        okText="创建角色"
        cancelText="取消"
        confirmLoading={creating}
        width={760}
        destroyOnClose
      >
        {createError ? (
          <Alert
            type="error"
            showIcon
            message="创建角色失败"
            description={errorMessage(createError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<RoleFormValues>
          form={form}
          layout="vertical"
          onFinish={(values) => void handleCreate(values)}
          preserve={false}
        >
          <Space size="large" style={{ display: 'flex' }} align="start">
            <Form.Item
              label="角色名称"
              name="name"
              rules={[
                { required: true, message: '请输入角色名称' },
                { max: 120, message: '角色名称不能超过 120 个字符' },
              ]}
              style={{ flex: 1 }}
            >
              <Input placeholder="例如：项目经理" />
            </Form.Item>
            <Form.Item
              label="角色代码"
              name="code"
              rules={[
                { required: true, message: '请输入角色代码' },
                { max: 64, message: '角色代码不能超过 64 个字符' },
                { pattern: /^[a-z][a-z0-9_.-]{1,63}$/, message: '小写字母开头，可含数字、下划线、点或连字符' },
              ]}
              style={{ flex: 1 }}
            >
              <Input placeholder="例如：project_manager" />
            </Form.Item>
            <Form.Item
              label="适用范围"
              name="scope"
              rules={[{ required: true, message: '请选择适用范围' }]}
              style={{ width: 170 }}
            >
              <Select
                options={[
                  { value: 'tenant', label: '租户角色' },
                  { value: 'project', label: '项目角色' },
                ]}
              />
            </Form.Item>
          </Space>
          <Form.Item
            label="权限"
            name="permission_codes"
            rules={[{ required: true, type: 'array', min: 1, message: '请至少选择一个权限' }]}
            extra="权限目录由后端提供；前端勾选仅为交互，最终以服务端校验为准。"
          >
            {permissionsQuery.isLoading ? (
              <LoadingBlock tip="正在加载权限目录…" />
            ) : permissionGroups.length === 0 ? (
              <Empty description="权限目录为空" />
            ) : (
              <div className="permission-groups">
                {permissionGroups.map((group) => (
                  <div key={group.resource} className="permission-group">
                    <Typography.Text strong>{group.label}</Typography.Text>
                    <Checkbox.Group className="permission-group__options">
                      {group.permissions.map((permission) => (
                        <Checkbox key={permission.code} value={permission.code}>
                          <span>{permissionLabel(permission.code, permission.name)}</span>
                          <Typography.Text type="secondary" className="permission-code">
                            {permission.code}
                          </Typography.Text>
                        </Checkbox>
                      ))}
                    </Checkbox.Group>
                  </div>
                ))}
              </div>
            )}
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={selectedRole ? `角色权限：${roleLabel(selectedRole.code, selectedRole.name)}` : '角色权限'}
        open={selectedRole !== null}
        onClose={() => setSelectedRole(null)}
        width={520}
      >
        {selectedGroups.length === 0 ? (
          <Empty description="该角色尚未分配权限" />
        ) : (
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            <Typography.Paragraph type="secondary">
              角色代码：<Typography.Text code>{selectedRole?.code}</Typography.Text>
              ，适用范围：{selectedRole ? roleScopeLabel(selectedRole.scope) : '—'}。
            </Typography.Paragraph>
            {selectedGroups.map((group) => (
              <div key={group.resource}>
                <Typography.Text strong>{group.label}</Typography.Text>
                <Divider style={{ margin: '8px 0' }} />
                <Space size={[4, 8]} wrap>
                  {group.permissions.map((permission) => (
                    <Tag key={permission.id} color="blue">
                      {permissionLabel(permission.code, permission.name)}
                      <Typography.Text type="secondary" style={{ marginLeft: 6, fontSize: 11 }}>
                        {permission.code}
                      </Typography.Text>
                    </Tag>
                  ))}
                </Space>
              </div>
            ))}
          </Space>
        )}
      </Drawer>
    </div>
  )
}
