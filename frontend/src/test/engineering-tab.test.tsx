import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ProjectEngineeringTab } from '../pages/ProjectEngineeringTab'
import { renderWithProviders, makeAuthValue } from './utils'
import { createSystem, listSystems } from '../api/engineering'
import { listEquipment, listPoints, listRecords } from '../api/equipment'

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
  listEquipmentModels: vi.fn().mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 }),
  createEquipmentModel: vi.fn(),
  getEquipmentModel: vi.fn(),
  updateEquipmentModel: vi.fn(),
  deleteEquipmentModel: vi.fn(),
  listLocations: vi.fn().mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 }),
  createLocation: vi.fn(),
  getLocation: vi.fn(),
  updateLocation: vi.fn(),
  deleteLocation: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'

const systems = [
  {
    id: 'sys-1',
    tenant_id: '22222222-2222-4222-8222-222222222222',
    project_id: projectId,
    parent_id: null,
    code: 'ELV',
    name: '弱电系统',
    category: 'subsystem',
    path: 'ELV',
    sort_no: 0,
    description: null,
    status: 'active',
    created_at: '2026-01-01T00:00:00Z',
    children: [
      {
        id: 'sys-2',
        tenant_id: '22222222-2222-4222-8222-222222222222',
        project_id: projectId,
        parent_id: 'sys-1',
        code: 'CCTV',
        name: '视频监控',
        category: 'subsystem',
        path: 'ELV/CCTV',
        sort_no: 0,
        description: null,
        status: 'active',
        created_at: '2026-01-01T00:00:00Z',
        children: [],
      },
    ],
  },
]

const equipment = {
  items: [
    {
      id: 'eq-1',
      tenant_id: '22222222-2222-4222-8222-222222222222',
      project_id: projectId,
      system_id: 'sys-2',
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
      creator_user_id: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  ],
  page: 1,
  page_size: 100,
  total: 1,
}

const emptyPage = { items: [], page: 1, page_size: 100, total: 0 }

describe('ProjectEngineeringTab', () => {
  it('renders the system tree and equipment ledger', async () => {
    vi.mocked(listSystems).mockResolvedValue(systems as never)
    vi.mocked(listEquipment).mockResolvedValue(equipment as never)
    vi.mocked(listPoints).mockResolvedValue(emptyPage as never)
    vi.mocked(listRecords).mockResolvedValue(emptyPage as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    expect(await screen.findByText(/弱电系统（ELV）/)).toBeInTheDocument()
    expect(await screen.findByText('网络摄像机')).toBeInTheDocument()
    expect(screen.getByText('CAM-001')).toBeInTheDocument()
  }, 20000)

  it('creates an engineering system from the form', async () => {
    vi.mocked(listSystems).mockResolvedValue([] as never)
    vi.mocked(listEquipment).mockResolvedValue(emptyPage as never)
    vi.mocked(listPoints).mockResolvedValue(emptyPage as never)
    vi.mocked(listRecords).mockResolvedValue(emptyPage as never)
    vi.mocked(createSystem).mockResolvedValue(systems[0] as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />)

    fireEvent.click(await screen.findByRole('button', { name: /新建系统/ }))
    fireEvent.change(await screen.findByPlaceholderText('例如：视频监控系统'), {
      target: { value: '门禁系统' },
    })
    fireEvent.change(screen.getByPlaceholderText('例如：CCTV'), { target: { value: 'ACS' } })
    fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

    await waitFor(() => {
      expect(createSystem).toHaveBeenCalledWith(
        projectId,
        expect.objectContaining({ code: 'ACS', name: '门禁系统' }),
      )
    })
  }, 20000)

  it('hides management actions when the user lacks permission', async () => {
    vi.mocked(listSystems).mockResolvedValue(systems as never)
    vi.mocked(listEquipment).mockResolvedValue(equipment as never)
    vi.mocked(listPoints).mockResolvedValue(emptyPage as never)
    vi.mocked(listRecords).mockResolvedValue(emptyPage as never)

    renderWithProviders(<ProjectEngineeringTab projectId={projectId} />, {
      ...makeAuthValue(),
      hasPermission: (code: string) => code.endsWith('.read'),
    })

    expect(await screen.findByText(/弱电系统（ELV）/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /新建系统/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /登记设备/ })).not.toBeInTheDocument()
  }, 20000)
})
