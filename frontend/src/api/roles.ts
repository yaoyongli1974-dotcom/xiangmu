import { get, post } from './client'
import { normalizePage, normalizePermission, normalizeRole } from './normalize'
import type { Page, Permission, Role, RoleCreateInput } from './types'

export async function listRoles(params: { page?: number; page_size?: number } = {}): Promise<Page<Role>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 100
  const raw = await get<unknown>('/roles', { page, page_size: pageSize })
  return normalizePage(raw, normalizeRole, { page, page_size: pageSize })
}

export async function listPermissions(): Promise<Page<Permission>> {
  const raw = await get<unknown>('/permissions', { page: 1, page_size: 500 })
  return normalizePage(raw, normalizePermission, { page: 1, page_size: 500 })
}

export async function createRole(input: RoleCreateInput): Promise<Role> {
  const raw = await post<unknown>('/roles', input)
  const normalized = normalizeRole(raw)
  if (!normalized) {
    throw new Error('角色创建响应格式不正确')
  }
  return normalized
}
