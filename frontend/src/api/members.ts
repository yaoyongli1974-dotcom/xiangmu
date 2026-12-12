import { get } from './client'
import { normalizeMembership, normalizePage } from './normalize'
import type { Membership, Page } from './types'

/**
 * Tenant membership list (used by the project member picker and dashboard
 * member count). The endpoint is tenant-scoped by the server.
 */
export async function listTenantMemberships(
  tenantId: string,
  params: { page?: number; page_size?: number } = {},
): Promise<Page<Membership>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 200
  const raw = await get<unknown>(`/tenants/${tenantId}/memberships`)
  return normalizePage(raw, (item) => normalizeMembership(item, null), {
    page,
    page_size: pageSize,
  })
}
