import { useMemo, useState } from 'react'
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
  Table,
  Tabs,
  Tag,
  Tree,
  Typography,
} from 'antd'
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { errorMessage, isApiError } from '../api/client'
import {
  createSystem,
  deleteSystem,
  listSystems,
  updateSystem,
} from '../api/engineering'
import {
  addBinding,
  createEquipment,
  createPoint,
  createRecord,
  listBindings,
  listEquipment,
  listPoints,
  listRecords,
  removeBinding,
  transitionRecord,
} from '../api/equipment'
import {
  createEquipmentModel,
  createLocation,
  deleteEquipmentModel,
  deleteLocation,
  listEquipmentModels,
  listLocations,
  updateEquipmentModel,
} from '../api/masterdata'
import type {
  ConstructionRecord,
  EngineeringSystem,
  Equipment,
  EquipmentModel,
  LocationNode,
  LocationPoint,
  LocationType,
  UUID,
} from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState } from '../components/States'
import {
  equipmentCategoryLabel,
  equipmentStatus,
  formatDateTime,
  locationTypeLabel,
  pointStatus,
  recordTypeLabel,
} from '../utils/format'

const SYSTEM_TYPES = [
  { value: 'subsystem', label: '子系统' },
  { value: 'device_group', label: '设备组' },
  { value: 'custom', label: '自定义' },
]

const EQUIPMENT_CATEGORY_OPTIONS = [
  { value: 'equipment', label: '设备' },
  { value: 'material', label: '材料' },
  { value: 'main_material', label: '主材' },
  { value: 'auxiliary', label: '辅材' },
  { value: 'finished', label: '成品' },
]

const RECORD_TYPE_OPTIONS = [
  { value: 'install', label: '安装' },
  { value: 'positioning', label: '定位' },
  { value: 'wiring', label: '布线' },
  { value: 'test', label: '测试' },
]

const LOCATION_TYPE_VALUES: LocationType[] = [
  'building',
  'floor',
  'area',
  'room',
  'equipment_room',
  'outdoor',
  'other',
]

const LOCATION_TYPE_OPTIONS = LOCATION_TYPE_VALUES.map((value) => ({
  value,
  label: locationTypeLabel(value),
}))

/**
 * Backend error codes for 设备型号 / 位置层级 that deserve an understandable
 * Chinese hint instead of the raw server sentence. The original message is
 * kept for diagnostics.
 */
const MASTERDATA_ERROR_HINTS: Record<string, string> = {
  equipment_model_code_exists: '设备型号编号已存在',
  equipment_model_in_use: '该设备型号已被设备引用，无法删除',
  location_code_exists: '位置编号已存在',
  location_has_children: '该位置存在子节点，无法删除',
  location_in_use: '该位置已被引用，无法删除',
  location_parent_invalid: '上级位置无效，不能选择自身或其下级节点',
  model_not_found: '设备型号不存在或已被删除',
  model_project_mismatch: '设备型号不属于当前项目',
  location_not_found: '位置不存在或已被删除',
  location_project_mismatch: '位置不属于当前项目',
  permission_denied: '没有执行该操作的权限',
}

function masterDataErrorMessage(error: unknown, fallback: string): string {
  const base = errorMessage(error, fallback)
  const code = isApiError(error) ? error.code : ''
  const hint = MASTERDATA_ERROR_HINTS[code]
  if (!hint || base.includes(hint)) return base
  return `${hint}（${base}）`
}

interface SystemValues {
  code: string
  name: string
  parent_id?: string
  category?: string
  description?: string
}
interface EquipmentValues {
  code: string
  name: string
  system_id?: string
  category: string
  spec?: string
  model?: string
  brand?: string
  unit?: string
  quantity: number
  model_id?: string
}
interface PointValues {
  code: string
  name: string
  system_id?: string
  floor?: string
  area?: string
  room?: string
  location?: string
  location_id?: string
}
interface ModelValues {
  code: string
  name: string
  manufacturer?: string
  model_code?: string
  category: string
  spec?: string
  interfaces?: string
  capabilities?: string
  spec_version?: string
  remark?: string
}
interface LocationValues {
  code: string
  name: string
  parent_id?: string
  location_type: string
  sort_no?: number
  remark?: string
}
interface RecordValues {
  record_type: string
  content: string
  point_id?: string
  equipment_id?: string
  progress: number
}
interface BindingValues {
  point_id: string
  quantity: number
}

function buildTreeData(
  systems: EngineeringSystem[],
  onSelect: (system: EngineeringSystem) => void,
  onDelete: (system: EngineeringSystem) => void,
  canManage: boolean,
): { key: string; title: React.ReactNode; children: ReturnType<typeof buildTreeData> }[] {
  return systems.map((sys) => ({
    key: sys.id,
    title: (
      <Space size={6}>
        <Typography.Link onClick={() => onSelect(sys)}>{`${sys.name}（${sys.code}）`}</Typography.Link>
        {canManage ? (
          <Popconfirm
            title="删除系统"
            description="若存在子节点将无法删除。"
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => onDelete(sys)}
          >
            <Button size="small" type="text" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        ) : null}
      </Space>
    ),
    children: buildTreeData(sys.children ?? [], onSelect, onDelete, canManage),
  }))
}

export function ProjectEngineeringTab({ projectId }: { projectId: UUID }) {
  const { tenant, hasPermission } = useAuth()
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const tenantId = tenant?.id ?? 'none'

  const canManageSystems = hasPermission('engineering.system.manage')
  const canManageEquipment = hasPermission('equipment.manage')
  const canReadPoints = hasPermission('equipment.point.read')
  const canManagePoints = hasPermission('equipment.point.manage')
  const canReadRecords = hasPermission('construction.record.read')
  const canManageRecords = hasPermission('construction.record.manage')
  const canReadModels = hasPermission('equipment.model.read')
  const canManageModels = hasPermission('equipment.model.manage')
  const canReadLocations = hasPermission('location.read')
  const canManageLocations = hasPermission('location.manage')

  const [selectedSystem, setSelectedSystem] = useState<EngineeringSystem | null>(null)

  const systemsQuery = useQuery({
    queryKey: ['project-systems', tenantId, projectId],
    queryFn: () => listSystems(projectId),
    enabled: Boolean(projectId),
  })

  const equipmentQuery = useQuery({
    queryKey: ['project-equipment', tenantId, projectId, selectedSystem?.id ?? 'all'],
    queryFn: () => listEquipment(projectId, { system_id: selectedSystem?.id, page_size: 100 }),
    enabled: Boolean(projectId),
  })

  const pointsQuery = useQuery({
    queryKey: ['project-points', tenantId, projectId, selectedSystem?.id ?? 'all'],
    queryFn: () => listPoints(projectId, { system_id: selectedSystem?.id, page_size: 100 }),
    enabled: Boolean(projectId) && canReadPoints,
  })

  const recordsQuery = useQuery({
    queryKey: ['project-records', tenantId, projectId],
    queryFn: () => listRecords(projectId, { page_size: 50 }),
    enabled: Boolean(projectId) && canReadRecords,
  })

  const modelsQuery = useQuery({
    queryKey: ['project-equipment-models', tenantId, projectId],
    queryFn: () => listEquipmentModels(projectId, { page_size: 100 }),
    enabled: Boolean(projectId) && canReadModels,
  })

  const locationsQuery = useQuery({
    queryKey: ['project-locations', tenantId, projectId],
    queryFn: () => listLocations(projectId, { page_size: 100 }),
    enabled: Boolean(projectId) && canReadLocations,
  })

  const systemOptions = useMemo(() => {
    const flat: { value: string; label: string }[] = []
    const visit = (nodes: EngineeringSystem[], depth: number) => {
      for (const node of nodes) {
        flat.push({ value: node.id, label: `${'　'.repeat(depth)}${node.name}（${node.code}）` })
        visit(node.children ?? [], depth + 1)
      }
    }
    visit(systemsQuery.data ?? [], 0)
    return flat
  }, [systemsQuery.data])

  const pointOptions = useMemo(
    () => (pointsQuery.data?.items ?? []).map((p) => ({ value: p.id, label: `${p.name}（${p.code}）` })),
    [pointsQuery.data],
  )
  const equipmentOptions = useMemo(
    () => (equipmentQuery.data?.items ?? []).map((e) => ({ value: e.id, label: `${e.name}（${e.code}）` })),
    [equipmentQuery.data],
  )
  const modelOptions = useMemo(
    () =>
      (modelsQuery.data?.items ?? []).map((m) => ({
        value: m.id,
        label: m.manufacturer ? `${m.name}（${m.manufacturer}）` : m.name,
      })),
    [modelsQuery.data],
  )
  const modelById = useMemo(() => {
    const map = new Map<string, EquipmentModel>()
    for (const item of modelsQuery.data?.items ?? []) map.set(item.id, item)
    return map
  }, [modelsQuery.data])
  const locationOptions = useMemo(
    () => (locationsQuery.data?.items ?? []).map((l) => ({ value: l.id, label: l.path || l.name })),
    [locationsQuery.data],
  )
  const locationById = useMemo(() => {
    const map = new Map<string, LocationNode>()
    for (const item of locationsQuery.data?.items ?? []) map.set(item.id, item)
    return map
  }, [locationsQuery.data])
  // Tree-flattened view: the materialised path already encodes the hierarchy.
  const sortedLocations = useMemo(() => {
    const items = [...(locationsQuery.data?.items ?? [])]
    items.sort((a, b) => a.path.localeCompare(b.path))
    return items
  }, [locationsQuery.data])

  const invalidate = (key: string) =>
    void queryClient.invalidateQueries({ queryKey: [key, tenantId, projectId] })

  // ---- System modal ----
  const [systemOpen, setSystemOpen] = useState(false)
  const [systemError, setSystemError] = useState<unknown>(null)
  const [systemForm] = Form.useForm<SystemValues>()
  const createSystemMutation = useMutation({
    mutationFn: (values: SystemValues) =>
      createSystem(projectId, {
        code: values.code.trim(),
        name: values.name.trim(),
        parent_id: values.parent_id || null,
        category: values.category || null,
        description: values.description?.trim() || null,
      }),
    onSuccess: () => {
      message.success('工程系统已创建')
      setSystemOpen(false)
      invalidate('project-systems')
    },
    onError: (error) => setSystemError(error),
  })
  const deleteSystemMutation = useMutation({
    mutationFn: (systemId: string) => deleteSystem(systemId),
    onSuccess: () => {
      message.success('工程系统已删除')
      setSelectedSystem(null)
      invalidate('project-systems')
    },
    onError: (error) => message.error(errorMessage(error, '删除失败')),
  })

  const renameSystemMutation = useMutation({
    mutationFn: (args: { id: string; name: string }) => updateSystem(args.id, { name: args.name }),
    onSuccess: () => {
      message.success('工程系统已更新')
      invalidate('project-systems')
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })

  // ---- Equipment modal ----
  const [equipOpen, setEquipOpen] = useState(false)
  const [equipError, setEquipError] = useState<unknown>(null)
  const [equipForm] = Form.useForm<EquipmentValues>()
  const createEquipmentMutation = useMutation({
    mutationFn: (values: EquipmentValues) =>
      createEquipment(projectId, {
        code: values.code.trim(),
        name: values.name.trim(),
        system_id: values.system_id || null,
        category: values.category,
        spec: values.spec?.trim() || null,
        model: values.model?.trim() || null,
        brand: values.brand?.trim() || null,
        unit: values.unit?.trim() || null,
        quantity: values.quantity,
        model_id: values.model_id || null,
      }),
    onSuccess: () => {
      message.success('设备已登记')
      setEquipOpen(false)
      invalidate('project-equipment')
    },
    onError: (error) => setEquipError(error),
  })

  // ---- Equipment model modal ----
  const [modelOpen, setModelOpen] = useState(false)
  const [editingModel, setEditingModel] = useState<EquipmentModel | null>(null)
  const [modelError, setModelError] = useState<unknown>(null)
  const [modelForm] = Form.useForm<ModelValues>()
  const buildModelPayload = (values: ModelValues) => ({
    code: values.code.trim(),
    name: values.name.trim(),
    manufacturer: values.manufacturer?.trim() || null,
    model_code: values.model_code?.trim() || null,
    category: values.category,
    spec: values.spec?.trim() || null,
    interfaces: values.interfaces?.trim() || null,
    capabilities: values.capabilities?.trim() || null,
    spec_version: values.spec_version?.trim() || null,
    remark: values.remark?.trim() || null,
  })
  const createModelMutation = useMutation({
    mutationFn: (values: ModelValues) => createEquipmentModel(projectId, buildModelPayload(values)),
    onSuccess: () => {
      message.success('设备型号已创建')
      setModelOpen(false)
      setEditingModel(null)
      invalidate('project-equipment-models')
    },
    onError: (error) => setModelError(error),
  })
  const updateModelMutation = useMutation({
    mutationFn: (args: { id: string; values: ModelValues }) =>
      updateEquipmentModel(args.id, buildModelPayload(args.values)),
    onSuccess: () => {
      message.success('设备型号已更新')
      setModelOpen(false)
      setEditingModel(null)
      invalidate('project-equipment-models')
    },
    onError: (error) => setModelError(error),
  })
  const deleteModelMutation = useMutation({
    mutationFn: (modelId: string) => deleteEquipmentModel(modelId),
    onSuccess: () => {
      message.success('设备型号已删除')
      invalidate('project-equipment-models')
    },
    onError: (error) => message.error(masterDataErrorMessage(error, '删除失败')),
  })

  // ---- Point modal ----
  const [pointOpen, setPointOpen] = useState(false)
  const [pointError, setPointError] = useState<unknown>(null)
  const [pointForm] = Form.useForm<PointValues>()
  const createPointMutation = useMutation({
    mutationFn: (values: PointValues) =>
      createPoint(projectId, {
        code: values.code.trim(),
        name: values.name.trim(),
        system_id: values.system_id || null,
        floor: values.floor?.trim() || null,
        area: values.area?.trim() || null,
        room: values.room?.trim() || null,
        location: values.location?.trim() || null,
        location_id: values.location_id || null,
      }),
    onSuccess: () => {
      message.success('点位已创建')
      setPointOpen(false)
      invalidate('project-points')
    },
    onError: (error) => setPointError(error),
  })

  // ---- Location modal ----
  const [locOpen, setLocOpen] = useState(false)
  const [locError, setLocError] = useState<unknown>(null)
  const [locForm] = Form.useForm<LocationValues>()
  const createLocationMutation = useMutation({
    mutationFn: (values: LocationValues) =>
      createLocation(projectId, {
        code: values.code.trim(),
        name: values.name.trim(),
        parent_id: values.parent_id || null,
        location_type: values.location_type,
        sort_no: values.sort_no ?? 0,
        remark: values.remark?.trim() || null,
      }),
    onSuccess: () => {
      message.success('位置已创建')
      setLocOpen(false)
      invalidate('project-locations')
    },
    onError: (error) => setLocError(error),
  })
  const deleteLocationMutation = useMutation({
    mutationFn: (locationId: string) => deleteLocation(locationId),
    onSuccess: () => {
      message.success('位置已删除')
      invalidate('project-locations')
    },
    onError: (error) => message.error(masterDataErrorMessage(error, '删除失败')),
  })

  // ---- Record modal ----
  const [recordOpen, setRecordOpen] = useState(false)
  const [recordError, setRecordError] = useState<unknown>(null)
  const [recordForm] = Form.useForm<RecordValues>()
  const createRecordMutation = useMutation({
    mutationFn: (values: RecordValues) =>
      createRecord(projectId, {
        record_type: values.record_type,
        content: values.content.trim(),
        point_id: values.point_id || null,
        equipment_id: values.equipment_id || null,
        progress: values.progress,
      }),
    onSuccess: () => {
      message.success('施工记录已提交')
      setRecordOpen(false)
      invalidate('project-records')
    },
    onError: (error) => setRecordError(error),
  })
  const completeRecordMutation = useMutation({
    mutationFn: (recordId: string) => transitionRecord(recordId, { to_status: 'completed' }),
    onSuccess: () => {
      message.success('施工记录已标记完成')
      invalidate('project-records')
    },
    onError: (error) => message.error(errorMessage(error, '更新失败')),
  })

  const treeData = useMemo(
    () => buildTreeData(systemsQuery.data ?? [], (s) => setSelectedSystem(s), (s) => deleteSystemMutation.mutate(s.id), canManageSystems),
    [systemsQuery.data, canManageSystems, deleteSystemMutation],
  )

  const systemsPane = (
    <Card
      title="工程系统"
      extra={
        canManageSystems ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setSystemError(null); systemForm.resetFields(); setSystemOpen(true) }}>
            新建系统
          </Button>
        ) : null
      }
    >
      {systemsQuery.isError ? (
        <ErrorState error={systemsQuery.error} onRetry={() => void systemsQuery.refetch()} title="工程系统加载失败" />
      ) : (systemsQuery.data?.length ?? 0) === 0 && !systemsQuery.isLoading ? (
        <EmptyState description="尚未建立工程系统，按子系统/设备组组织点位与设备" />
      ) : (
        <Tree
          treeData={treeData}
          defaultExpandAll
          blockNode
          selectedKeys={selectedSystem ? [selectedSystem.id] : []}
        />
      )}
      {selectedSystem ? (
        <Space style={{ marginTop: 16 }}>
          <Typography.Text type="secondary">已选择：{selectedSystem.path}</Typography.Text>
          <Button
            size="small"
            onClick={() => {
              const name = window.prompt('新的系统名称', selectedSystem.name)
              if (name && name.trim()) renameSystemMutation.mutate({ id: selectedSystem.id, name: name.trim() })
            }}
          >
            重命名
          </Button>
          <Button size="small" onClick={() => setSelectedSystem(null)}>清除选择</Button>
        </Space>
      ) : null}
    </Card>
  )

  const modelsPane = canReadModels ? (
    <Card
      title="设备型号"
      extra={
        canManageModels ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setModelError(null); setEditingModel(null); modelForm.resetFields(); setModelOpen(true) }}>
            新建设备型号
          </Button>
        ) : null
      }
    >
      {modelsQuery.isError ? (
        <ErrorState error={modelsQuery.error} onRetry={() => void modelsQuery.refetch()} title="设备型号加载失败" />
      ) : null}
      <Table<EquipmentModel>
        rowKey="id"
        size="small"
        dataSource={modelsQuery.data?.items ?? []}
        loading={modelsQuery.isLoading}
        pagination={{ pageSize: 10, size: 'small' }}
        locale={{ emptyText: <EmptyState description="暂无设备型号" /> }}
        scroll={{ x: 1000 }}
        columns={[
          { title: '型号名称', dataIndex: 'name', render: (v: string) => <span>{v}</span> },
          { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '厂商', dataIndex: 'manufacturer', width: 120, render: (v: string | null) => v ?? '—' },
          { title: '厂家型号', dataIndex: 'model_code', width: 120, render: (v: string | null) => v ?? '—' },
          { title: '类别', dataIndex: 'category', width: 80, render: (v: string) => <Tag>{equipmentCategoryLabel(v)}</Tag> },
          { title: '规格版本', dataIndex: 'spec_version', width: 100, render: (v: string | null) => v ?? '—' },
          { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => (v === 'archived' ? <Tag>已归档</Tag> : <Tag color="green">启用</Tag>) },
          {
            title: '操作',
            key: 'actions',
            width: 150,
            render: (_, r) =>
              canManageModels ? (
                <Space size={4}>
                  <Button
                    size="small"
                    onClick={() => {
                      setModelError(null)
                      setEditingModel(r)
                      modelForm.setFieldsValue({
                        code: r.code,
                        name: r.name,
                        manufacturer: r.manufacturer ?? undefined,
                        model_code: r.model_code ?? undefined,
                        category: r.category,
                        spec: r.spec ?? undefined,
                        interfaces: r.interfaces ?? undefined,
                        capabilities: r.capabilities ?? undefined,
                        spec_version: r.spec_version ?? undefined,
                        remark: r.remark ?? undefined,
                      })
                      setModelOpen(true)
                    }}
                  >
                    编辑
                  </Button>
                  <Popconfirm
                    title="删除设备型号"
                    description="删除后不可恢复，若已被设备引用将无法删除。"
                    okText="确定"
                    cancelText="取消"
                    okButtonProps={{ danger: true }}
                    onConfirm={() => deleteModelMutation.mutate(r.id)}
                  >
                    <Button size="small" danger type="text">删除</Button>
                  </Popconfirm>
                </Space>
              ) : null,
          },
        ]}
      />
    </Card>
  ) : null

  const locationsPane = canReadLocations ? (
    <Card
      title="位置层级"
      extra={
        canManageLocations ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setLocError(null); locForm.resetFields(); setLocOpen(true) }}>
            新建位置
          </Button>
        ) : null
      }
    >
      {locationsQuery.isError ? (
        <ErrorState error={locationsQuery.error} onRetry={() => void locationsQuery.refetch()} title="位置层级加载失败" />
      ) : null}
      <Table<LocationNode>
        rowKey="id"
        size="small"
        dataSource={sortedLocations}
        loading={locationsQuery.isLoading}
        pagination={{ pageSize: 10, size: 'small' }}
        locale={{ emptyText: <EmptyState description="暂无位置层级" /> }}
        scroll={{ x: 900 }}
        columns={[
          { title: '名称', dataIndex: 'name', render: (v: string) => <span>{v}</span> },
          { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '路径', dataIndex: 'path', width: 200, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '类型', dataIndex: 'location_type', width: 100, render: (v: string) => <Tag>{locationTypeLabel(v)}</Tag> },
          { title: '排序', dataIndex: 'sort_no', width: 70 },
          { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => (v === 'archived' ? <Tag>已归档</Tag> : <Tag color="green">启用</Tag>) },
          {
            title: '操作',
            key: 'actions',
            width: 90,
            render: (_, r) =>
              canManageLocations ? (
                <Popconfirm
                  title="删除位置"
                  description="删除后不可恢复，若存在子节点或已被引用将无法删除。"
                  okText="确定"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => deleteLocationMutation.mutate(r.id)}
                >
                  <Button size="small" danger type="text">删除</Button>
                </Popconfirm>
              ) : null,
          },
        ]}
      />
    </Card>
  ) : null

  const equipmentPane = (
    <Card
      title="设备台账"
      extra={
        canManageEquipment ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setEquipError(null); equipForm.resetFields(); setEquipOpen(true) }}>
            登记设备
          </Button>
        ) : null
      }
    >
      {equipmentQuery.isError ? (
        <ErrorState error={equipmentQuery.error} onRetry={() => void equipmentQuery.refetch()} title="设备加载失败" />
      ) : null}
      <Table<Equipment>
        rowKey="id"
        size="small"
        dataSource={equipmentQuery.data?.items ?? []}
        loading={equipmentQuery.isLoading}
        pagination={{ pageSize: 10, size: 'small' }}
        locale={{ emptyText: <EmptyState description="暂无设备" /> }}
        scroll={{ x: 1010 }}
        columns={[
          { title: '设备', key: 'name', render: (_, r) => <span>{r.name}</span> },
          { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '类别', dataIndex: 'category', width: 80, render: (v: string) => <Tag>{equipmentCategoryLabel(v)}</Tag> },
          { title: '规格', dataIndex: 'spec', width: 120, render: (v: string | null) => v ?? '—' },
          { title: '型号', dataIndex: 'model', width: 120, render: (v: string | null) => v ?? '—' },
          { title: '型号编码', width: 110, render: (_, r) => (r.model_id ? (modelById.get(r.model_id)?.model_code ?? '—') : '—') },
          { title: '数量', key: 'quantity', width: 100, render: (_, r) => `${Number(r.quantity)} ${r.unit ?? ''}` },
          { title: '状态', dataIndex: 'status', width: 100, render: (v: string) => <Tag color={equipmentStatus(v).color}>{equipmentStatus(v).label}</Tag> },
          {
            title: '点位绑定',
            key: 'bindings',
            width: 120,
            render: (_, r) => <BindingsCell equipment={r} pointOptions={pointOptions} canManage={canManagePoints} onChanged={() => invalidate('project-equipment')} />,
          },
        ]}
      />
    </Card>
  )

  const pointsPane = (
    <Card
      title="点位"
      extra={
        canManagePoints ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setPointError(null); pointForm.resetFields(); setPointOpen(true) }}>
            新建点位
          </Button>
        ) : null
      }
    >
      {pointsQuery.isError ? (
        <ErrorState error={pointsQuery.error} onRetry={() => void pointsQuery.refetch()} title="点位加载失败" />
      ) : null}
      <Table<LocationPoint>
        rowKey="id"
        size="small"
        dataSource={pointsQuery.data?.items ?? []}
        loading={pointsQuery.isLoading}
        pagination={{ pageSize: 10, size: 'small' }}
        locale={{ emptyText: <EmptyState description="暂无点位" /> }}
        scroll={{ x: 940 }}
        columns={[
          { title: '点位', key: 'name', render: (_, r) => <span>{r.name}</span> },
          { title: '编号', dataIndex: 'code', width: 120, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
          { title: '楼层', dataIndex: 'floor', width: 80, render: (v: string | null) => v ?? '—' },
          { title: '区域', dataIndex: 'area', width: 100, render: (v: string | null) => v ?? '—' },
          { title: '房间', dataIndex: 'room', width: 100, render: (v: string | null) => v ?? '—' },
          { title: '位置', dataIndex: 'location', render: (v: string | null) => v ?? '—' },
          { title: '所属位置', width: 140, render: (_, r) => (r.location_id ? (locationById.get(r.location_id)?.path ?? '—') : '—') },
          { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => <Tag color={pointStatus(v).color}>{pointStatus(v).label}</Tag> },
        ]}
      />
    </Card>
  )

  const recordsPane = (
    <Card
      title="施工记录"
      extra={
        canManageRecords ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setRecordError(null); recordForm.resetFields(); setRecordOpen(true) }}>
            提交记录
          </Button>
        ) : null
      }
    >
      {recordsQuery.isError ? (
        <ErrorState error={recordsQuery.error} onRetry={() => void recordsQuery.refetch()} title="施工记录加载失败" />
      ) : null}
      <Table<ConstructionRecord>
        rowKey="id"
        size="small"
        dataSource={recordsQuery.data?.items ?? []}
        loading={recordsQuery.isLoading}
        pagination={{ pageSize: 10, size: 'small' }}
        locale={{ emptyText: <EmptyState description="暂无施工记录" /> }}
        scroll={{ x: 900 }}
        columns={[
          { title: '类型', dataIndex: 'record_type', width: 90, render: (v: string) => <Tag>{recordTypeLabel(v)}</Tag> },
          { title: '内容', dataIndex: 'content', render: (v: string) => <span>{v}</span> },
          { title: '进度', dataIndex: 'progress', width: 90, render: (v: number) => `${v}%` },
          { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => <Tag>{v}</Tag> },
          { title: '记录时间', dataIndex: 'recorded_at', width: 180, render: (v: string) => formatDateTime(v) },
          {
            title: '操作',
            key: 'actions',
            width: 100,
            render: (_, r) =>
              canManageRecords && r.status !== 'completed' ? (
                <Button size="small" type="primary" loading={completeRecordMutation.isPending} onClick={() => completeRecordMutation.mutate(r.id)}>
                  完成
                </Button>
              ) : null,
          },
        ]}
      />
    </Card>
  )

  return (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="弱电智能化专业数据底座"
        description="按工程系统组织设备与点位，施工记录关联点位/设备/任务，形成可追溯的施作台账。"
      />
      {systemsPane}
      {modelsPane}
      {locationsPane}
      <Tabs
        items={[
          { key: 'equipment', label: '设备台账', children: equipmentPane },
          ...(canReadPoints ? [{ key: 'points', label: '点位', children: pointsPane }] : []),
          ...(canReadRecords ? [{ key: 'records', label: '施工记录', children: recordsPane }] : []),
        ]}
      />

      <Modal
        title="新建工程系统"
        open={systemOpen}
        onCancel={() => setSystemOpen(false)}
        onOk={() => systemForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={createSystemMutation.isPending}
        destroyOnClose
      >
        {systemError ? (
          <Alert type="error" showIcon message="创建失败" description={errorMessage(systemError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<SystemValues> form={systemForm} layout="vertical" onFinish={(v) => createSystemMutation.mutate(v)} preserve={false}>
          <Form.Item label="系统名称" name="name" rules={[{ required: true, message: '请输入系统名称' }]}>
            <Input placeholder="例如：视频监控系统" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入编号' }]}>
            <Input placeholder="例如：CCTV" />
          </Form.Item>
          <Form.Item label="上级系统" name="parent_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="留空为顶层系统" options={systemOptions} />
          </Form.Item>
          <Form.Item label="系统类型" name="category" initialValue="subsystem">
            <Select options={SYSTEM_TYPES} />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="登记设备"
        open={equipOpen}
        onCancel={() => setEquipOpen(false)}
        onOk={() => equipForm.submit()}
        okText="登记"
        cancelText="取消"
        confirmLoading={createEquipmentMutation.isPending}
        destroyOnClose
      >
        {equipError ? (
          <Alert type="error" showIcon message="登记失败" description={errorMessage(equipError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<EquipmentValues> form={equipForm} layout="vertical" onFinish={(v) => createEquipmentMutation.mutate(v)} preserve={false} initialValues={{ category: 'equipment', quantity: 1 }}>
          <Form.Item label="设备名称" name="name" rules={[{ required: true, message: '请输入设备名称' }]}>
            <Input placeholder="例如：网络高清摄像机" />
          </Form.Item>
          <Form.Item label="设备编号" name="code" rules={[{ required: true, message: '请输入设备编号' }]}>
            <Input placeholder="例如：CAM-001" />
          </Form.Item>
          <Form.Item label="所属系统" name="system_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择工程系统" options={systemOptions} />
          </Form.Item>
          {canReadModels ? (
            <Form.Item label="设备型号" name="model_id">
              <Select allowClear showSearch optionFilterProp="label" placeholder="选择设备型号（可选）" options={modelOptions} />
            </Form.Item>
          ) : null}
          <Form.Item label="类别" name="category">
            <Select options={EQUIPMENT_CATEGORY_OPTIONS} />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="规格" name="spec"><Input placeholder="规格" /></Form.Item>
            <Form.Item label="型号" name="model"><Input placeholder="型号" /></Form.Item>
            <Form.Item label="品牌" name="brand"><Input placeholder="品牌" /></Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="单位" name="unit"><Input placeholder="台/套" /></Form.Item>
            <Form.Item label="数量" name="quantity" rules={[{ required: true, message: '请输入数量' }]}>
              <InputNumber min={0} style={{ width: 120 }} />
            </Form.Item>
          </Space>
        </Form>
      </Modal>

      <Modal
        title={editingModel ? '编辑设备型号' : '新建设备型号'}
        open={modelOpen}
        onCancel={() => { setModelOpen(false); setEditingModel(null) }}
        onOk={() => modelForm.submit()}
        okText={editingModel ? '保存' : '创建'}
        cancelText="取消"
        confirmLoading={createModelMutation.isPending || updateModelMutation.isPending}
        destroyOnClose
      >
        {modelError ? (
          <Alert type="error" showIcon message={editingModel ? '保存失败' : '创建失败'} description={masterDataErrorMessage(modelError, '提交失败')} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<ModelValues> form={modelForm} layout="vertical" onFinish={(v) => (editingModel ? updateModelMutation.mutate({ id: editingModel.id, values: v }) : createModelMutation.mutate(v))} preserve={false} initialValues={{ category: 'equipment' }}>
          <Form.Item label="型号名称" name="name" rules={[{ required: true, message: '请输入型号名称' }]}>
            <Input placeholder="例如：4K网络摄像机" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入编号' }]}>
            <Input placeholder="例如：IPC-4K" />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="厂商" name="manufacturer"><Input placeholder="例如：海康威视" /></Form.Item>
            <Form.Item label="厂家型号" name="model_code"><Input placeholder="例如：DS-2CD7" /></Form.Item>
          </Space>
          <Form.Item label="类别" name="category">
            <Select options={EQUIPMENT_CATEGORY_OPTIONS} />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="规格" name="spec"><Input placeholder="规格参数" /></Form.Item>
            <Form.Item label="接口" name="interfaces"><Input placeholder="接口说明" /></Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="能力" name="capabilities"><Input placeholder="例如：支持 PoE、红外夜视" /></Form.Item>
            <Form.Item label="规格版本" name="spec_version"><Input placeholder="例如：v1.0" /></Form.Item>
          </Space>
          <Form.Item label="备注" name="remark"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>

      <Modal
        title="新建点位"
        open={pointOpen}
        onCancel={() => setPointOpen(false)}
        onOk={() => pointForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={createPointMutation.isPending}
        destroyOnClose
      >
        {pointError ? (
          <Alert type="error" showIcon message="创建失败" description={errorMessage(pointError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<PointValues> form={pointForm} layout="vertical" onFinish={(v) => createPointMutation.mutate(v)} preserve={false}>
          <Form.Item label="点位名称" name="name" rules={[{ required: true, message: '请输入点位名称' }]}>
            <Input placeholder="例如：东门入口摄像机" />
          </Form.Item>
          <Form.Item label="点位编号" name="code" rules={[{ required: true, message: '请输入点位编号' }]}>
            <Input placeholder="例如：P-CCTV-001" />
          </Form.Item>
          <Form.Item label="所属系统" name="system_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="选择工程系统" options={systemOptions} />
          </Form.Item>
          {canReadLocations ? (
            <Form.Item label="所属位置" name="location_id">
              <Select allowClear showSearch optionFilterProp="label" placeholder="选择位置层级（可选）" options={locationOptions} />
            </Form.Item>
          ) : null}
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="楼层" name="floor"><Input placeholder="1F" /></Form.Item>
            <Form.Item label="区域" name="area"><Input placeholder="区域" /></Form.Item>
            <Form.Item label="房间" name="room"><Input placeholder="房间" /></Form.Item>
          </Space>
          <Form.Item label="安装位置" name="location"><Input placeholder="安装位置描述" /></Form.Item>
        </Form>
      </Modal>

      <Modal
        title="新建位置"
        open={locOpen}
        onCancel={() => setLocOpen(false)}
        onOk={() => locForm.submit()}
        okText="创建"
        cancelText="取消"
        confirmLoading={createLocationMutation.isPending}
        destroyOnClose
      >
        {locError ? (
          <Alert type="error" showIcon message="创建失败" description={masterDataErrorMessage(locError, '创建失败')} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<LocationValues> form={locForm} layout="vertical" onFinish={(v) => createLocationMutation.mutate(v)} preserve={false} initialValues={{ location_type: 'building', sort_no: 0 }}>
          <Form.Item label="名称" name="name" rules={[{ required: true, message: '请输入位置名称' }]}>
            <Input placeholder="例如：1层设备机房" />
          </Form.Item>
          <Form.Item label="编号" name="code" rules={[{ required: true, message: '请输入位置编号' }]}>
            <Input placeholder="例如：F1-EQ-01" />
          </Form.Item>
          <Form.Item label="上级位置" name="parent_id">
            <Select allowClear showSearch optionFilterProp="label" placeholder="留空为顶级位置" options={locationOptions} />
          </Form.Item>
          <Form.Item label="位置类型" name="location_type" rules={[{ required: true, message: '请选择位置类型' }]}>
            <Select options={LOCATION_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item label="排序" name="sort_no">
            <InputNumber min={0} style={{ width: 120 }} />
          </Form.Item>
          <Form.Item label="备注" name="remark"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>

      <Modal
        title="提交施工记录"
        open={recordOpen}
        onCancel={() => setRecordOpen(false)}
        onOk={() => recordForm.submit()}
        okText="提交"
        cancelText="取消"
        confirmLoading={createRecordMutation.isPending}
        destroyOnClose
      >
        {recordError ? (
          <Alert type="error" showIcon message="提交失败" description={errorMessage(recordError)} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<RecordValues> form={recordForm} layout="vertical" onFinish={(v) => createRecordMutation.mutate(v)} preserve={false} initialValues={{ record_type: 'install', progress: 0 }}>
          <Form.Item label="记录类型" name="record_type" rules={[{ required: true }]}>
            <Select options={RECORD_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item label="内容" name="content" rules={[{ required: true, message: '请输入施工内容' }]}>
            <Input.TextArea rows={3} placeholder="描述本次施作内容" />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item label="关联点位" name="point_id">
              <Select allowClear showSearch optionFilterProp="label" placeholder="选择点位" options={pointOptions} style={{ minWidth: 200 }} />
            </Form.Item>
            <Form.Item label="关联设备" name="equipment_id">
              <Select allowClear showSearch optionFilterProp="label" placeholder="选择设备" options={equipmentOptions} style={{ minWidth: 200 }} />
            </Form.Item>
          </Space>
          <Form.Item label="完成比例" name="progress" rules={[{ required: true }]}>
            <InputNumber min={0} max={100} addonAfter="%" style={{ width: 140 }} />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}

function BindingsCell({
  equipment,
  pointOptions,
  canManage,
  onChanged,
}: {
  equipment: Equipment
  pointOptions: { value: string; label: string }[]
  canManage: boolean
  onChanged: () => void
}) {
  const { message } = App.useApp()
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<BindingValues>()
  const bindingsQuery = useQuery({
    queryKey: ['equipment-bindings', equipment.id, open],
    queryFn: () => listBindings(equipment.id),
    enabled: open,
  })
  const addMutation = useMutation({
    mutationFn: (values: BindingValues) =>
      addBinding(equipment.id, { equipment_id: equipment.id, point_id: values.point_id, quantity: values.quantity }),
    onSuccess: () => {
      message.success('已绑定点位')
      form.resetFields()
      void bindingsQuery.refetch()
      onChanged()
    },
    onError: (error) => message.error(errorMessage(error, '绑定失败')),
  })
  const removeMutation = useMutation({
    mutationFn: (bindingId: string) => removeBinding(bindingId),
    onSuccess: () => {
      message.success('已解绑')
      void bindingsQuery.refetch()
      onChanged()
    },
    onError: (error) => message.error(errorMessage(error, '解绑失败')),
  })
  return (
    <>
      <Button size="small" onClick={() => setOpen(true)}>管理绑定</Button>
      <Modal
        title={`点位绑定 · ${equipment.name}`}
        open={open}
        onCancel={() => setOpen(false)}
        footer={<Button onClick={() => setOpen(false)}>关闭</Button>}
        destroyOnClose
      >
        {canManage ? (
          <Form<BindingValues> form={form} layout="inline" onFinish={(v) => addMutation.mutate(v)} style={{ marginBottom: 16 }} initialValues={{ quantity: 1 }}>
            <Form.Item name="point_id" rules={[{ required: true, message: '选择点位' }]}>
              <Select showSearch optionFilterProp="label" placeholder="选择点位" options={pointOptions} style={{ minWidth: 220 }} />
            </Form.Item>
            <Form.Item name="quantity">
              <InputNumber min={0} placeholder="数量" style={{ width: 90 }} />
            </Form.Item>
            <Form.Item>
              <Button type="primary" htmlType="submit" loading={addMutation.isPending}>绑定</Button>
            </Form.Item>
          </Form>
        ) : null}
        <Table
          rowKey="id"
          size="small"
          dataSource={bindingsQuery.data ?? []}
          loading={bindingsQuery.isLoading}
          pagination={false}
          locale={{ emptyText: <EmptyState description="暂无绑定" /> }}
          columns={[
            { title: '点位ID', dataIndex: 'point_id', render: (v: string) => <Typography.Text code>{v.slice(0, 8)}</Typography.Text> },
            { title: '数量', dataIndex: 'quantity', width: 80 },
            {
              title: '操作',
              key: 'actions',
              width: 80,
              render: (_, r) =>
                canManage ? (
                  <Button size="small" danger type="text" onClick={() => removeMutation.mutate(r.id)}>解绑</Button>
                ) : null,
            },
          ]}
        />
      </Modal>
    </>
  )
}
