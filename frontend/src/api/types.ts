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

export type ProjectStatus =
  | 'draft'
  | 'planned'
  | 'active'
  | 'suspended'
  | 'completed'
  | 'archived'
  | 'cancelled'
  | string

export interface Project {
  id: UUID
  tenant_id?: UUID
  code: string
  project_no?: string | null
  name: string
  status: ProjectStatus
  project_type?: string | null
  engineering_category?: string | null
  construction_unit?: string | null
  design_unit?: string | null
  supervision_unit?: string | null
  general_contractor?: string | null
  project_manager_id?: UUID | null
  address?: string | null
  contract_amount?: number | string | null
  start_date: string | null
  end_date: string | null
  planned_start_date?: string | null
  planned_end_date?: string | null
  actual_start_date?: string | null
  actual_end_date?: string | null
  description?: string | null
  creator_user_id?: UUID | null
  created_at?: string
  updated_at?: string
  member_count?: number
}

export interface ProjectCreateInput {
  code: string
  name: string
  project_no?: string | null
  project_type?: string | null
  engineering_category?: string | null
  construction_unit?: string | null
  design_unit?: string | null
  supervision_unit?: string | null
  general_contractor?: string | null
  project_manager_id?: UUID | null
  address?: string | null
  contract_amount?: number | string | null
  planned_start_date?: string | null
  planned_end_date?: string | null
  actual_start_date?: string | null
  actual_end_date?: string | null
  description?: string | null
}

export interface ProjectUpdateInput {
  project_no?: string | null
  name?: string
  project_type?: string | null
  engineering_category?: string | null
  construction_unit?: string | null
  design_unit?: string | null
  supervision_unit?: string | null
  general_contractor?: string | null
  project_manager_id?: UUID | null
  address?: string | null
  contract_amount?: number | string | null
  planned_start_date?: string | null
  planned_end_date?: string | null
  actual_start_date?: string | null
  actual_end_date?: string | null
  description?: string | null
}

export type ProjectParticipantRole =
  | 'manager'
  | 'tech'
  | 'construction'
  | 'safety'
  | 'quality'
  | 'document'
  | 'member'
  | 'viewer'

export interface ProjectParticipant {
  id: UUID
  project_id: UUID
  user_id: UUID | null
  role: string
  external_company: string | null
  external_contact: string | null
  status: string
  joined_at: string | null
  left_at: string | null
}

export interface ProjectParticipantInput {
  user_id?: UUID | null
  role: string
  external_company?: string | null
  external_contact?: string | null
}

export interface ProjectMilestone {
  id: UUID
  project_id: UUID
  code: string
  name: string
  description: string | null
  target_date: string | null
  actual_date: string | null
  progress: number
  status: string
  sort_no: number
  creator_user_id: UUID | null
}

export interface ProjectMilestoneInput {
  code: string
  name: string
  description?: string | null
  target_date?: string | null
  sort_no?: number
}

export interface ProjectMilestoneUpdateInput {
  name?: string
  description?: string | null
  target_date?: string | null
  actual_date?: string | null
  progress?: number
  sort_no?: number
}

export interface ProjectStatusHistory {
  id: UUID
  project_id: UUID
  from_status: string | null
  to_status: string
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export interface ProjectTransitionInput {
  to_status: string
  reason?: string | null
}

export interface StatusTransitionInput {
  to_status: string
  reason?: string | null
}

export interface StatusTransitionResult {
  object_type: string
  object_id: UUID
  from_status: string | null
  to_status: string
  status: string
}

export type TaskStatus = 'todo' | 'in_progress' | 'blocked' | 'completed' | 'cancelled' | string
export type TaskPriority = 'high' | 'medium' | 'low' | string

export interface Task {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  code: string
  name: string
  description: string | null
  assignee_user_id: UUID | null
  priority: TaskPriority
  status: TaskStatus
  progress: number
  start_date: string | null
  due_date: string | null
  completed_date: string | null
  blocked_reason: string | null
  parent_task_id: UUID | null
  creator_user_id: UUID | null
  dependencies: UUID[]
  created_at: string
  updated_at: string
}

export interface TaskCreateInput {
  code: string
  name: string
  description?: string | null
  assignee_user_id?: UUID | null
  priority?: string
  start_date?: string | null
  due_date?: string | null
  parent_task_id?: UUID | null
  dependencies?: UUID[]
}

export interface TaskUpdateInput {
  name?: string
  description?: string | null
  assignee_user_id?: UUID | null
  priority?: string
  start_date?: string | null
  due_date?: string | null
  progress?: number
  blocked_reason?: string | null
}

export interface TaskTransitionInput {
  to_status: string
  reason?: string | null
}

export type IssueStatus = 'open' | 'in_progress' | 'resolved' | 'closed' | string
export type IssueKind = 'issue' | 'risk' | string
export type IssueSeverity = 'critical' | 'high' | 'medium' | 'low' | string

export interface Issue {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  code: string
  title: string
  description: string | null
  kind: string
  category: string | null
  severity: string
  status: IssueStatus
  assignee_user_id: UUID | null
  task_id: UUID | null
  due_date: string | null
  resolved_date: string | null
  closed_date: string | null
  solution: string | null
  creator_user_id: UUID | null
  created_at: string
  updated_at: string
}

export interface IssueCreateInput {
  code: string
  title: string
  description?: string | null
  kind?: string
  category?: string | null
  severity?: string
  assignee_user_id?: UUID | null
  task_id?: UUID | null
  due_date?: string | null
}

export interface IssueUpdateInput {
  title?: string
  description?: string | null
  category?: string | null
  severity?: string | null
  assignee_user_id?: UUID | null
  task_id?: UUID | null
  due_date?: string | null
  solution?: string | null
}

export interface IssueTransitionInput {
  to_status: string
  reason?: string | null
  solution?: string | null
}

export interface TaskStatusHistory {
  id: UUID
  task_id: UUID
  from_status: string | null
  to_status: string
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export interface IssueStatusHistory {
  id: UUID
  issue_id: UUID
  from_status: string | null
  to_status: string
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export interface OrganizationPosition {
  id: UUID
  tenant_id: UUID
  org_id: UUID
  code: string
  name: string
  description: string | null
  sort_no: number
  status: string
  created_at: string
}

export interface OrganizationPositionInput {
  code: string
  name: string
  org_id: UUID
  description?: string | null
  sort_no?: number
}

export interface OrganizationMember {
  id: UUID
  tenant_id: UUID
  org_id: UUID
  org_name?: string | null
  position_id: UUID | null
  position_name?: string | null
  user_id: UUID
  email?: string | null
  full_name?: string | null
  employee_no: string | null
  title: string | null
  status: string
  joined_at: string | null
  left_at: string | null
  created_at: string
}

export interface OrganizationMemberInput {
  user_id: UUID
  org_id: UUID
  position_id?: UUID | null
  employee_no?: string | null
  title?: string | null
  joined_at?: string | null
}

export interface OrganizationMemberUpdateInput {
  org_id?: UUID | null
  position_id?: UUID | null
  title?: string | null
  status?: string | null
  left_at?: string | null
}

export interface WorkbenchSummary {
  total_projects: number
  active_projects: number
  completed_projects: number
  planned_projects: number
  draft_projects: number
  overdue_tasks: number
  my_open_tasks: number
  pending_issues: number
  my_open_issues: number
  overdue_issues: number
  upcoming_milestones: number
  upcoming_milestone_list: Array<{
    id: UUID
    name: string
    project_id: UUID
    project_name: string
    target_date: string | null
  }>
  recent_projects: Array<{
    id: UUID
    code: string
    name: string
    status: string
    updated_at: string
  }>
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

// ---- v0.3.0 engineering systems ----
export interface EngineeringSystem {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  parent_id: UUID | null
  code: string
  name: string
  category: string | null
  path: string
  sort_no: number
  description: string | null
  status: string
  created_at: string
  children?: EngineeringSystem[]
}

export interface EngineeringSystemInput {
  code: string
  name: string
  parent_id?: UUID | null
  category?: string | null
  description?: string | null
  sort_no?: number
}

export interface EngineeringSystemUpdateInput {
  name?: string
  category?: string | null
  description?: string | null
  sort_no?: number
}

// ---- v0.3.0 equipment / points / bindings / records ----
export type EquipmentCategory =
  | 'material'
  | 'equipment'
  | 'main_material'
  | 'auxiliary'
  | 'finished'
  | string

export interface Equipment {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  system_id: UUID | null
  code: string
  name: string
  category: string
  spec: string | null
  model: string | null
  brand: string | null
  unit: string | null
  quantity: number | string
  status: string
  remark: string | null
  creator_user_id: UUID | null
  created_at: string
  updated_at: string
}

export interface EquipmentCreateInput {
  code: string
  name: string
  system_id?: UUID | null
  category?: string
  spec?: string | null
  model?: string | null
  brand?: string | null
  unit?: string | null
  quantity?: number | string
  status?: string
  remark?: string | null
}

export interface EquipmentUpdateInput {
  name?: string
  system_id?: UUID | null
  category?: string
  spec?: string | null
  model?: string | null
  brand?: string | null
  unit?: string | null
  quantity?: number | string
  remark?: string | null
}

export interface EquipmentImportRow {
  code: string
  name: string
  system_code?: string | null
  category?: string
  spec?: string | null
  model?: string | null
  brand?: string | null
  unit?: string | null
  quantity?: number | string
}

export interface EquipmentImportResult {
  imported: number
  errors: Array<{ code?: string; message: string }> | string[]
}

export type PointStatus = 'open' | 'in_progress' | 'installed' | 'tested' | string

export interface LocationPoint {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  system_id: UUID | null
  code: string
  name: string
  floor: string | null
  area: string | null
  room: string | null
  location: string | null
  status: string
  remark: string | null
  created_at: string
}

export interface PointCreateInput {
  code: string
  name: string
  system_id?: UUID | null
  floor?: string | null
  area?: string | null
  room?: string | null
  location?: string | null
  status?: string
  remark?: string | null
}

export interface PointUpdateInput {
  name?: string
  system_id?: UUID | null
  floor?: string | null
  area?: string | null
  room?: string | null
  location?: string | null
  remark?: string | null
}

export interface PointImportRow {
  code: string
  name: string
  system_code?: string | null
  floor?: string | null
  area?: string | null
  room?: string | null
  location?: string | null
  status?: string
}

export interface PointImportResult {
  imported: number
  errors: Array<{ code?: string; message: string }> | string[]
}

export interface EquipmentPointBinding {
  id: UUID
  tenant_id: UUID
  equipment_id: UUID
  point_id: UUID
  quantity: number | string
  status: string
}

export interface BindingCreateInput {
  equipment_id: UUID
  point_id: UUID
  quantity?: number | string
}

export interface ConstructionRecord {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  point_id: UUID | null
  equipment_id: UUID | null
  task_id: UUID | null
  record_type: string
  content: string
  progress: number
  status: string
  recorded_by: UUID | null
  recorded_at: string
}

export interface ConstructionRecordCreateInput {
  content: string
  record_type?: string
  point_id?: UUID | null
  equipment_id?: UUID | null
  task_id?: UUID | null
  progress?: number
}

export interface ConstructionRecordUpdateInput {
  content?: string
  record_type?: string
  progress?: number
}
