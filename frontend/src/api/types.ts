export type UUID = string

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
  next_cursor?: string | null
  has_more?: boolean
}

export interface ApiErrorPayload {
  code?: string
  message?: string
  request_id?: string
  details?: unknown
}

export interface User {
  id: UUID
  email: string
  full_name: string
  is_active: boolean
}

export interface Tenant {
  id: UUID
  code: string
  name: string
  status: string
  created_at?: string
}

export interface RoleSummary {
  id: UUID
  code: string
  name: string
  scope: 'tenant' | 'project' | string
  is_builtin: boolean
}

export interface Membership {
  id: UUID
  tenant_id: UUID
  user_id: UUID
  status: string
  user: User | null
  tenant: Tenant | null
  roles: RoleSummary[]
}

export interface AuthMe {
  user: User
  tenant: Tenant | null
  membership: Membership | null
  memberships: Membership[]
  permissions: string[]
  roles: string[]
}

export interface TokenPair {
  access_token: string
  refresh_token?: string | null
  token_type?: string
  expires_in?: number
  user_id?: UUID
  tenant_id?: UUID
  membership_id?: UUID
}

export interface LoginInput {
  email: string
  password: string
}

export interface TenantCreateInput {
  code: string
  name: string
}

export interface Organization {
  id: UUID
  tenant_id: UUID
  parent_id: UUID | null
  code: string
  name: string
  path: string
  node_type: string
  sort_no: number
  children: Organization[]
  version?: number
}

export interface OrganizationInput {
  parent_id?: UUID | null
  code: string
  name: string
  node_type?: string
  sort_no?: number
}

export type ProjectStatus = 'active' | 'paused' | 'completed' | 'archived' | string

export interface Project {
  id: UUID
  tenant_id?: UUID
  code: string
  biz_no?: string
  name: string
  status: ProjectStatus
  start_date: string | null
  end_date: string | null
  created_at?: string
  updated_at?: string
  member_count?: number
}

export interface ProjectCreateInput {
  code: string
  name: string
  status?: ProjectStatus
  start_date?: string | null
  end_date?: string | null
}

export interface ProjectMember {
  id: UUID
  project_id: UUID
  user_id: UUID
  user: User | null
  status: string
  roles: RoleSummary[]
  created_at?: string
}

export interface Permission {
  id: UUID
  code: string
  name: string
  description?: string | null
}

export interface Role extends RoleSummary {
  tenant_id?: UUID
  permissions: Permission[]
  permission_ids: UUID[]
}

export interface RoleCreateInput {
  code: string
  name: string
  scope: 'tenant' | 'project'
  permission_codes: string[]
}

export interface AuditEvent {
  id: number | string
  tenant_id?: UUID
  actor_user_id: UUID | null
  actor: User | null
  action: string
  resource_type: string
  resource_id: UUID | null
  result: string
  occurred_at: string
  request_id?: string | null
  source_ip?: string | null
  reason?: string | null
  metadata: Record<string, unknown>
}

export interface AuditFilters {
  action?: string
  actor?: string
  page?: number
  page_size?: number
}

export interface ListParams {
  page?: number
  page_size?: number
  q?: string
  status?: string
}
