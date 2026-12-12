import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  Tree,
  Typography,
  type TreeDataNode,
} from 'antd'
import {
  DeleteOutlined,
  EditOutlined,
  PlusOutlined,
  PlusSquareOutlined,
} from '@ant-design/icons'
import { errorMessage } from '../api/client'
import {
  createOrganization,
  deleteOrganization,
  listOrganizations,
  updateOrganization,
} from '../api/organizations'
import type { Organization } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PageHeader } from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '../components/States'

interface OrganizationFormValues {
  parent_id?: string | null
  code: string
  name: string
  node_type: string
  sort_no?: number
}

type EditorState = { mode: 'create'; parentId: string | null } | { mode: 'edit'; node: Organization } | null

const NODE_TYPE_LABELS: Record<string, string> = {
  company: '公司',
  department: '部门',
  team: '团队',
  project_group: '项目组',
}

function nodeTypeLabel(value: string): string {
  return NODE_TYPE_LABELS[value] ?? value
}

function flatten(nodes: Organization[], depth = 0): Array<{ node: Organization; depth: number }> {
  return nodes.flatMap((node) => [
    { node, depth },
    ...flatten(node.children, depth + 1),
  ])
}

function collectIds(node: Organization): string[] {
  return [node.id, ...node.children.flatMap(collectIds)]
}

function buildTreeData(
  nodes: Organization[],
  onEdit: (node: Organization) => void,
  onAdd: (id: string) => void,
  onDelete: (node: Organization) => void,
  canManage: boolean,
): TreeDataNode[] {
  return nodes.map((node) => ({
    key: node.id,
    title: (
      <div className="org-node">
        <div className="org-node__label">
          <span className="org-node__name">{node.name}</span>
          <Typography.Text code>{node.code}</Typography.Text>
          <Tag>{nodeTypeLabel(node.node_type)}</Tag>
        </div>
        {canManage ? (
        <Space size="small" className="org-node__actions">
          <Button
            type="text"
            size="small"
            icon={<PlusSquareOutlined />}
            aria-label={`在 ${node.name} 下新建子组织`}
            onClick={(event) => {
              event.stopPropagation()
              onAdd(node.id)
            }}
          >
            子组织
          </Button>
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            aria-label={`编辑 ${node.name}`}
            onClick={(event) => {
              event.stopPropagation()
              onEdit(node)
            }}
          >
            编辑
          </Button>
          <Popconfirm
            title="删除组织节点"
            description="删除后不可恢复；若存在子节点或关联成员，服务端会拒绝删除。"
            okText="确认删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => onDelete(node)}
          >
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              aria-label={`删除 ${node.name}`}
              onClick={(event) => event.stopPropagation()}
            >
              删除
            </Button>
          </Popconfirm>
        </Space>
        ) : (
          <Typography.Text type="secondary">只读</Typography.Text>
        )}
      </div>
    ),
    children: buildTreeData(node.children, onEdit, onAdd, onDelete, canManage),
  }))
}

export function OrganizationsPage() {
  const { tenant, hasPermission } = useAuth()
  const canManage = hasPermission('org.manage')
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const queryKey = ['organizations', tenant?.id ?? 'none']
  const organizationsQuery = useQuery({
    queryKey,
    queryFn: listOrganizations,
  })
  const [editor, setEditor] = useState<EditorState>(null)
  const [form] = Form.useForm<OrganizationFormValues>()
  const [expandedKeys, setExpandedKeys] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<unknown>(null)

  const organizations = useMemo(() => organizationsQuery.data ?? [], [organizationsQuery.data])
  const flatNodes = useMemo(() => flatten(organizations), [organizations])

  useEffect(() => {
    if (organizations.length > 0) {
      setExpandedKeys(flatNodes.map(({ node }) => node.id))
    }
  }, [flatNodes, organizations.length])

  const deleteMutation = useMutation({
    mutationFn: deleteOrganization,
    onSuccess: async () => {
      message.success('组织节点已删除')
      await queryClient.invalidateQueries({ queryKey })
    },
    onError: (error) => message.error(errorMessage(error, '删除组织节点失败')),
  })

  const openCreate = (parentId: string | null) => {
    setFormError(null)
    form.resetFields()
    form.setFieldsValue({ parent_id: parentId, node_type: 'department', sort_no: 0 })
    setEditor({ mode: 'create', parentId })
  }

  const openEdit = (node: Organization) => {
    setFormError(null)
    form.resetFields()
    form.setFieldsValue({
      parent_id: node.parent_id,
      code: node.code,
      name: node.name,
      node_type: node.node_type,
      sort_no: node.sort_no,
    })
    setEditor({ mode: 'edit', node })
  }

  const closeEditor = () => {
    setEditor(null)
    setFormError(null)
  }

  const handleSave = async (values: OrganizationFormValues) => {
    if (!editor) return
    setSaving(true)
    setFormError(null)
    try {
      if (editor.mode === 'create') {
        await createOrganization({
          parent_id: values.parent_id || null,
          code: values.code.trim(),
          name: values.name.trim(),
          node_type: values.node_type,
          sort_no: values.sort_no ?? 0,
        })
        message.success('组织节点已创建')
      } else {
        // The backend update contract supports name/node_type/sort_no only;
        // code and parent_id are immutable for now.
        await updateOrganization(editor.node.id, {
          name: values.name.trim(),
          node_type: values.node_type,
          sort_no: values.sort_no ?? 0,
        })
        message.success('组织节点已更新')
      }
      closeEditor()
      await queryClient.invalidateQueries({ queryKey })
    } catch (error) {
      setFormError(error)
    } finally {
      setSaving(false)
    }
  }

  const parentOptions = useMemo(() => {
    const excluded = new Set<string>()
    if (editor?.mode === 'edit') {
      collectIds(editor.node).forEach((id) => excluded.add(id))
    }
    return flatNodes
      .filter(({ node }) => !excluded.has(node.id))
      .map(({ node, depth }) => ({
        value: node.id,
        label: `${'　'.repeat(depth)}${node.name}（${node.code}）`,
      }))
  }, [editor, flatNodes])

  const treeData = useMemo(
    () =>
      buildTreeData(
        organizations,
        openEdit,
        (id) => openCreate(id),
        (node) => deleteMutation.mutate(node.id),
        canManage,
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [organizations, deleteMutation.mutate, canManage],
  )

  return (
    <div className="page">
      <PageHeader
        title="组织架构"
        description="维护租户内的组织树。节点编码在租户内唯一，父节点移动由服务端校验环路。"
        extra={
          canManage ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => openCreate(null)}>
              新建根组织
            </Button>
          ) : (
            <Typography.Text type="secondary">当前账号只有查看组织权限</Typography.Text>
          )
        }
      />

      {organizationsQuery.isError ? (
        <ErrorState error={organizationsQuery.error} onRetry={() => void organizationsQuery.refetch()} />
      ) : null}

      <Card>
        {organizationsQuery.isLoading ? (
          <LoadingBlock tip="正在加载组织架构…" />
        ) : organizations.length === 0 ? (
          <EmptyState description="尚未创建组织节点">
            {canManage ? (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => openCreate(null)}
                style={{ marginTop: 16 }}
              >
                新建根组织
              </Button>
            ) : (
              <Typography.Text type="secondary">当前账号只有查看组织权限。</Typography.Text>
            )}
          </EmptyState>
        ) : (
          <>
            <Typography.Paragraph type="secondary">
              共 {flatNodes.length} 个节点。删除操作会由服务端检查子节点与成员关联。
            </Typography.Paragraph>
            <Tree
              blockNode
              showLine
              treeData={treeData}
              expandedKeys={expandedKeys}
              onExpand={(keys) => setExpandedKeys(keys.map(String))}
              aria-label="组织架构树"
            />
          </>
        )}
      </Card>

      <Modal
        title={editor?.mode === 'edit' ? '编辑组织节点' : '新建组织节点'}
        open={editor !== null}
        onCancel={closeEditor}
        onOk={() => form.submit()}
        okText={editor?.mode === 'edit' ? '保存' : '创建'}
        cancelText="取消"
        confirmLoading={saving}
        destroyOnClose
      >
        {formError ? (
          <Alert
            type="error"
            showIcon
            message="保存失败"
            description={errorMessage(formError)}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Form<OrganizationFormValues>
          form={form}
          layout="vertical"
          onFinish={(values) => void handleSave(values)}
          preserve={false}
        >
          <Form.Item
            label="上级组织"
            name="parent_id"
            extra={editor?.mode === 'edit' ? '当前后端暂不支持移动组织节点。' : '留空表示创建根节点。'}
          >
            <Select
              allowClear
              placeholder="无（根节点）"
              options={parentOptions}
              showSearch
              optionFilterProp="label"
              disabled={editor?.mode === 'edit'}
            />
          </Form.Item>
          <Form.Item
            label="名称"
            name="name"
            rules={[
              { required: true, message: '请输入组织名称' },
              { max: 200, message: '名称不能超过 200 个字符' },
            ]}
          >
            <Input placeholder="例如：项目管理部" autoFocus />
          </Form.Item>
          <Form.Item
            label="编码"
            name="code"
            extra={
              editor?.mode === 'edit'
                ? '组织编码创建后不可修改。'
                : '租户内唯一，建议使用大写字母、数字、下划线或连字符。'
            }
            rules={[
              { required: true, message: '请输入组织编码' },
              { max: 64, message: '编码不能超过 64 个字符' },
              {
                pattern: /^[A-Za-z0-9][A-Za-z0-9_.-]*$/,
                message: '需以字母或数字开头，仅含字母、数字、下划线、点或连字符',
              },
            ]}
          >
            <Input placeholder="例如：PMO" disabled={editor?.mode === 'edit'} />
          </Form.Item>
          <Form.Item label="节点类型" name="node_type" rules={[{ required: true, message: '请选择节点类型' }]}>
            <Select
              options={[
                { value: 'company', label: '公司' },
                { value: 'department', label: '部门' },
                { value: 'team', label: '团队' },
                { value: 'project_group', label: '项目组' },
              ]}
            />
          </Form.Item>
          <Form.Item label="排序号" name="sort_no" extra="数字越小越靠前。">
            <InputNumber min={0} max={100000} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
