import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import type { Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd'
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import { listTenantMemberships } from '../api/members'
import {
  addOrganizationMember,
  createOrganizationPosition,
  listOrganizationMembers,
  listOrganizationPositions,
  updateOrganizationMember,
} from '../api/organizations'
import { listOrganizations } from '../api/organizations'
import type {
  OrganizationMember,
  OrganizationPosition,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { formatDate } from '../utils/format'

interface MemberFormValues {
  user_id: string
  org_id: string
  position_id?: string
  employee_no?: string
  title?: string
  joined_at?: Dayjs
}
interface PositionFormValues {
  code: string
  name: string
  org_id: string
  description?: string
  sort_no?: number
}

function flattenOrgs(nodes: Array<{ id: string; name: string; children: unknown[] }>): Array<{ id: string; name: string }> {
  const out: Array<{ id: string; name: string }> = []
  const walk = (items: Array<{ id: string; name: string; children: unknown[] }>, depth: number) => {
    for (const node of items) {
      out.push({ id: node.id, name: `${'　'.repeat(depth)}${node.name}` })
      if (node.children && node.children.length > 0) {
        walk(node.children as Array<{ id: string; name: string; children: unknown[] }>, depth + 1)
      }
    }
  }
  walk(nodes, 0)
  return out
}

export function OrganizationMembersPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const tenantId = tenant?.id ?? 'none'

  const canManageMembers = hasPermission('organization.member.manage')
  const canManagePositions = hasPermission('organization.position.manage')
  const canReadTenantMembers = hasPermission('tenant.member.read')

  const [addMemberOpen, setAddMemberOpen] = useState(false)
  const [addingMember, setAddingMember] = useState(false)
  const [addMemberError, setAddMemberError] = useState<unknown>(null)
  const [addPositionOpen, setAddPositionOpen] = useState(false)
  const [addingPosition, setAddingPosition] = useState(false)
  const [addPositionError, setAddPositionError] = useState<unknown>(null)
  const [memberForm] = Form.useForm<MemberFormValues>()
  const [positionForm] = Form.useForm<PositionFormValues>()

  const membersQuery = useQuery({
    queryKey: ['org-members', tenantId],
    queryFn: () => listOrganizationMembers(),
  })
  const positionsQuery = useQuery({
    queryKey: ['org-positions', tenantId],
    queryFn: () => listOrganizationPositions(),
  })
  const orgsQuery = useQuery({
    queryKey: ['organizations', tenantId],
    queryFn: () => listOrganizations(),
  })
  const tenantMembersQuery = useQuery({
    queryKey: ['tenant-memberships', tenantId],
    queryFn: () => listTenantMemberships(tenant?.id ?? ''),
    enabled: Boolean(tenant?.id) && canReadTenantMembers,
  })

  const positions = useMemo(() => positionsQuery.data ?? [], [positionsQuery.data])
  const orgOptions = useMemo(
    () => flattenOrgs(orgsQuery.data ?? []).map((o) => ({ value: o.id, label: o.name })),
    [orgsQuery.data],
  )
  const memberUserIds = useMemo(
    () => new Set((membersQuery.data ?? []).map((m) => m.user_id)),
    [membersQuery.data],
  )
  const candidateUsers = useMemo(
    () =>
      (tenantMembersQuery.data?.items ?? [])
        .filter((m) => m.status === 'active' && m.user && !memberUserIds.has(m.user_id))
        .map((m) => ({
          value: m.user_id,
          label: m.user ? `${m.user.full_name}（${m.user.email}）` : m.user_id,
        })),
    [tenantMembersQuery.data, memberUserIds],
  )

  const invalidate = () => {
    void Promise.all([
      queryClient.invalidateQueries({ queryKey: ['org-members', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['org-positions', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['organizations', tenantId] }),
    ])
  }

  const addMemberMutation = useMutation({
    mutationFn: (input: { user_id: string; org_id: string; position_id?: string; employee_no?: string; title?: string; joined_at?: string | null }) =>
      addOrganizationMember(input),
    onSuccess: () => {
      message.success('企业成员已添加')
      setAddMemberOpen(false)
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '添加失败')),
  })

  const updateMemberMutation = useMutation({
    mutationFn: (args: { id: string; input: { org_id?: string | null; position_id?: string | null; title?: string | null; status?: string | null; left_at?: string | null } }) =>
      updateOrganizationMember(args.id, args.input),
    onSuccess: () => {
      message.success('成员已更新')
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })

  const createPositionMutation = useMutation({
    mutationFn: (input: { code: string; name: string; org_id: string; description?: string | null; sort_no?: number }) =>
      createOrganizationPosition(input),
    onSuccess: () => {
      message.success('岗位已创建')
      setAddPositionOpen(false)
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '创建失败')),
  })

  const handleAddMember = (values: MemberFormValues) => {
    setAddingMember(true)
    setAddMemberError(null)
    try {
      addMemberMutation.mutate({
        user_id: values.user_id,
        org_id: values.org_id,
        position_id: values.position_id || undefined,
        employee_no: values.employee_no?.trim() || undefined,
        title: values.title?.trim() || undefined,
        joined_at: values.joined_at?.format('YYYY-MM-DD') ?? null,
      })
    } catch (error) {
      setAddMemberError(error)
    } finally {
      setAddingMember(false)
    }
  }

  const handleAddPosition = (values: PositionFormValues) => {
    setAddingPosition(true)
    setAddPositionError(null)
    try {
      createPositionMutation.mutate({
        code: values.code.trim(),
        name: values.name.trim(),
        org_id: values.org_id,
        description: values.description?.trim() || null,
        sort_no: values.sort_no,
      })
    } catch (error) {
      setAddPositionError(error)
    } finally {
      setAddingPosition(false)
    }
  }

  const loading = membersQuery.isLoading || positionsQuery.isLoading
  const error = membersQuery.isError || positionsQuery.isError

  const memberColumns = [
    {
      title: '成员',
      key: 'user',
      render: (_: unknown, r: OrganizationMember) => (
        <div>
          <div>{r.full_name ?? r.user_id}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {r.email ?? '—'}
          </Typography.Text>
        </div>
      ),
    },
    {
      title: '所属组织',
      key: 'org',
      render: (_: unknown, r: OrganizationMember) => r.org_name ?? '—',
    },
    {
      title: '岗位',
      key: 'position',
      render: (_: unknown, r: OrganizationMember) => r.position_name ?? '—',
    },
    { title: '工号', dataIndex: 'employee_no', render: (v: string | null) => v ?? '—' },
    { title: '职位', dataIndex: 'title', render: (v: string | null) => v ?? '—' },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (v: string) =>
        v === 'active' ? (
          <Tag color="green">在职</Tag>
        ) : v === 'disabled' ? (
          <Tag color="orange">停用</Tag>
        ) : (
          <Tag color="default">离职</Tag>
        ),
    },
    { title: '入职', dataIndex: 'joined_at', width: 110, render: (v: string | null) => formatDate(v) },
    {
      title: '操作',
      key: 'actions',
      width: 200,
      render: (_: unknown, r: OrganizationMember) =>
        canManageMembers ? (
          <Space size={4}>
            <SetMemberStatus
              member={r}
              onSaved={invalidate}
            />
            {r.status === 'active' ? (
              <Popconfirm
                title="停用该成员"
                description="停用后权限立即撤销，可在后续重新启用。"
                okText="确认"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                onConfirm={() =>
                  updateMemberMutation.mutate({ id: r.id, input: { status: 'disabled' } })
                }
              >
                <Button size="small">停用</Button>
              </Popconfirm>
            ) : (
              <Button
                size="small"
                onClick={() => updateMemberMutation.mutate({ id: r.id, input: { status: 'active', left_at: null } })}
              >
                启用
              </Button>
            )}
          </Space>
        ) : (
          <Typography.Text type="secondary">无权限</Typography.Text>
        ),
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title="企业成员与岗位"
        description="企业成员、组织与岗位关联；离职或停用后权限及时回收。"
        extra={
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/organizations')}>
            返回组织架构
          </Button>
        }
      />

      {error ? (
        <ErrorState
          error={membersQuery.error ?? positionsQuery.error}
          onRetry={() => {
            void membersQuery.refetch()
            void positionsQuery.refetch()
          }}
          title="企业成员数据加载失败"
        />
      ) : null}

      <Card
        title="岗位列表"
        extra={
          canManagePositions ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddPositionOpen(true)}>
              新建岗位
            </Button>
          ) : null
        }
      >
        {loading ? (
          <LoadingBlock tip="正在加载岗位…" />
        ) : (
          <Table<OrganizationPosition>
            rowKey="id"
            size="small"
            dataSource={positions}
            pagination={false}
            locale={{ emptyText: <EmptyState description="暂无岗位" /> }}
            columns={[
              { title: '岗位名称', dataIndex: 'name' },
              { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
              { title: '描述', dataIndex: 'description', render: (v: string | null) => v ?? '—' },
              { title: '排序', dataIndex: 'sort_no', width: 80 },
              {
                title: '状态',
                dataIndex: 'status',
                width: 90,
                render: (v: string) => (v === 'active' ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
              },
            ]}
          />
        )}
      </Card>

      <Card
        title="企业成员"
        style={{ marginTop: 16 }}
        extra={
          canManageMembers ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddMemberOpen(true)}>
              添加成员
            </Button>
          ) : null
        }
      >
        {loading ? (
          <LoadingBlock tip="正在加载成员…" />
        ) : (
          <Table<OrganizationMember>
            rowKey="id"
            size="small"
            dataSource={membersQuery.data ?? []}
            pagination={{ pageSize: 20, showSizeChanger: true, pageSizeOptions: [10, 20, 50, 100] }}
            locale={{ emptyText: <EmptyState description="暂无企业成员" /> }}
            scroll={{ x: 900 }}
            columns={memberColumns}
          />
        )}
      </Card>

      <Modal
        title="添加企业成员"
        open={addMemberOpen}
        onCancel={() => setAddMemberOpen(false)}
        onOk={() => memberForm.submit()}
        okText="添加"
        cancelText="取消"
        confirmLoading={addingMember || addMemberMutation.isPending}
        destroyOnClose
      >
        {addMemberError ? (
          <Alert type="error" showIcon message="添加失败" description={errorMessage(addMemberError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<MemberFormValues>
          form={memberForm}
          layout="vertical"
          onFinish={handleAddMember}
          preserve={false}
        >
          <Form.Item
            label="租户成员"
            name="user_id"
            rules={[{ required: true, message: '请选择成员' }]}
            extra="仅租户内有效成员可加入企业组织。"
          >
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="选择成员"
              options={candidateUsers}
            />
          </Form.Item>
          <Form.Item
            label="所属组织"
            name="org_id"
            rules={[{ required: true, message: '请选择所属组织' }]}
          >
            <Select showSearch optionFilterProp="label" placeholder="选择部门/组织" options={orgOptions} />
          </Form.Item>
          <Form.Item label="岗位" name="position_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择岗位" options={positions.map((p) => ({ value: p.id, label: p.name }))} />
          </Form.Item>
          <Form.Item label="工号" name="employee_no">
            <Input placeholder="员工工号" />
          </Form.Item>
          <Form.Item label="职位" name="title">
            <Input placeholder="例如：弱电工程师" />
          </Form.Item>
          <Form.Item label="入职日期" name="joined_at">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="新建岗位"
        open={addPositionOpen}
        onCancel={() => setAddPositionOpen(false)}
        onOk={() => positionForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={addingPosition || createPositionMutation.isPending}
        destroyOnClose
      >
        {addPositionError ? (
          <Alert type="error" showIcon message="创建失败" description={errorMessage(addPositionError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<PositionFormValues>
          form={positionForm}
          layout="vertical"
          onFinish={handleAddPosition}
          preserve={false}
        >
          <Form.Item label="岗位名称" name="name" rules={[{ required: true, message: '请输入岗位名称' }]}>
            <Input placeholder="例如：安全员" />
          </Form.Item>
          <Form.Item
            label="岗位编号"
            name="code"
            rules={[
              { required: true, message: '请输入岗位编号' },
              { pattern: /^[A-Za-z0-9][A-Za-z0-9_.-]*$/, message: '需以字母或数字开头，仅含字母、数字、下划线、点或连字符' },
            ]}
          >
            <Input placeholder="例如：POS-SAFETY" />
          </Form.Item>
          <Form.Item label="所属组织" name="org_id" rules={[{ required: true, message: '请选择所属组织' }]}>
            <Select showSearch optionFilterProp="label" placeholder="选择部门/组织" options={orgOptions} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item label="排序" name="sort_no">
            <Input type="number" placeholder="0" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

function SetMemberStatus({ member, onSaved }: { member: OrganizationMember; onSaved: () => void }) {
  const { message } = App.useApp()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<{ org_id?: string; position_id?: string; title?: string; left_at?: Dayjs }>()
  const mutation = useMutation({
    mutationFn: (input: { org_id?: string | null; position_id?: string | null; title?: string | null; left_at?: string | null }) =>
      updateOrganizationMember(member.id, input),
    onSuccess: () => {
      message.success('成员信息已更新')
      setOpen(false)
      onSaved()
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })
  return (
    <>
      <Button
        size="small"
        type="text"
        onClick={() => {
          form.setFieldsValue({ title: member.title ?? undefined })
          setOpen(true)
        }}
      >
        编辑
      </Button>
      <Modal
        title="编辑企业成员"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        okText="保存"
        cancelText="取消"
        confirmLoading={mutation.isPending}
        destroyOnClose
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(values) =>
            mutation.mutate({
              title: values.title?.trim() || null,
              left_at: values.left_at?.format('YYYY-MM-DD') ?? null,
            })
          }
          preserve={false}
        >
          <Form.Item label="职位" name="title">
            <Input placeholder="职位名称" />
          </Form.Item>
          <Form.Item label="离职日期" name="left_at" extra="填写后成员状态会标记为离职并回收权限。">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
