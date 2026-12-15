import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ProjectEngineeringTab } from '../pages/ProjectEngineeringTab'
import { ApiError } from '../api/client'
import { renderWithProviders, makeAuthValue } from './utils'
import { listSystems } from '../api/engineering'
import { createEquipment, createPoint, listEquipment, listPoints, listRecords } from '../api/equipment'
import {
  createEquipmentModel,
  createLocation,
  deleteEquipmentModel,
  deleteLocation,
  listEquipmentModels,
  listLocations,
} from '../api/masterdata'

vi.mock('../api/engineering', () => ({
  createSystem: vi.fn(),
  listSystems: vi.fn(),
  updateSystem: vi.fn(),
  deleteSystem: vi.fn(),
}))

vi.mock('../api/equipment', () => ({
  addBinding: vi.fn(),
  removeBinding: vi.fn(),
  listBindings: vi.fn(),
  createEquipment: vi.fn(),
  listEquipment: vi.fn(),
  createPoint: vi.fn(),
  listPoints: vi.fn(),
  createRecord: vi.fn(),
  listRecords: vi.fn(),
  updateRecord: vi.fn(),
  transitionRecord: vi.fn(),
}))

vi.mock('../api/masterdata', () => ({
  listEquipmentModels: vi.fn(),
  createEquipmentModel: vi.fn(),
  getEquipmentModel: vi.fn(),
  updateEquipmentModel: vi.fn(),
  deleteEquipmentModel: vi.fn(),
  listLocations: vi.fn(),
  createLocation: vi.fn(),
  getLocation: vi.fn(),
  updateLocation: vi.fn(),
  deleteLocation: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'
const tenantId = '22222222-2222-4222-8222-222222222222'

const emptyPage = { items: [], page: 1, page_size: 100, total: 0 }

const equipmentModel = {
  id: 'model-1',
  tenant_id: tenantId,
  project_id: projectId,
  code: 'IPC-4K',
  name: '4K网络摄像机',
  manufacturer: '海康威视',
  model_code: 'DS-2CD7',
  category: 'equipment',
  spec: '400万',
  interfaces: 'RJ45',
  capabilities: 'PoE',
  spec_version: 'v1.0',
  status: 'active',
  remark: null,
  creator_user_id: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const modelPage = { items: [equipmentModel], page: 1, page_size: 100, total: 1 }

const building = {
  id: 'loc-1',
  tenant_id: tenantId,
  project_id: projectId,
  parent_id: null,
  code: 'B1',
  name: '1号楼',
  location_type: 'building',
  path: 'B1',
  sort_no: 0,
  status: 'active',
  remark: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const room = {
  id: 'loc-2',
  tenant_id: tenantId,
  project_id: projectId,
  parent_id: 'loc-1',
  code: 'R101',
  name: '弱电机房',
  location_type: 'equipment_room',
  path: 'B1/F1/R101',
  sort_no: 0,
  status: 'active',
  remark: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const locationPage = { items: [building, room], page: 1, page_size: 100, total: 2 }

const equipment = {
  items: [
    {
      id: 'eq-1',
      tenant_id: tenantId,
      project_id: projectId,
      system_id: null,
      code: 'CAM-001',
      name: '网络摄像机',
      category: 'equipment',
      spec: '400万',
      model: 'IPC',
      brand: 'Hik',
      unit: '台',
      quantity: 10,
      status: 'planned',
      remark: null,
      model_id: 'model-1',
      creator_user_id: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  ],
  page: 1,
  page_size: 100,
  total: 1,
}

const point = {
  id: 'pt-1',
  tenant_id: tenantId,
  project_id: projectId,
  system_id: null,
  code: 'P-CCTV-001',
  name: '东门入口摄像机',
  floor: null,
  area: null,
  room: null,
  location: null,
  status: 'open',
  remark: null,
  location_id: 'loc-2',
  created_at: '2026-01-01T00:00:00Z',
}

const pointPage = { items: [point], page: 1, page_size: 100, total: 1 }

function mockBaseQueries() {
  vi.mocked(listSystems).mockResolvedValue([] as never)
  vi.mocked(listEquipment).mockResolvedValue(emptyPage as never)
  vi.mocked(listPoints).mockResolvedValue(emptyPage as never)
  vi.mocked(listRecords).mockResolvedValue(emptyPage as never)
  vi.mocked(listEquipmentModels).mockResolvedValue(emptyPage as never)
  vi.mocked(listLocations).mockResolvedValue(emptyPage as never)
}

describe('ProjectEngineeringTab master data', () => {
  it('renders equipment model and location sections when the permissions are present', async () => {
    mockBaseQueries()
    vi.mocked(listEquipmentModels).mockResolvedValue(modelPage as never)
    vi.mocked(listLocations).mockResolvedValue(locationPage as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    expect(await screen.findByText('设备型号')).toBeInTheDocument()
    expect(await screen.findByText('4K网络摄像机')).toBeInTheDocument()
    expect(screen.getByText('DS-2CD7')).toBeInTheDocument()
    expect(screen.getByText('位置层级')).toBeInTheDocument()
    expect(screen.getByText('B1/F1/R101')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /新建设备型号/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /新建位置/ })).toBeInTheDocument()
  }, 20000)

  it('hides the master-data sections when the read permissions are absent', async () => {
    vi.mocked(listSystems).mockResolvedValue([] as never)
    vi.mocked(listEquipment).mockResolvedValue(emptyPage as never)
    vi.mocked(listPoints).mockResolvedValue(emptyPage as never)
    vi.mocked(listRecords).mockResolvedValue(emptyPage as never)
    vi.mocked(listEquipmentModels).mockClear()
    vi.mocked(listLocations).mockClear()

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) =>
        code.endsWith('.read') &&
        code !== 'equipment.model.read' &&
        code !== 'location.read',
    })

    expect(await screen.findByText('工程系统')).toBeInTheDocument()
    expect(screen.queryByText('设备型号')).not.toBeInTheDocument()
    expect(screen.queryByText('位置层级')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建设备型号/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建位置/ })).not.toBeInTheDocument()
    expect(listEquipmentModels).not.toHaveBeenCalled()
    expect(listLocations).not.toHaveBeenCalled()
  }, 20000)

  it('hides master-data create/delete actions when only read permission is present', async () => {
    mockBaseQueries()
    vi.mocked(listEquipmentModels).mockResolvedValue(modelPage as never)
    vi.mocked(listLocations).mockResolvedValue(locationPage as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) => code.endsWith('.read'),
    })

    expect(await screen.findByText('4K网络摄像机')).toBeInTheDocument()
    expect(screen.getByText('B1/F1/R101')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建设备型号/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建位置/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^编辑$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^删除$/ })).not.toBeInTheDocument()
  }, 20000)

  it('creates an equipment model from the form and refreshes the list', async () => {
    mockBaseQueries()
    vi.mocked(createEquipmentModel).mockResolvedValue(equipmentModel as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /新建设备型号/ }))
    fireEvent.change(await screen.findByPlaceholderText('例如：4K网络摄像机'), {
      target: { value: '4K网络摄像机' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：IPC-4K'), { target: { value: 'IPC-4K' } })
    fireEvent.change(screen.getByPlaceholderText('例如：海康威视'), { target: { value: '海康威视' } })
    fireEvent.change(screen.getByPlaceholderText('例如：DS-2CD7'), { target: { value: 'DS-2CD7' } })
    fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

    await waitFor(() => {
      expect(createEquipmentModel).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({
          code: 'IPC-4K',
          name: '4K网络摄像机',
          manufacturer: '海康威视',
          model_code: 'DS-2CD7',
          category: 'equipment',
        }),
      )
    })
    await waitFor(() => {
      expect(listEquipmentModels).toHaveBeenCalledTimes(2)
    })
  }, 20000)

  it('creates a location with a parent_id', async () => {
    mockBaseQueries()
    vi.mocked(listLocations).mockResolvedValue({ items: [building], page: 1, page_size: 100, total: 1 } as never)
    vi.mocked(createLocation).mockResolvedValue(room as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /新建位置/ }))
    fireEvent.change(await screen.findByPlaceholderText('例如：1层设备机房'), {
      target: { value: '弱电机房' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：F1-EQ-01'), { target: { value: 'R101' } })
    fireEvent.mouseDown(screen.getByLabelText('上级位置'))
    fireEvent.click(await screen.findByTitle('B1'))
    fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

    await waitFor(() => {
      expect(createLocation).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({
          code: 'R101',
          name: '弱电机房',
          parent_id: 'loc-1',
          location_type: 'building',
        }),
      )
    })
    await waitFor(() => {
      expect(listLocations).toHaveBeenCalledTimes(2)
    })
  }, 20000)

  it('submits model_id when a model is selected in the equipment form', async () => {
    mockBaseQueries()
    vi.mocked(listEquipmentModels).mockResolvedValue(modelPage as never)
    vi.mocked(createEquipment).mockResolvedValue(equipment.items[0] as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /登记设备/ }))
    fireEvent.change(await screen.findByPlaceholderText('例如：网络高清摄像机'), {
      target: { value: '网络摄像机' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：CAM-001'), { target: { value: 'CAM-001' } })
    fireEvent.mouseDown(screen.getByLabelText('设备型号'))
    fireEvent.click(await screen.findByTitle('4K网络摄像机（海康威视）'))
    fireEvent.click(screen.getByRole('button', { name: /^登记$/ }))

    await waitFor(() => {
      expect(createEquipment).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({ code: 'CAM-001', name: '网络摄像机', model_id: 'model-1' }),
      )
    })
  }, 20000)

  it('submits location_id when a location is selected in the point form', async () => {
    mockBaseQueries()
    vi.mocked(listLocations).mockResolvedValue(locationPage as never)
    vi.mocked(createPoint).mockResolvedValue(point as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('tab', { name: '点位' }))
    fireEvent.click(await screen.findByRole('button', { name: /新建点位/ }))
    fireEvent.change(await screen.findByPlaceholderText('例如：东门入口摄像机'), {
      target: { value: '东门入口摄像机' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：P-CCTV-001'), { target: { value: 'P-CCTV-001' } })
    fireEvent.mouseDown(screen.getByLabelText('所属位置'))
    fireEvent.click(await screen.findByTitle('B1/F1/R101'))
    fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

    await waitFor(() => {
      expect(createPoint).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({ code: 'P-CCTV-001', name: '东门入口摄像机', location_id: 'loc-2' }),
      )
    })
  }, 20000)

  it('shows the selected model_code on equipment rows and the location path on point rows', async () => {
    mockBaseQueries()
    vi.mocked(listEquipmentModels).mockResolvedValue(modelPage as never)
    vi.mocked(listEquipment).mockResolvedValue(equipment as never)
    vi.mocked(listLocations).mockResolvedValue(locationPage as never)
    vi.mocked(listPoints).mockResolvedValue(pointPage as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    expect(await screen.findByText('CAM-001')).toBeInTheDocument()
    // Both the model row and the equipment row show the model_code.
    expect(screen.getAllByText('DS-2CD7')).toHaveLength(2)
    fireEvent.click(await screen.findByRole('tab', { name: '点位' }))
    expect(await screen.findByText('东门入口摄像机')).toBeInTheDocument()
    // Both the location row and the point row show the materialised path.
    expect(screen.getAllByText('B1/F1/R101')).toHaveLength(2)
  }, 20000)

  it('surfaces the friendly message for equipment_model_in_use when deleting a model', async () => {
    mockBaseQueries()
    vi.mocked(listEquipmentModels).mockResolvedValue(modelPage as never)
    vi.mocked(deleteEquipmentModel).mockRejectedValue(
      new ApiError({ status: 409, code: 'equipment_model_in_use', message: 'model in use' }),
    )

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    const modelCard = (await screen.findByText('设备型号')).closest('.ant-card') as HTMLElement
    await waitFor(() => {
      expect(within(modelCard).getByRole('button', { name: /删\s*除/ })).toBeInTheDocument()
    })
    fireEvent.click(within(modelCard).getByRole('button', { name: /删\s*除/ }))
    fireEvent.click(await screen.findByRole('button', { name: /^确定$/ }))

    expect(await screen.findByText(/该设备型号已被设备引用，无法删除/)).toBeInTheDocument()
  }, 30000)

  it('surfaces the friendly message for location_has_children when deleting a location', async () => {
    mockBaseQueries()
    vi.mocked(listLocations).mockResolvedValue(locationPage as never)
    vi.mocked(deleteLocation).mockRejectedValue(
      new ApiError({ status: 409, code: 'location_has_children', message: 'has children' }),
    )

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    const locationCard = (await screen.findByText('位置层级')).closest('.ant-card') as HTMLElement
    await waitFor(() => {
      expect(within(locationCard).getAllByRole('button', { name: /删\s*除/ })).toHaveLength(2)
    })
    // Location rows are sorted by path: B1 (loc-1) is first.
    fireEvent.click(within(locationCard).getAllByRole('button', { name: /删\s*除/ })[0]!)
    fireEvent.click(await screen.findByRole('button', { name: /^确定$/ }))

    expect(await screen.findByText(/该位置存在子节点，无法删除/)).toBeInTheDocument()
  }, 30000)
})
