import type {
  AuditEvent,
  AuthMe,
  Membership,
  Organization,
  Page,
  Permission,
  Project,
  ProjectMember,
  Role,
  RoleSummary,
  Tenant,
  User,
} from './types'

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function asRecord(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {}
}

export function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

export function asString(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null
}

export function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function asBoolean(value: unknown, fallback = false): boolean {
  return typeof value === 'boolean' ? value : fallback
}

function firstString(raw: Record<string, unknown>, keys: string[]): string | null {
  for (const key of keys) {
    const value = asString(raw[key])
    if (value) return value
  }
  return null
}

function idOf(raw: Record<string, unknown>, fallback = ''): string {
  return firstString(raw, ['id', 'uuid', 'value']) ?? fallback
}

export function normalizeTenant(raw: unknown): Tenant | null {
  const rec = asRecord(raw)
  const id = idOf(rec)
  const name = firstString(rec, ['name', 'display_name'])
  const code = firstString(rec, ['code', 'slug'])
  // Require a real tenant name/code; an arbitrary record with only an `id`
  // (for example a membership row) must not be mistaken for a tenant.
  if (!name && !code) return null
  return {
    id,
    code: code ?? id.slice(0, 8),
    name: name ?? code ?? '未知租户',
    status: firstString(rec, ['status']) ?? 'active',
    created_at: firstString(rec, ['created_at']) ?? undefined,
  }
}

export function normalizeUser(raw: unknown): User | null {
  const rec = asRecord(raw)
  const id = firstString(rec, ['id', 'user_id', 'uuid']) ?? ''
  const email = firstString(rec, ['email', 'login_name'])
  if (!id && !email) return null
  return {
    id,
    email: email ?? '',
    full_name: firstString(rec, ['full_name', 'display_name', 'name']) ?? email ?? '未知用户',
    is_active: rec.is_active === undefined ? true : asBoolean(rec.is_active, true),
  }
}

export function normalizeRoleSummary(raw: unknown): RoleSummary | null {
  if (typeof raw === 'string' && raw) {
    return { id: raw, code: raw, name: raw, scope: 'tenant', is_builtin: false }
  }
  const rec = asRecord(raw)
  const role = asRecord(rec.role)
  const source = Object.keys(role).length > 0 ? role : rec
  const id = idOf(source)
  const code = firstString(source, ['code']) ?? id
  if (!id && !code) return null
  return {
    id,
    code,
    name: firstString(source, ['name']) ?? code,
    scope: firstString(source, ['scope', 'scope_type']) ?? 'tenant',
    is_builtin: asBoolean(source.is_builtin, false),
  }
}

export function normalizePermission(raw: unknown): Permission | null {
  if (typeof raw === 'string' && raw) {
    return { id: raw, code: raw, name: raw }
  }
  const rec = asRecord(raw)
  const id = idOf(rec)
  const code = firstString(rec, ['code'])
  if (!id && !code) return null
  return {
    id,
    code: code ?? id,
    name: firstString(rec, ['name']) ?? code ?? id,
    description: firstString(rec, ['description']),
  }
}

function permissionCodes(raw: unknown): string[] {
  return asArray(raw)
    .map((item) => (typeof item === 'string' ? item : firstString(asRecord(item), ['code'])))
    .filter((item): item is string => Boolean(item))
}

function roleCodes(raw: unknown): string[] {
  return asArray(raw)
    .map((item) => (typeof item === 'string' ? item : firstString(asRecord(item), ['code'])))
    .filter((item): item is string => Boolean(item))
}

export function normalizeMembership(raw: unknown, fallbackUser: User | null): Membership | null {
  const rec = asRecord(raw)
  if (Object.keys(rec).length === 0) return null
  const nestedTenant = normalizeTenant(rec.tenant)
  const directTenant =
    normalizeTenant(rec) ?? (firstString(rec, ['tenant_id']) && firstString(rec, ['name']) ? normalizeTenant(rec) : null)
  const tenant = nestedTenant ?? directTenant
  const user = normalizeUser(rec.user) ?? normalizeUser(rec) ?? fallbackUser
  const id = idOf(rec) || `${tenant?.id ?? 'tenant'}:${user?.id ?? 'user'}`
  if (!tenant && !user) return null
  return {
    id,
    tenant_id: firstString(rec, ['tenant_id']) ?? tenant?.id ?? '',
    user_id: firstString(rec, ['user_id']) ?? user?.id ?? '',
    status: firstString(rec, ['status']) ?? 'active',
    user,
    tenant,
    roles: asArray(rec.roles ?? rec.membership_roles)
      .map(normalizeRoleSummary)
      .filter((role): role is RoleSummary => Boolean(role)),
  }
}

export function normalizeAuthMe(raw: unknown, knownTenants: Tenant[] = []): AuthMe {
  const rec = asRecord(raw)
  const user = normalizeUser(rec.user) ?? normalizeUser(rec)
  if (!user) {
    throw new Error('登录状态响应缺少用户信息')
  }

  const currentTenantId =
    firstString(rec, ['tenant_id', 'current_tenant_id']) ??
    firstString(asRecord(rec.tenant), ['id']) ??
    firstString(asRecord(rec.current_tenant), ['id'])
  const membershipId = firstString(rec, ['membership_id'])

  // Current API shape is flat: tenant_id/tenant_code/tenant_name. Also accept
  // nested tenant objects for forward/backward compatibility.
  const flatTenant =
    currentTenantId && (firstString(rec, ['tenant_name']) ?? firstString(rec, ['tenant_code']))
      ? {
          id: currentTenantId,
          code: firstString(rec, ['tenant_code']) ?? currentTenantId.slice(0, 8),
          name: firstString(rec, ['tenant_name']) ?? firstString(rec, ['tenant_code']) ?? '当前租户',
          status: 'active',
        }
      : null

  const rawMemberships = asArray(rec.memberships ?? rec.tenant_memberships ?? rec.tenants)
  const memberships = rawMemberships
    .map((item) => normalizeMembership(item, user))
    .filter((item): item is Membership => Boolean(item))

  const currentTenant =
    normalizeTenant(rec.tenant) ??
    normalizeTenant(rec.current_tenant) ??
    normalizeTenant(rec.current_tenant_detail) ??
    flatTenant ??
    memberships.find((item) => item.tenant?.id === currentTenantId)?.tenant ??
    null

  // Merge the tenant list returned by GET /tenants so the switcher has real
  // options even when /auth/me only returns the active tenant.
  for (const tenant of knownTenants) {
    if (memberships.some((item) => item.tenant_id === tenant.id)) continue
    const isCurrent = tenant.id === (currentTenant?.id ?? currentTenantId)
    memberships.push({
      id: isCurrent && membershipId ? membershipId : tenant.id,
      tenant_id: tenant.id,
      user_id: user.id,
      status: 'active',
      user,
      tenant,
      roles: [],
    })
  }

  if (currentTenant && !memberships.some((item) => item.tenant?.id === currentTenant.id)) {
    memberships.unshift({
      id: membershipId ?? currentTenant.id,
      tenant_id: currentTenant.id,
      user_id: user.id,
      status: 'active',
      user,
      tenant: currentTenant,
      roles: [],
    })
  }

  const permissionSource =
    rec.permissions ?? asRecord(rec.user).permissions ?? asRecord(rec.membership).permissions
  const permissions = Array.from(
    new Set([
      ...permissionCodes(permissionSource),
      ...asArray(rec.permission_codes).filter((item): item is string => typeof item === 'string'),
    ]),
  )
  const roles = Array.from(new Set(roleCodes(rec.roles ?? asRecord(rec.membership).roles)))

  const flatMembership =
    currentTenant && membershipId
      ? {
          id: membershipId,
          tenant_id: currentTenant.id,
          user_id: user.id,
          status: 'active',
          user,
          tenant: currentTenant,
          roles: roles.map((code) => ({ id: code, code, name: code, scope: 'tenant', is_builtin: false })),
        }
      : null

  const membership =
    normalizeMembership(rec.membership, user) ??
    flatMembership ??
    memberships.find((item) => item.tenant?.id === currentTenant?.id) ??
    null

  if (membership && membership.roles.length === 0 && roles.length > 0) {
    membership.roles = roles.map((code) => ({
      id: code,
      code,
      name: code,
      scope: 'tenant',
      is_builtin: false,
    }))
  }
  const listedMembership = memberships.find(
    (item) => item.tenant?.id === (currentTenant?.id ?? currentTenantId),
  )
  if (membership && listedMembership && listedMembership.roles.length === 0) {
    listedMembership.roles = membership.roles
  }

  return {
    user,
    tenant: currentTenant ?? membership?.tenant ?? null,
    membership,
    memberships,
    permissions,
    roles,
  }
}

export function normalizePage<T>(
  raw: unknown,
  normalizeItem: (value: unknown) => T | null,
  params: { page?: number; page_size?: number } = {},
): Page<T> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const rec = asRecord(raw)
  const rawItems = Array.isArray(raw) ? raw : asArray(rec.items ?? rec.data ?? rec.results)
  const items = rawItems
    .map(normalizeItem)
    .filter((item): item is T => item !== null)
  const total = asNumber(rec.total) ?? asNumber(rec.count)
  return {
    items,
    page: asNumber(rec.page) ?? page,
    page_size: asNumber(rec.page_size) ?? asNumber(rec.pageSize) ?? pageSize,
    total: total ?? items.length,
    next_cursor: firstString(rec, ['next_cursor']),
    has_more: rec.has_more === undefined ? undefined : asBoolean(rec.has_more),
  }
}

export function normalizeProject(raw: unknown): Project | null {
  const rec = asRecord(raw)
  const id = idOf(rec)
  const name = firstString(rec, ['name'])
  if (!id && !name) return null
  const amountRaw = rec.contract_amount
  return {
    id,
    code: firstString(rec, ['code', 'biz_no', 'number']) ?? id.slice(0, 8),
    project_no: firstString(rec, ['project_no']),
    name: name ?? '未命名项目',
    status: firstString(rec, ['status']) ?? 'draft',
    project_type: firstString(rec, ['project_type']),
    engineering_category: firstString(rec, ['engineering_category']),
    construction_unit: firstString(rec, ['construction_unit']),
    design_unit: firstString(rec, ['design_unit']),
    supervision_unit: firstString(rec, ['supervision_unit']),
    general_contractor: firstString(rec, ['general_contractor']),
    project_manager_id: firstString(rec, ['project_manager_id']),
    address: firstString(rec, ['address']),
    contract_amount:
      typeof amountRaw === 'number' || typeof amountRaw === 'string' ? amountRaw : null,
    start_date: firstString(rec, ['start_date']),
    end_date: firstString(rec, ['end_date']),
    planned_start_date: firstString(rec, ['planned_start_date']),
    planned_end_date: firstString(rec, ['planned_end_date']),
    actual_start_date: firstString(rec, ['actual_start_date']),
    actual_end_date: firstString(rec, ['actual_end_date']),
    description: firstString(rec, ['description']),
    creator_user_id: firstString(rec, ['creator_user_id']),
    created_at: firstString(rec, ['created_at']) ?? undefined,
    updated_at: firstString(rec, ['updated_at']) ?? undefined,
    member_count: asNumber(rec.member_count) ?? asNumber(rec.members_count) ?? undefined,
  }
}

export function normalizeProjectMember(raw: unknown): ProjectMember | null {
  const rec = asRecord(raw)
  const id = idOf(rec)
  const user = normalizeUser(rec.user) ?? normalizeUser(rec) ?? null
  if (!id && !user) return null
  const roles = asArray(rec.roles ?? rec.project_roles ?? rec.membership_roles)
    .map(normalizeRoleSummary)
    .filter((role): role is RoleSummary => Boolean(role))
  return {
    id,
    project_id: firstString(rec, ['project_id']) ?? '',
    user_id: firstString(rec, ['user_id']) ?? user?.id ?? '',
    user,
    status: firstString(rec, ['status']) ?? 'active',
    roles,
    created_at: firstString(rec, ['created_at']) ?? undefined,
  }
}

export function normalizeRole(raw: unknown): Role | null {
  const rec = asRecord(raw)
  const summary = normalizeRoleSummary(rec)
  if (!summary) return null
  const permissions = asArray(rec.permissions ?? rec.role_permissions)
    .map(normalizePermission)
    .filter((permission): permission is Permission => Boolean(permission))
  const permissionIds = Array.from(
    new Set([
      ...permissions.map((permission) => permission.id).filter(Boolean),
      ...asArray(rec.permission_ids).filter((item): item is string => typeof item === 'string'),
    ]),
  )
  return {
    ...summary,
    tenant_id: firstString(rec, ['tenant_id']) ?? undefined,
    permissions,
    permission_ids: permissionIds,
  }
}

export function normalizeOrganization(raw: unknown): Organization | null {
  const rec = asRecord(raw)
  const id = idOf(rec)
  const name = firstString(rec, ['name'])
  if (!id && !name) return null
  return {
    id,
    tenant_id: firstString(rec, ['tenant_id']) ?? '',
    parent_id: firstString(rec, ['parent_id']),
    code: firstString(rec, ['code']) ?? id.slice(0, 8),
    name: name ?? '未命名组织',
    path: firstString(rec, ['path']) ?? '',
    node_type: firstString(rec, ['node_type']) ?? 'department',
    sort_no: asNumber(rec.sort_no) ?? 0,
    children: [],
  }
}

/** Builds a stable tree from either nested payloads or a flat parent_id list. */
export function buildOrganizationTree(raw: unknown): Organization[] {
  const rec = asRecord(raw)
  const rootsSource = Array.isArray(raw)
    ? raw
    : asArray(rec.items ?? rec.data ?? rec.organizations ?? rec.tree)

  const flat: Organization[] = []
  const visit = (value: unknown): void => {
    const node = normalizeOrganization(value)
    if (!node) return
    const children = asArray(asRecord(value).children)
    flat.push(node)
    for (const child of children) {
      visit(child)
    }
  }
  for (const item of rootsSource) {
    visit(item)
  }

  const byId = new Map<string, Organization>()
  for (const node of flat) {
    node.children = []
    byId.set(node.id, node)
  }
  const roots: Organization[] = []
  for (const node of flat) {
    if (node.parent_id && byId.has(node.parent_id)) {
      byId.get(node.parent_id)?.children.push(node)
    } else {
      roots.push(node)
    }
  }
  const sortNodes = (nodes: Organization[]): void => {
    nodes.sort((a, b) => a.sort_no - b.sort_no || a.name.localeCompare(b.name, 'zh-CN'))
    nodes.forEach((node) => sortNodes(node.children))
  }
  sortNodes(roots)
  return roots
}

export function normalizeAuditEvent(raw: unknown): AuditEvent | null {
  const rec = asRecord(raw)
  const id = rec.id
  if (typeof id !== 'number' && typeof id !== 'string') return null
  const actor = normalizeUser(rec.actor ?? rec.actor_user)
  const metadata = asRecord(rec.metadata ?? rec.event_metadata)
  return {
    id,
    actor_user_id: firstString(rec, ['actor_user_id']) ?? actor?.id ?? null,
    actor,
    action: firstString(rec, ['action']) ?? 'unknown',
    resource_type: firstString(rec, ['resource_type']) ?? '-',
    resource_id: firstString(rec, ['resource_id']),
    result: firstString(rec, ['result']) ?? 'success',
    occurred_at: firstString(rec, ['occurred_at', 'created_at']) ?? '',
    request_id: firstString(rec, ['request_id']),
    source_ip: firstString(rec, ['source_ip']),
    reason: firstString(rec, ['reason']),
    metadata,
  }
}
