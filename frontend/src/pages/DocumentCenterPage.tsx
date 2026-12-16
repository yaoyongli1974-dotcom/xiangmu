import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  Upload,
} from 'antd'
import type { UploadFile } from 'antd'
import type { TableColumnsType } from 'antd'
import { DeleteOutlined, DownloadOutlined, UploadOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import {
  deleteDocument,
  documentErrorMessage,
  downloadDocument,
  isFileInUseError,
  listDocuments,
  uploadDocument,
  type FileObjectOut,
} from '../api/documents'
import { listProjects } from '../api/projects'
import type { Project, UUID } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { ErrorState } from '../components/States'
import { formatDateTime } from '../utils/format'

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  active: { label: '正常', color: 'green' },
  pending: { label: '上传中', color: 'gold' },
  deleting: { label: '回收中', color: 'orange' },
  deleted: { label: '已删除', color: 'default' },
  failed: { label: '异常', color: 'red' },
  orphaned: { label: '孤立', color: 'red' },
}

function statusTag(status?: string) {
  const info = STATUS_LABELS[status ?? 'active'] ?? { label: status ?? '未知', color: 'default' }
  return <Tag color={info.color}>{info.label}</Tag>
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

type Scope = 'all' | 'public' | 'project'

export function DocumentCenterPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [scope, setScope] = useState<Scope>('all')
  const [projectId, setProjectId] = useState<UUID | undefined>(undefined)
  const [search, setSearch] = useState('')
  const [fileList, setFileList] = useState<UploadFile[]>([])
  const [deletingId, setDeletingId] = useState<UUID | null>(null)

  const projectsQuery = useQuery({
    queryKey: ['projects', 'document-center'],
    queryFn: () => listProjects({ page: 1, page_size: 100 }),
  })
  const projects: Project[] = projectsQuery.data?.items ?? []

  // Changing the project reloads a fresh, server-authorised page; the query
  // key includes projectId so cached files of a previous project are never shown.
  const effectiveProjectId = scope === 'project' ? projectId : undefined
  const documentsQuery = useQuery({
    queryKey: ['documents', 'list', scope, effectiveProjectId ?? 'none', search],
    queryFn: () => listDocuments({ projectId: effectiveProjectId, page: 1, page_size: 100 }),
  })

  const items = useMemo(() => {
    const raw = documentsQuery.data?.items ?? []
    if (scope === 'public') {
      return raw.filter((item) => item.project_id === null)
    }
    if (scope === 'project') {
      return raw.filter((item) => item.project_id !== null)
    }
    return raw
  }, [documentsQuery.data, scope])

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return items
    return items.filter((item) => item.original_name.toLowerCase().includes(term))
  }, [items, search])

  const projectName = (id: UUID | null): string => {
    if (!id) return '公共资料'
    return projects.find((p) => p.id === id)?.name ?? '项目资料'
  }

  const reload = () => {
    void queryClient.invalidateQueries({ queryKey: ['documents'] })
  }

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const targetProject = scope === 'project' ? projectId : undefined
      return uploadDocument(file, targetProject)
    },
    onSuccess: () => {
      message.success('文件已上传')
      setFileList([])
      reload()
    },
    onError: (error) => message.error(documentErrorMessage(error, '文件上传失败')),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: UUID) => deleteDocument(id),
    onMutate: (id) => setDeletingId(id),
    onSuccess: () => {
      message.success('文件已删除')
      reload()
    },
    onError: (error) => {
      if (isFileInUseError(error)) {
        message.warning(documentErrorMessage(error, '文件仍被引用，无法删除'))
      } else {
        message.error(documentErrorMessage(error, '删除文件失败'))
      }
    },
    onSettled: () => setDeletingId(null),
  })

  const download = async (item: FileObjectOut) => {
    if (item.status && item.status !== 'active') {
      message.warning('该文件状态异常或已删除，无法下载')
      return
    }
    try {
      const blob = await downloadDocument(item.id)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = item.original_name
      anchor.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      message.error(documentErrorMessage(error, '下载文件失败'))
    }
  }

  const columns: TableColumnsType<FileObjectOut> = [
    {
      title: '文件名',
      dataIndex: 'original_name',
      render: (name: string, record) => (
        <Space>
          <span>{name}</span>
          {record.project_id === null ? <Tag>公共</Tag> : null}
        </Space>
      ),
    },
    { title: '所属范围', render: (_, record) => projectName(record.project_id) },
    { title: '类型', dataIndex: 'content_type' },
    { title: '大小', dataIndex: 'size_bytes', render: (v: number) => formatSize(v) },
    { title: '状态', dataIndex: 'status', render: (v?: string) => statusTag(v) },
    {
      title: '引用',
      dataIndex: 'reference_count',
      render: (v?: number) => (v && v > 0 ? <Tag color="blue">{v} 个业务对象</Tag> : <Tag>无</Tag>),
    },
    { title: '上传时间', dataIndex: 'created_at', render: (v: string) => formatDateTime(v) },
    {
      title: '操作',
      render: (_, record) => (
        <Space>
          <Button size="small" type="link" icon={<DownloadOutlined />} onClick={() => void download(record)}>
            下载
          </Button>
          <Popconfirm
            title={
              record.reference_count && record.reference_count > 0
                ? `该文件被 ${record.reference_count} 条工程证据引用，仍要尝试删除？`
                : '确定删除该文件？'
            }
            okText="删除"
            cancelText="取消"
            onConfirm={() => deleteMutation.mutate(record.id)}
          >
            <Button
              size="small"
              type="link"
              danger
              icon={<DeleteOutlined />}
              loading={deletingId === record.id}
            >
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div>
      <PageHeader
        title="文档中心"
        description="租户公共资料与项目资料统一管理；仅展示您有权访问的文件。"
      />
      <Card>
        <Space wrap style={{ marginBottom: 16 }}>
          <Select<Scope>
            value={scope}
            onChange={(value) => {
              setScope(value)
              if (value !== 'project') setProjectId(undefined)
            }}
            options={[
              { value: 'all', label: '全部可见资料' },
              { value: 'public', label: '租户公共资料' },
              { value: 'project', label: '项目资料' },
            ]}
            style={{ width: 160 }}
          />
          {scope === 'project' ? (
            <Select<UUID>
              placeholder="选择项目"
              value={projectId}
              onChange={setProjectId}
              style={{ width: 240 }}
              allowClear
              loading={projectsQuery.isLoading}
              options={projects.map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))}
            />
          ) : null}
          <Select
            showSearch
            allowClear
            placeholder="按文件名搜索"
            value={search || undefined}
            onChange={(value) => setSearch(value ?? '')}
            onSearch={setSearch}
            style={{ width: 240 }}
            options={items.map((item) => ({ value: item.original_name, label: item.original_name }))}
          />
          <Upload
            maxCount={1}
            fileList={fileList}
            beforeUpload={() => false}
            onChange={({ fileList: next }) => setFileList(next)}
            accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,.webp,.txt,.csv,.zip"
          >
            <Button icon={<UploadOutlined />}>选择文件</Button>
          </Upload>
          <Button
            type="primary"
            disabled={!fileList[0]?.originFileObj || (scope === 'project' && !projectId)}
            loading={uploadMutation.isPending}
            onClick={() => {
              const file = fileList[0]?.originFileObj
              if (file) uploadMutation.mutate(file)
            }}
          >
            上传
          </Button>
        </Space>
        {scope === 'project' && !projectId ? (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message="请选择项目以查看和上传项目资料；未选择项目时不会加载任何项目文件。"
          />
        ) : null}
        {uploadMutation.isError ? (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: 12 }}
            message={errorMessage(uploadMutation.error, '上传失败')}
          />
        ) : null}
        {documentsQuery.isError ? (
          <ErrorState error={documentsQuery.error} onRetry={() => void documentsQuery.refetch()} />
        ) : (
          <Table<FileObjectOut>
            rowKey="id"
            loading={documentsQuery.isLoading}
            columns={columns}
            dataSource={filtered}
            pagination={false}
            locale={{ emptyText: '暂无可见的文档' }}
          />
        )}
        <Typography.Paragraph type="secondary" style={{ marginTop: 12 }}>
          删除仅做逻辑删除；被工程证据引用的文件会被拒绝，物理文件由受审计的 GC 流程回收。
        </Typography.Paragraph>
      </Card>
    </div>
  )
}
