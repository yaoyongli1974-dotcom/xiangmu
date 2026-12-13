import { del, get, patch, post } from './client'
import { buildOrganizationTree, normalizeOrganization } from './normalize'
import type {
  Organization,
  OrganizationInput,
  OrganizationMember,
  OrganizationMemberInput,
  OrganizationMemberUpdateInput,
  OrganizationPosition,
  OrganizationPositionInput,
} from './types'

export async function listOrganizations(): Promise<Organization[]> {
  const raw = await get<unknown>('/organizations')
  return buildOrganizationTree(raw)
}

export async function createOrganization(input: OrganizationInput): Promise<Organization> {
  const raw = await post<unknown>('/organizations', input)
  return normalizeOrganization(raw) ?? { ...input, id: '', tenant_id: '', parent_id: input.parent_id ?? null, path: '', node_type: input.node_type ?? 'department', sort_no: input.sort_no ?? 0, children: [] }
}

export async function updateOrganization(
  id: string,
  input: { name?: string; node_type?: string; sort_no?: number },
): Promise<Organization> {
  const raw = await patch<unknown>(`/organizations/${id}`, input)
  return normalizeOrganization(raw) ?? { id, tenant_id: '', parent_id: null, code: '', name: '', path: '', node_type: 'department', sort_no: 0, children: [] }
}

export async function listOrganizationPositions(): Promise<OrganizationPosition[]> {
  return get<OrganizationPosition[]>('/organizations/departments/positions')
}

export async function createOrganizationPosition(
  input: OrganizationPositionInput,
): Promise<OrganizationPosition> {
  return post<OrganizationPosition>('/organizations/departments/positions', input)
}

export async function updateOrganizationPosition(
  id: string,
  input: { name?: string; description?: string | null; sort_no?: number },
): Promise<OrganizationPosition> {
  return patch<OrganizationPosition>(`/organizations/departments/positions/${id}`, input)
}

export async function listOrganizationMembers(): Promise<OrganizationMember[]> {
  return get<OrganizationMember[]>('/organizations/members')
}

export async function addOrganizationMember(
  input: OrganizationMemberInput,
): Promise<OrganizationMember> {
  return post<OrganizationMember>('/organizations/members', input)
}

export async function updateOrganizationMember(
  id: string,
  input: OrganizationMemberUpdateInput,
): Promise<OrganizationMember> {
  return patch<OrganizationMember>(`/organizations/members/${id}`, input)
}

export async function deleteOrganization(id: string): Promise<void> {
  await del<void>(`/organizations/${id}`)
}
