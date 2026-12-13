import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import type { Dayjs } from 'dayjs'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd'
import { PlusOutlined, ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import { createProject, listProjects } from '../api/projects'
import type { Project, ProjectCreateInput } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'
import { formatDate, projectStatus } from '../utils/format'

interface ProjectFormValues {
  name: string
  code: string
  project_no?: string
  project_type?: string
  engineering_category?: string
  construction_unit?: string
  design_unit?: string
  supervision_unit?: string
  general_contractor?: string
  address?: string
  contract_amount?: number
  range?: [Dayjs | null, Dayjs | null] | null
  description?: string
}

const STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'planned', label: '已计划' },
  { value: 'active', label: '进行中' },
  { value: 'suspended', label: '已暂停' },
  { value: 'completed', label: '已完成' },
  { value: 'archived', label: '已归档' },
  { value: 'cancelled', label: '已取消' },
]

export function ProjectsPage() {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [keyword, setKeyword] = useState('')
  const [status, setStatus] = useState<string | undefined>(undefined)
  const [searchInput, setSearchInput] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<unknown>(null)
  const [form] = Form.useForm<ProjectFormValues>()

  const tenantId = tenant?.id ?? 'none'
  const hasFilters = Boolean(keyword || status)

  const projectsQuery = useQuery({
    queryKey: ['projects', tenantId, page, pageSize, keyword, status ?? ''],
    queryFn: () =>
      listProjects({
        page,
        page_size: pageSize,
        q: keyword || undefined,
        status,
      }),
  })

  const openCreate = () => {
    setCreateError(null)
    form.resetFields()
    setModalOpen(true)
  }

  const closeCreate = () => {
    setModalOpen(false)
    setCreateError(null)
  }

  const handleCreate = async (values: ProjectFormValues) => {
    setCreating(true)
    setCreateError(null)
    try {
      const input: ProjectCreateInput = {
        name: values.name.trim(),
        code: values.code.trim(),
        project_no: values.project_no?.trim() || null,
        project_type: values.project_type?.trim() || null,
        engineering_category: values.engineering_category?.trim() || null,
        construction_unit: values.construction_unit?.trim() || null,
        design_unit: values.design_unit?.trim() || null,
        supervision_unit: values.supervision_unit?.trim() || null,
        general_contractor: values.general_contractor?.trim() || null,
        address: values.address?.trim() || null,
        contract_amount: values.contract_amount ?? null,
        planned_start_date: values.range?.[0]?.format('YYYY-MM-DD') ?? null,
        planned_end_date: values.range?.[1]?.format('YYYY-MM-DD') ?? null,
        description: values.description?.trim() || null,
      }
      const created = await createProject(input)
      message.success(`项目「${created.name}」已创建`)
      closeCreate()
      await queryClient.invalidateQueries({ queryKey: ['projects', tenantId] })
      if (created.id) {
        navigate(`/projects/${created.id}`)
      }
    } catch (error) {
      setCreateError(error)
    } finally {
      setCreating(false)
    }
  }

  const resetFilters = () => {
    setSearchInput('')
    setKeyword('')
    setStatus(undefined)
    setPage(1)
  }

  const columns: TableColumnsType<Project> = [
    {
      title: '项目编号',
      key: 'code',
      width: 150,
      render: (_, record) => <Typography.Text code>{record.project_no || record.code}</Typography.Text>,
    },
    {
      title: '项目名称',
      key: 'name',
      render: (_, record) => (
        <Link to={`/projects/${record.id}`} className="project-link">
          {record.name}
        </Link>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const statusMeta = projectStatus(value)
        return <Tag color={statusMeta.color}>{statusMeta.label}</Tag>
      },
    },
    {
      title: '计划开始',
      dataIndex: 'planned_start_date',
      key: 'planned_start_date',
      width: 120,
      render: (value: string | null, record) => formatDate(value ?? record.start_date),
    },
    {
      title: '计划结束',
      dataIndex: 'planned_end_date',
      key: 'planned_end_date',
      width: 120,
      render: (value: string | null, record) => formatDate(value ?? record.end_date),
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, record) => <Link to={`/projects/${record.id}`}>查看详情</Link>,
    },
  ]

  return (
    <div className="page">
      <PageHeader
        title="项目"
        description="项目列表由服务端按租户与项目成员范围过滤。"
        extra={
          hasPermission('project.create') ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新建项目
            </Button>
          ) : (
            <Typography.Text type="secondary">当前账号无创建项目权限</Typography.Text>
          )
        }
      />

      <Card className="filter-card">
        <Space wrap size="middle">
          <Input.Search
            allowClear
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            onSearch={(value) => {
              setKeyword(value.trim())
              setPage(1)
            }}
            placeholder="搜索项目名称或编号"
            enterButton={<SearchOutlined />}
            style={{ width: 320 }}
            aria-label="搜索项目"
          />
          <Select
            allowClear
            placeholder="全部状态"
            value={status}
            onChange={(value) => {
              setStatus(value)
              setPage(1)
            }}
            options={STATUS_OPTIONS}
            style={{ width: 150 }}
            aria-label="按状态筛选"
          />
          {hasFilters ? (
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置筛选
            </Button>
          ) : null}
        </Space>
      </Card>

      {projectsQuery.isError ? (
        <ErrorState
          error={projectsQuery.error}
          onRetry={() => void projectsQuery.refetch()}
          title="项目列表加载失败"
        />
      ) : null}

      <Card>
        {projectsQuery.isLoading ? (
          <LoadingBlock tip="正在加载项目…" />
        ) : (projectsQuery.data?.items.length ?? 0) === 0 ? (
          hasFilters ? (
            <EmptyState description="没有符合筛选条件的项目">
              <Button onClick={resetFilters} style={{ marginTop: 16 }}>
                清除筛选条件
              </Button>
            </EmptyState>
          ) : (
            <EmptyState description="暂无项目">
              {hasPermission('project.create') ? (
                <Button type="primary" icon={<PlusOutlined />} onClick={openCreate} style={{ marginTop: 16 }}>
                  创建第一个项目
                </Button>
              ) : (
                <Typography.Text type="secondary">
                  当前账号无创建项目权限，请联系租户管理员。
                </Typography.Text>
              )}
            </EmptyState>
          )
        ) : (
          <Table<Project>
            rowKey="id"
            columns={columns}
            dataSource={projectsQuery.data?.items ?? []}
            loading={projectsQuery.isFetching}
            scroll={{ x: 760 }}
            pagination={{
              current: projectsQuery.data?.page ?? page,
              pageSize: projectsQuery.data?.page_size ?? pageSize,
              total: projectsQuery.data?.total ?? 0,
              showSizeChanger: true,
              pageSizeOptions: [10, 20, 50, 100],
              showTotal: (total) => `共 ${total} 个项目`,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage)
                setPageSize(nextSize)
              },
            }}
          />
        )}
      </Card>

      <Modal
        title="新建项目"
        open={modalOpen}
        onCancel={closeCreate}
        onOk={() => form.submit()}
        okText="创建项目"
        cancelText="取消"
        confirmLoading={creating}
        width={640}
        destroyOnClose
      >
        {createError ? (
          <Alert
            type="error"
            showIcon
            message="创建项目失败"
            description={errorMessage(createError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<ProjectFormValues>
          form={form}
          layout="vertical"
          onFinish={(values) => void handleCreate(values)}
          preserve={false}
        >
          <Form.Item
            label="项目名称"
            name="name"
            rules={[
              { required: true, message: '请输入项目名称' },
              { max: 200, message: '项目名称不能超过 200 个字符' },
            ]}
          >
            <Input placeholder="例如：滨江综合体一期" autoFocus />
          </Form.Item>
          <Form.Item
            label="项目编号（code）"
            name="code"
            extra="租户内唯一。仅允许字母、数字、下划线、点或连字符，需以字母或数字开头。"
            rules={[
              { required: true, message: '请输入项目编号' },
              { max: 64, message: '项目编号不能超过 64 个字符' },
              {
                pattern: /^[A-Za-z0-9][A-Za-z0-9_.-]*$/,
                message: '需以字母或数字开头，仅含字母、数字、下划线、点或连字符',
              },
            ]}
          >
            <Input placeholder="例如：PRJ-2026-001" />
          </Form.Item>
          <Form.Item label="业务编号（project_no）" name="project_no">
            <Input placeholder="例如：XE-2026-001，业务口径项目编号，租户内唯一" />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="项目类型" name="project_type" style={{ flex: 1 }}>
              <Input placeholder="例如：弱电工程" />
            </Form.Item>
            <Form.Item label="工程类别" name="engineering_category" style={{ flex: 1 }}>
              <Input placeholder="例如：智能化集成" />
            </Form.Item>
          </Space>
          <Form.Item label="计划周期" name="range">
            <DatePicker.RangePicker style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="合同金额（元）" name="contract_amount">
            <InputNumber
              min={0}
              precision={2}
              style={{ width: '100%' }}
              placeholder="例如：1280000.00"
            />
          </Form.Item>
          <Form.Item label="项目地址" name="address">
            <Input placeholder="项目现场地址" />
          </Form.Item>
          <Form.Item label="建设单位" name="construction_unit">
            <Input placeholder="建设单位名称" />
          </Form.Item>
          <Form.Item label="设计单位" name="design_unit">
            <Input placeholder="设计单位名称" />
          </Form.Item>
          <Form.Item label="监理单位" name="supervision_unit">
            <Input placeholder="监理单位名称" />
          </Form.Item>
          <Form.Item label="总承包单位" name="general_contractor">
            <Input placeholder="总承包单位名称" />
          </Form.Item>
          <Form.Item label="项目描述" name="description">
            <Input.TextArea rows={3} placeholder="项目简介" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
