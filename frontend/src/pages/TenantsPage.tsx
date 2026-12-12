import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert,
  App,
  Button,
  Card,
  Form,
  Input,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { BankOutlined, PlusOutlined, SwapOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import { createTenant } from '../api/tenants'
import type { Membership, TenantCreateInput } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { roleLabel } from '../utils/format'
import { EmptyState } from '../components/States'

export function TenantsPage() {
  const { memberships, tenant, switchTenant, reload } = useAuth()
  const { message } = App.useApp()
  const navigate = useNavigate()
  const [form] = Form.useForm<TenantCreateInput>()
  const [modalOpen, setModalOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [switchingId, setSwitchingId] = useState<string | null>(null)
  const [createError, setCreateError] = useState<unknown>(null)

  const openCreate = () => {
    setCreateError(null)
    form.resetFields()
    setModalOpen(true)
  }

  const closeCreate = () => {
    setModalOpen(false)
    setCreateError(null)
  }

  const handleCreate = async (values: TenantCreateInput) => {
    setCreating(true)
    setCreateError(null)
    try {
      const created = await createTenant({ code: values.code.trim(), name: values.name.trim() })
      await reload()
      message.success(`租户「${created.name}」已创建`)
      closeCreate()
    } catch (error) {
      setCreateError(error)
    } finally {
      setCreating(false)
    }
  }

  const handleSwitch = async (target: Membership) => {
    if (target.tenant_id === tenant?.id) return
    setSwitchingId(target.tenant_id)
    try {
      await switchTenant(target.tenant_id)
      navigate('/dashboard')
    } catch (error) {
      if (isApiError(error) && error.isNotFound) {
        message.warning('后端尚未提供租户切换接口；当前仍使用原租户会话。')
      } else {
        message.error(errorMessage(error, '切换租户失败'))
      }
    } finally {
      setSwitchingId(null)
    }
  }

  const columns: TableColumnsType<Membership> = [
    {
      title: '租户名称',
      key: 'tenant',
      render: (_, record) => (
        <Space>
          <BankOutlined />
          <span>{record.tenant?.name ?? record.tenant_id}</span>
          {record.tenant_id === tenant?.id ? <Tag color="blue">当前</Tag> : null}
        </Space>
      ),
    },
    {
      title: '租户代码',
      key: 'code',
      render: (_, record) => <Typography.Text code>{record.tenant?.code ?? '—'}</Typography.Text>,
    },
    {
      title: '成员状态',
      dataIndex: 'status',
      key: 'status',
      render: (value: string) =>
        value === 'active' ? <Tag color="green">正常</Tag> : <Tag>{value || '未知'}</Tag>,
    },
    {
      title: '角色',
      key: 'roles',
      render: (_, record) =>
        record.roles.length > 0 ? (
          <Space size={[0, 4]} wrap>
            {record.roles.map((role) => (
              <Tag key={role.id || role.code}>{roleLabel(role.code, role.name)}</Tag>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: '操作',
      key: 'actions',
      width: 130,
      render: (_, record) =>
        record.tenant_id === tenant?.id ? (
          <Typography.Text type="secondary">正在使用</Typography.Text>
        ) : (
          <Button
            size="small"
            icon={<SwapOutlined />}
            loading={switchingId === record.tenant_id}
            onClick={() => void handleSwitch(record)}
          >
            切换到此租户
          </Button>
        ),
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title="我的租户"
        description="一个账号可加入多个租户。切换租户后，所有数据请求都会使用新的租户上下文。"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            创建租户
          </Button>
        }
      />
      <Card>
        {memberships.length === 0 ? (
          <EmptyState description="您尚未加入任何租户，请创建一个租户开始使用">
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate} style={{ marginTop: 16 }}>
              创建租户
            </Button>
          </EmptyState>
        ) : (
          <Table<Membership>
            rowKey={(record) => record.id || record.tenant_id}
            columns={columns}
            dataSource={memberships}
            pagination={false}
            scroll={{ x: 720 }}
          />
        )}
      </Card>

      <Modal
        title="创建租户"
        open={modalOpen}
        onCancel={closeCreate}
        onOk={() => form.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={creating}
        destroyOnClose
      >
        <Typography.Paragraph type="secondary">
          创建后，您将成为该租户的管理员。租户代码创建后用于系统标识，请谨慎填写。
        </Typography.Paragraph>
        {createError ? (
          <Alert
            type="error"
            showIcon
            message="创建租户失败"
            description={errorMessage(createError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<TenantCreateInput>
          form={form}
          layout="vertical"
          onFinish={(values) => void handleCreate(values)}
          preserve={false}
        >
          <Form.Item
            label="租户名称"
            name="name"
            rules={[
              { required: true, message: '请输入租户名称' },
              { max: 200, message: '租户名称不能超过 200 个字符' },
            ]}
          >
            <Input placeholder="例如：示例建设有限公司" autoFocus />
          </Form.Item>
          <Form.Item
            label="租户代码"
            name="code"
            extra="2-64 位小写字母、数字或连字符，全局唯一。"
            rules={[
              { required: true, message: '请输入租户代码' },
              {
                pattern: /^[a-z0-9][a-z0-9-]{1,63}$/,
                message: '需以字母或数字开头，仅含小写字母、数字或连字符',
              },
            ]}
          >
            <Input placeholder="例如：demo-construction" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
