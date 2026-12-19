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
  wbs_node_id: UUID | null
  task_type: string
  system_id: UUID | null
  point_id: UUID | null
  reviewer_user_id: UUID | null
  planned_start_at: string | null
  planned_end_at: string | null
  actual_start_at: string | null
  actual_end_at: string | null
  submitted_at: string | null
  updated_by_user_id: UUID | null
  version: number
  is_overdue: boolean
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
  wbs_node_id?: UUID | null
  task_type?: string
  system_id?: UUID | null
  point_id?: UUID | null
  reviewer_user_id?: UUID | null
  planned_start_at?: string | null
  planned_end_at?: string | null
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
  task_type?: string
  system_id?: UUID | null
  point_id?: UUID | null
  reviewer_user_id?: UUID | null
  planned_start_at?: string | null
  planned_end_at?: string | null
  wbs_node_id?: UUID | null
  version?: number
}

export interface TaskTransitionInput {
  to_status: string
  reason?: string | null
  version?: number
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
  issue_type: string
  severity: string
  status: IssueStatus
  location: string | null
  assignee_user_id: UUID | null
  reported_by_user_id: UUID | null
  task_id: UUID | null
  construction_record_id: UUID | null
  discovered_at: string | null
  due_date: string | null
  rectification_deadline: string | null
  resolved_date: string | null
  closed_date: string | null
  acceptance_result: string | null
  solution: string | null
  current_rectification_id: UUID | null
  current_reinspection_id: UUID | null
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
  construction_record_id?: UUID | null
  issue_type?: string
  location?: string | null
  due_date?: string | null
  rectification_deadline?: string | null
  discovered_at?: string | null
}

export interface IssueUpdateInput {
  title?: string
  description?: string | null
  category?: string | null
  severity?: string | null
  issue_type?: string
  location?: string | null
  assignee_user_id?: UUID | null
  task_id?: UUID | null
  construction_record_id?: UUID | null
  due_date?: string | null
  rectification_deadline?: string | null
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
  model_id: UUID | null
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
  model_id?: UUID | null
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
  model_id?: UUID | null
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
  location_id: UUID | null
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
  location_id?: UUID | null
}

export interface PointUpdateInput {
  name?: string
  system_id?: UUID | null
  floor?: string | null
  area?: string | null
  room?: string | null
  location?: string | null
  remark?: string | null
  location_id?: UUID | null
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
  record_code: string | null
  record_date: string | null
  construction_location: string | null
  content: string
  work_quantity: string | null
  quantity_unit: string | null
  personnel_summary: string | null
  equipment_summary: string | null
  weather: string | null
  notes: string | null
  record_type: string
  progress: number
  status: string
  submitted_by_user_id: UUID | null
  submitted_at: string | null
  reviewed_by_user_id: UUID | null
  reviewed_at: string | null
  version: number
  recorded_by: UUID | null
  recorded_at: string
  created_at: string
  updated_at: string
}

export interface ConstructionRecordCreateInput {
  content: string
  record_code?: string
  record_date?: string
  construction_location?: string
  work_quantity?: string | number
  quantity_unit?: string
  personnel_summary?: string
  equipment_summary?: string
  weather?: string
  notes?: string
  record_type?: string
  point_id?: UUID | null
  equipment_id?: UUID | null
  task_id?: UUID | null
  progress?: number
}

export interface ConstructionRecordUpdateInput {
  content?: string
  record_code?: string
  record_date?: string
  construction_location?: string
  work_quantity?: string | number
  quantity_unit?: string
  personnel_summary?: string
  equipment_summary?: string
  weather?: string
  notes?: string
  record_type?: string
  progress?: number
  version?: number
}

export interface IssueRectification {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  issue_id: UUID
  seq: number
  description: string
  evidence_note: string | null
  rectifier_user_id: UUID | null
  submitted_at: string
  created_by_user_id: UUID | null
  created_at: string
}

export interface IssueReinspection {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  issue_id: UUID
  rectification_id: UUID
  result: 'passed' | 'rejected' | string
  opinion: string | null
  reject_reason: string | null
  inspector_user_id: UUID | null
  inspected_at: string
  created_at: string
}

export interface EvidenceAttachment {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  entity_type: string
  entity_id: UUID
  file_id: UUID
  evidence_kind: string
  note: string | null
  uploaded_by_user_id: UUID | null
  created_at: string
  file_name: string
  content_type: string
  size_bytes: number
  file_status?: string
  file_accessible?: boolean
}

export interface ProjectExecutionSummary {
  project_id: UUID
  project_name: string
  project_status: string
  tasks: {
    total: number
    pending: number
    in_progress: number
    submitted_for_review: number
    completed: number
    cancelled: number
    overdue: number
  }
  issues: {
    total: number
    awaiting_rectification: number
    awaiting_reinspection: number
    accepted: number
    closed: number
    overdue_rectification: number
  }
  records: { total: number; confirmed: number }
  recent_records: Array<{
    id: UUID
    record_code: string | null
    record_date: string | null
    status: string
    task_id: UUID | null
    construction_location: string | null
    created_at: string
  }>
  recent_issues: Array<{
    id: UUID
    code: string
    title: string
    status: string
    severity: string
    rectification_deadline: string | null
  }>
}

// ---- v0.5.0 WBS / 工程量 / 执行工作台 / GC ----
export type WbsNodeType = 'phase' | 'building' | 'floor' | 'area' | 'work_package' | 'other' | string
export type WbsNodeStatus = 'active' | 'archived' | string

export interface WbsNode {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  parent_id: UUID | null
  code: string
  name: string
  node_type: WbsNodeType
  description: string | null
  sort_order: number
  status: WbsNodeStatus
  version: number
  created_at: string
  updated_at: string
}

export interface WbsTreeNode extends WbsNode {
  children: WbsTreeNode[]
}

export interface WbsNodeInput {
  parent_id?: UUID | null
  code: string
  name: string
  node_type?: WbsNodeType
  description?: string | null
  sort_order?: number
}

export interface WbsNodeUpdateInput {
  name?: string
  description?: string | null
  sort_order?: number
  version?: number
}

export interface WbsMoveInput {
  parent_id: UUID | null
  version?: number
  reason?: string | null
}

export interface WbsHistoryItem {
  id: UUID
  node_id: UUID
  action: string
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export type QuantityStatus = 'planned' | 'approved' | 'archived' | string

export interface QuantityItem {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  wbs_node_id: UUID | null
  code: string
  name: string
  specification: string | null
  unit: string
  planned_quantity: string
  approved_quantity: string | null
  completed_quantity: string
  status: QuantityStatus
  version: number
  created_by: UUID | null
  updated_by: UUID | null
  created_at: string
  updated_at: string
}

export interface QuantityItemInput {
  wbs_node_id?: UUID | null
  code: string
  name: string
  specification?: string | null
  unit: string
  planned_quantity: string | number
}

export interface QuantityItemUpdateInput {
  name?: string
  specification?: string | null
  unit?: string
  planned_quantity?: string | number
  wbs_node_id?: UUID | null
  version?: number
  reason?: string | null
}

export interface QuantityRevision {
  id: UUID
  quantity_id: UUID
  seq: number
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export type QuantityProgressStatus = 'declared' | 'confirmed' | 'rejected' | 'cancelled' | string

export interface QuantityProgressEntry {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  quantity_id: UUID
  task_id: UUID | null
  entry_no: string
  quantity: string
  status: QuantityProgressStatus
  note: string | null
  submitted_by: UUID | null
  submitted_at: string
  reviewed_by: UUID | null
  reviewed_at: string | null
  version: number
  created_at: string
  updated_at: string
}

export interface QuantityProgressHistory {
  id: UUID
  entry_id: UUID
  from_status: string | null
  to_status: string
  note: string | null
  actor_user_id: UUID | null
  created_at: string
}

export interface ProjectExecutionWorkbench {
  project: { id: UUID; code: string; name: string; status: string; planned_start: string | null; planned_end: string | null; actual_start: string | null; actual_end: string | null; delay_days: number }
  wbs: { active_nodes: number; tasks_without_wbs: number }
  tasks: { total: number; completed: number; in_progress: number; blocked: number; submitted_for_review: number; overdue: number; completion_rate: number }
  quantities: { total: number; approved_quantity: string; completed_quantity: string; completion_rate: number; pending_entries: number; planned_over_approved: boolean }
  records: { pending: number; confirmed: number }
  issues: { awaiting_rectification: number; awaiting_reinspection: number; overdue: number }
  my_todos: { open_tasks: Array<{ id: UUID; code: string; name: string; status: string; due_date: string | null }>; pending_quantity_entries: Array<{ id: UUID; entry_no: string; quantity: string; submitted_at: string }> }
  risks: { overdue_tasks: Array<{ id: UUID; code: string; name: string; due_date: string | null }>; overdue_issues: number; planned_over_approved: boolean }
}

// ---- v0.7.0 设备型号 / 位置层级（项目级主数据） ----
export type MasterDataStatus = 'active' | 'archived' | string

export interface EquipmentModel {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  code: string
  name: string
  manufacturer: string | null
  model_code: string | null
  category: string
  spec: string | null
  interfaces: string | null
  capabilities: string | null
  spec_version: string | null
  status: MasterDataStatus
  remark: string | null
  creator_user_id: UUID | null
  created_at: string
  updated_at: string
}

export interface EquipmentModelInput {
  code?: string
  name?: string
  manufacturer?: string | null
  model_code?: string | null
  category?: string
  spec?: string | null
  interfaces?: string | null
  capabilities?: string | null
  spec_version?: string | null
  remark?: string | null
}

export type LocationType =
  | 'building'
  | 'floor'
  | 'area'
  | 'room'
  | 'equipment_room'
  | 'outdoor'
  | 'other'
  | string

export interface LocationNode {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  parent_id: UUID | null
  code: string
  name: string
  location_type: LocationType
  path: string
  sort_no: number
  status: MasterDataStatus
  remark: string | null
  created_at: string
  updated_at: string
}

export interface LocationInput {
  code?: string
  name?: string
  parent_id?: UUID | null
  location_type?: LocationType
  sort_no?: number
  status?: MasterDataStatus
  remark?: string | null
}

// ---- v0.9.0 合同 / 收款 / 成本 / 企业经营 ----
export type ContractType =
  | 'construction'
  | 'subcontract'
  | 'labor'
  | 'equipment_purchase'
  | 'material_purchase'
  | 'service'
  | 'other'
  | string

export type ContractStatus =
  | 'draft'
  | 'submitted'
  | 'active'
  | 'rejected'
  | 'cancelled'
  | 'expired'
  | string

export interface Contract {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  contract_no: string
  contract_name: string
  contract_type: ContractType
  counterparty_name: string
  counterparty_type: string | null
  signed_at: string | null
  effective_at: string | null
  expired_at: string | null
  original_amount: string
  current_amount: string
  change_amount: string
  currency: string
  status: ContractStatus
  description: string | null
  created_by: UUID | null
  created_at: string
  updated_at: string
  received_amount: string
  outstanding_amount: string
}

export interface ContractCreateInput {
  contract_no: string
  contract_name: string
  contract_type?: ContractType
  counterparty_name: string
  counterparty_type?: string | null
  signed_at?: string | null
  effective_at?: string | null
  expired_at?: string | null
  original_amount: string
  currency?: string
  description?: string | null
}

export interface ContractUpdateInput {
  contract_name?: string
  contract_type?: ContractType
  counterparty_name?: string
  counterparty_type?: string | null
  signed_at?: string | null
  effective_at?: string | null
  expired_at?: string | null
  original_amount?: string
  currency?: string
  description?: string | null
}

export interface ContractReviewInput {
  approve: boolean
  comment?: string | null
}

export interface ContractVersion {
  id: UUID
  contract_id: UUID
  version_no: number
  change_summary: string | null
  snapshot: Record<string, unknown>
  created_by: UUID | null
  created_at: string
}

export interface ContractChange {
  id: UUID
  tenant_id: UUID
  contract_id: UUID
  change_no: string
  change_type: string
  change_reason: string
  amount_delta: string
  proposed_amount: string
  status: string
  submitted_by: UUID | null
  submitted_at: string | null
  reviewed_by: UUID | null
  reviewed_at: string | null
  review_comment: string | null
  effective_at: string | null
  created_by: UUID | null
  created_at: string
  updated_at: string
}

export interface ContractChangeCreateInput {
  change_no?: string | null
  change_type?: string
  change_reason: string
  amount_delta: string
}

export interface PaymentPlan {
  id: UUID
  tenant_id: UUID
  contract_id: UUID
  plan_no: string
  installment_name: string
  planned_amount: string
  planned_date: string
  condition_description: string | null
  status: string
  received_amount: string
  remaining_amount: string
  created_at: string
  updated_at: string
}

export interface PaymentPlanCreateInput {
  plan_no?: string | null
  installment_name: string
  planned_amount: string
  planned_date: string
  condition_description?: string | null
}

export interface PaymentPlanUpdateInput {
  installment_name?: string
  planned_amount?: string
  planned_date?: string
  condition_description?: string | null
  cancelled?: boolean
}

export interface PaymentReceipt {
  id: UUID
  tenant_id: UUID
  contract_id: UUID
  payment_plan_id: UUID | null
  receipt_no: string
  received_amount: string
  received_at: string
  payment_method: string
  reference_no: string | null
  description: string | null
  status: string
  reversed_at: string | null
  reversed_by: UUID | null
  reversal_reason: string | null
  recorded_by: UUID | null
  created_at: string
}

export interface PaymentReceiptCreateInput {
  receipt_no: string
  payment_plan_id?: UUID | null
  received_amount: string
  received_at: string
  payment_method?: string
  reference_no?: string | null
  description?: string | null
}

export interface ContractPaymentSummary {
  contract_id: UUID
  current_amount: string
  planned_amount: string
  received_amount: string
  outstanding_amount: string
  currency: string
}

export interface CostCategory {
  id: UUID
  tenant_id: UUID
  code: string
  name: string
  description: string | null
  status: string
  sort_no: number
  created_at: string
  updated_at: string
}

export interface CostCategoryCreateInput {
  code: string
  name: string
  description?: string | null
  sort_no?: number
}

export interface CostCategoryUpdateInput {
  name?: string
  description?: string | null
  status?: 'active' | 'archived'
  sort_no?: number
}

export interface CostRecord {
  id: UUID
  tenant_id: UUID
  project_id: UUID
  contract_id: UUID | null
  cost_category_id: UUID
  cost_category_name: string | null
  cost_no: string
  cost_name: string
  amount: string
  currency: string
  occurred_at: string
  source_type: string
  source_id: string | null
  description: string | null
  status: string
  recorded_by: UUID | null
  submitted_by: UUID | null
  submitted_at: string | null
  confirmed_by: UUID | null
  confirmed_at: string | null
  reversed_by: UUID | null
  reversed_at: string | null
  reversal_reason: string | null
  created_at: string
  updated_at: string
}

export interface CostRecordCreateInput {
  contract_id?: UUID | null
  cost_category_id?: UUID | null
  cost_category_code?: string | null
  cost_no?: string | null
  cost_name: string
  amount: string
  currency?: string
  occurred_at: string
  source_type?: string
  source_id?: string | null
  description?: string | null
}

export interface CostRecordUpdateInput {
  contract_id?: UUID | null
  cost_category_id?: UUID | null
  cost_name?: string
  amount?: string
  currency?: string
  occurred_at?: string
  source_type?: string
  source_id?: string | null
  description?: string | null
}

export interface CostHistory {
  id: UUID
  record_id: UUID
  action: string
  snapshot: Record<string, unknown>
  actor_user_id: UUID | null
  created_at: string
}

export interface CostCategoryTotal {
  category_id: UUID
  category_code: string
  category_name: string
  confirmed_amount: string
  unconfirmed_amount: string
}

export interface CostSummary {
  project_id: UUID
  confirmed_cost: string
  unconfirmed_cost: string
  reversed_cost: string
  total_registered_cost: string
  by_category: CostCategoryTotal[]
  currency: string
}

export interface EnterpriseOverview {
  total_projects: number
  active_projects: number
  completed_projects: number
  suspended_projects: number
  contract_original_amount: string
  contract_change_amount: string
  contract_current_amount: string
  planned_receipt_amount: string
  received_amount: string
  outstanding_amount: string
  confirmed_cost_amount: string
  unconfirmed_cost_amount: string
  registered_gross_margin: string
  risk_count: number
  scope: string
  date_from: string | null
  date_to: string | null
  project_id: UUID | null
  currency: string
  metric_note: string
  // v0.11.0 unified metric fields (optional for backward compatibility)
  budget_amount?: string
  commitment_amount?: string
  open_commitment_amount?: string
  actual_amount?: string
  paid_amount?: string
  unpaid_amount?: string
  eac?: string
  forecast_gross_margin?: string
  cost_risk_project_count?: number
  high_risk_project_count?: number
  forecast_metric_note?: string
}

export interface ProjectOperating {
  id: UUID
  code: string
  name: string
  status: string
  project_manager_id: UUID | null
  project_manager_name: string | null
  contract_original_amount: string
  contract_change_amount: string
  current_contract_amount: string
  planned_receipt_amount: string
  received_amount: string
  outstanding_amount: string
  confirmed_cost: string
  unconfirmed_cost: string
  registered_gross_margin: string
  risk_status: string
  risk_count: number
  currency: string
  // v0.11.0 unified metric fields (optional for backward compatibility)
  budget_amount?: string
  commitment_amount?: string
  actual_amount?: string
  paid_amount?: string
  unpaid_amount?: string
  open_commitment_amount?: string
  eac?: string
  forecast_gross_margin?: string
  cost_risk?: boolean
}

export interface RiskItem {
  risk_type: string
  level: string
  project_id: UUID
  project_name: string
  message: string
  contract_id: UUID | null
}

export interface EnterpriseWorkbench {
  overview: EnterpriseOverview
  projects: ProjectOperating[]
  risks: RiskItem[]
}

export interface ProjectBusiness {
  project_id: UUID
  project_name: string
  current_contract_amount: string
  contract_change_amount: string
  planned_receipt_amount: string
  received_amount: string
  outstanding_amount: string
  confirmed_cost: string
  unconfirmed_cost: string
  registered_gross_margin: string
  risk_count: number
  currency: string
  metric_note: string
}
