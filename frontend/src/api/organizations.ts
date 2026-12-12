import { del, get, patch, post } from './client'
import { buildOrganizationTree, normalizeOrganization } from './normalize'
import type { Organization, OrganizationInput } from './types'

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

export async function deleteOrganization(id: string): Promise<void> {
  await del<void>(`/organizations/${id}`)
}
