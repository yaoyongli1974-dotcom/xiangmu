import { get, post } from './client'
import { normalizePage, normalizeTenant } from './normalize'
import type { Page, Tenant, TenantCreateInput } from './types'

export async function listTenants(params: { page?: number; page_size?: number } = {}): Promise<Page<Tenant>> {
  const raw = await get<unknown>('/tenants', {
    page: params.page ?? 1,
    page_size: params.page_size ?? 50,
  })
  return normalizePage(raw, normalizeTenant, params)
}

export async function createTenant(input: TenantCreateInput): Promise<Tenant> {
  const raw = await post<unknown>('/tenants', input)
  return normalizeTenant(raw) ?? { id: '', code: input.code, name: input.name, status: 'active' }
}
