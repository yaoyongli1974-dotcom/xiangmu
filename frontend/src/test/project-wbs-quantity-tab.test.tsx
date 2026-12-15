import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ProjectWbsQuantityTab } from '../pages/ProjectWbsQuantityTab'
import { renderWithProviders, makeAuthValue } from './utils'
import { createWbsNode, getWbsTree } from '../api/wbs'
import { listQuantities, listQuantityProgress, approveQuantity } from '../api/quantity'

vi.mock('../api/wbs', () => ({
  getWbsTree: vi.fn(),
  createWbsNode: vi.fn(),
  getWbsNode: vi.fn(),
  getWbsSubtree: vi.fn(),
  getWbsPath: vi.fn(),
  updateWbsNode: vi.fn(),
  moveWbsNode: vi.fn(),
  archiveWbsNode: vi.fn(),
  listWbsHistory: vi.fn(),
}))

vi.mock('../api/quantity', () => ({
  listQuantities: vi.fn(),
  createQuantity: vi.fn(),
  getQuantity: vi.fn(),
  updateQuantity: vi.fn(),
  approveQuantity: vi.fn(),
  listQuantityRevisions: vi.fn(),
  submitQuantityProgress: vi.fn(),
  listQuantityProgress: vi.fn(),
  confirmQuantityProgress: vi.fn(),
  rejectQuantityProgress: vi.fn(),
  cancelQuantityProgress: vi.fn(),
  listQuantityProgressHistory: vi.fn(),
  listQuantityTasks: vi.fn(),
  linkQuantityTask: vi.fn(),
  unlinkQuantityTask: vi.fn(),
}))

const projectId = '99999999-9999-4999-8999-999999999999'
const tenantId = '22222222-2222-4222-8222-222222222222'

const tree = [
  {
    id: 'w1',
    tenant_id: tenantId,
    project_id: projectId,
    parent_id: null,
    code: '1',
    name: '视频监控系统',
    node_type: 'system',
    description: null,
    sort_order: 0,
    status: 'active',
    version: 1,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    children: [],
  },
]

const quantityPage = {
  items: [
    {
      id: 'q1',
      tenant_id: tenantId,
      project_id: projectId,
      wbs_node_id: 'w1',
      code: 'Q-001',
      name: '桥架敷设',
      specification: '200x100',
      unit: 'm',
      planned_quantity: '100.0000',
      approved_quantity: null,
      completed_quantity: '0.0000',
      status: 'planned',
      version: 1,
      created_by: null,
      updated_by: null,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
}

const progressPage = { items: [], total: 0, page: 1, page_size: 10 }

describe('ProjectWbsQuantityTab', () => {
  it('renders WBS tree and quantity list', async () => {
    vi.mocked(getWbsTree).mockResolvedValue(tree as never)
    vi.mocked(listQuantities).mockResolvedValue(quantityPage as never)
    vi.mocked(listQuantityProgress).mockResolvedValue(progressPage as never)
    renderWithProviders(<ProjectWbsQuantityTab projectId={projectId} />)
    await waitFor(() => expect(screen.getByText('视频监控系统（1）')).toBeTruthy())
    fireEvent.click(screen.getByText('工程量'))
    await waitFor(() => expect(screen.getByText('Q-001')).toBeTruthy())
    expect(screen.getByText('桥架敷设')).toBeTruthy()
  })

  it('creates a WBS node via API', async () => {
    vi.mocked(getWbsTree).mockResolvedValue(tree as never)
    vi.mocked(listQuantities).mockResolvedValue(quantityPage as never)
    vi.mocked(listQuantityProgress).mockResolvedValue(progressPage as never)
    vi.mocked(createWbsNode).mockResolvedValue({} as never)
    renderWithProviders(<ProjectWbsQuantityTab projectId={projectId} />)
    await waitFor(() => expect(screen.getByRole('button', { name: /新建节点/ })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: /新建节点/ }))
    const dialog = await screen.findByRole('dialog', { name: '新建 WBS 节点' })
    fireEvent.change(dialog.querySelector('input[id$="code"]')!, { target: { value: '1.1' } })
    fireEvent.change(dialog.querySelector('input[id$="name"]')!, { target: { value: '1F大厅' } })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))
    await waitFor(() => expect(createWbsNode).toHaveBeenCalled())
    expect(vi.mocked(createWbsNode).mock.calls[0]?.[0]).toBe(projectId)
  })

  it('hides write actions for read-only permissions and approves quantity', async () => {
    vi.mocked(getWbsTree).mockResolvedValue(tree as never)
    vi.mocked(listQuantities).mockResolvedValue(quantityPage as never)
    vi.mocked(listQuantityProgress).mockResolvedValue(progressPage as never)
    vi.mocked(approveQuantity).mockResolvedValue({} as never)
    const auth = makeAuthValue({ hasPermission: (p: string) => p === 'wbs.read' || p === 'quantity.read' || p === 'quantity.approve' })
    renderWithProviders(<ProjectWbsQuantityTab projectId={projectId} />, auth)
    await waitFor(() => expect(screen.getByText('视频监控系统（1）')).toBeTruthy())
    expect(screen.queryByRole('button', { name: /新建节点/ })).toBeNull()
    fireEvent.click(screen.getByText('工程量'))
    await waitFor(() => expect(screen.getByText('Q-001')).toBeTruthy())
    expect(screen.queryByRole('button', { name: /新建工程量/ })).toBeNull()
    expect(screen.getByRole('button', { name: /批准/ })).toBeTruthy()
  })
})
