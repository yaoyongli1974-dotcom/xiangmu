import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { OrganizationMembersPage } from '../pages/OrganizationMembersPage'
import {
  addOrganizationMember,
  createOrganizationPosition,
  listOrganizationMembers,
  listOrganizationPositions,
  listOrganizations,
} from '../api/organizations'
import { listTenantMemberships } from '../api/members'
import { renderWithProviders } from './utils'
import type { OrganizationMember, OrganizationPosition } from '../api/types'

vi.mock('../api/organizations', () => ({
  addOrganizationMember: vi.fn(),
  createOrganizationPosition: vi.fn(),
  listOrganizationMembers: vi.fn(),
  listOrganizationPositions: vi.fn(),
  listOrganizations: vi.fn(),
  updateOrganizationMember: vi.fn(),
}))

vi.mock('../api/members', () => ({
  listTenantMemberships: vi.fn(),
}))

const positions: OrganizationPosition[] = [
  {
    id: 'pos-1',
    tenant_id: '22222222-2222-4222-8222-222222222222',
    org_id: 'org-1',
    code: 'POS-SAFETY',
    name: '安全员',
    description: '现场安全管理',
    sort_no: 0,
    status: 'active',
    created_at: '2026-10-01T00:00:00Z',
  },
]

const members: OrganizationMember[] = [
  {
    id: 'mem-1',
    tenant_id: '22222222-2222-4222-8222-222222222222',
    org_id: 'org-1',
    org_name: '安全部',
    position_id: 'pos-1',
    position_name: '安全员',
    user_id: '11111111-1111-4111-8111-111111111111',
    email: 'admin@example.com',
    full_name: '测试管理员',
    employee_no: 'EMP001',
    title: '安全负责人',
    status: 'active',
    joined_at: '2026-10-01',
    left_at: null,
    created_at: '2026-10-01T00:00:00Z',
  },
]

const orgTree = [
  {
    id: 'org-1',
    tenant_id: '22222222-2222-4222-8222-222222222222',
    parent_id: null,
    code: 'SAFE',
    name: '安全部',
    path: '/SAFE',
    node_type: 'department',
    sort_no: 0,
    created_at: '2026-10-01T00:00:00Z',
    updated_at: null,
    deleted_at: null,
    children: [],
  },
]

const tenantMemberships = {
  items: [
    {
      id: 'mem-2',
      tenant_id: '22222222-2222-4222-8222-222222222222',
      user_id: '44444444-4444-4444-8444-444444444444',
      status: 'active',
      user: { id: '44444444-4444-4444-8444-444444444444', email: 'li@example.com', full_name: '李工', is_active: true },
      tenant: null,
      roles: [],
    },
  ],
  page: 1,
  page_size: 200,
  total: 1,
  total_pages: 1,
}

describe('OrganizationMembersPage', () => {
  beforeEach(() => {
    vi.mocked(listOrganizationPositions).mockResolvedValue(positions)
    vi.mocked(listOrganizationMembers).mockResolvedValue(members)
    vi.mocked(listOrganizations).mockResolvedValue(orgTree as never)
    vi.mocked(listTenantMemberships).mockResolvedValue(tenantMemberships as never)
    vi.mocked(addOrganizationMember).mockResolvedValue(members[0] as never)
    vi.mocked(createOrganizationPosition).mockResolvedValue(positions[0] as never)
  })

  it('renders positions and enterprise members', async () => {
    renderWithProviders(<OrganizationMembersPage />)

    expect(await screen.findByText('岗位列表')).toBeInTheDocument()
    expect(await screen.findByText('POS-SAFETY')).toBeInTheDocument()
    expect(screen.getByText('企业成员')).toBeInTheDocument()
    expect(screen.getByText('测试管理员')).toBeInTheDocument()
  })

  it('creates an enterprise member via the add-member form', async () => {
    renderWithProviders(<OrganizationMembersPage />)

    fireEvent.click(await screen.findByRole('button', { name: /添加成员/ }))
    expect(await screen.findByText('添加企业成员')).toBeInTheDocument()

    // pick the available tenant user
    fireEvent.mouseDown(screen.getByText('选择成员'))
    fireEvent.click(await screen.findByText('李工（li@example.com）'))
    // pick the org — wait for the dropdown option, then take the last match
    fireEvent.mouseDown(screen.getByText('选择部门/组织'))
    await waitFor(() => {
      expect(screen.getAllByText('安全部').length).toBeGreaterThan(1)
    })
    const orgOptions = screen.getAllByText('安全部')
    fireEvent.click(orgOptions[orgOptions.length - 1]!)

    fireEvent.click(screen.getByRole('button', { name: /^添加$/ }))

    await waitFor(() => {
      expect(addOrganizationMember).toHaveBeenCalledWith(
        expect.objectContaining({ user_id: '44444444-4444-4444-8444-444444444444', org_id: 'org-1' }),
      )
    })
  }, 20000)

  it(
    'creates a position via the position form',
    async () => {
      renderWithProviders(<OrganizationMembersPage />)

      fireEvent.click(await screen.findByRole('button', { name: /新建岗位/ }))
      // wait for the position modal submit button to confirm the dialog opened
      await screen.findByRole('button', { name: /^创建$/ })

      fireEvent.change(screen.getByPlaceholderText('例如：安全员'), {
        target: { value: '弱电工程师' },
      })
      fireEvent.change(screen.getByPlaceholderText('例如：POS-SAFETY'), {
        target: { value: 'POS-TECH' },
      })
      fireEvent.mouseDown(screen.getByText('选择部门/组织'))
      const posOrgOptions = await screen.findAllByText('安全部')
      fireEvent.click(posOrgOptions[posOrgOptions.length - 1]!)

      fireEvent.click(screen.getByRole('button', { name: /^创建$/ }))

      await waitFor(
        () => {
          expect(createOrganizationPosition).toHaveBeenCalledWith(
            expect.objectContaining({ code: 'POS-TECH', name: '弱电工程师', org_id: 'org-1' }),
          )
        },
        { timeout: 10000 },
      )
    },
    20000,
  )
})
