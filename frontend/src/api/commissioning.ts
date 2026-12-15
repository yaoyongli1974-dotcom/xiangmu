import { get, post } from './client'
import { normalizePage } from './normalize'
import type { Page, UUID } from './types'

// v0.6.0: 调试测试 + 验收 API 客户端。字段名严格对照
// backend/app/modules/commissioning/schemas.py，路径对照 router.py。

export type CommissioningTaskStatus =
  | 'planned'
  | 'executed'
  | 'passed'
  | 'failed'
  | 'blocked'
  | 'cancelled'
  | string

export type CommissioningItemResult = 'pass' | 'fail' | 'blocked' | 'not_applicable'

export interface CommissioningItem {
  id: UUID
  task_id: UUID
  seq: number
  name: string
  required: boolean
  result: string | null
  executed_at: string | null
  note: string | null
}

export interface CommissioningTask {
  id: UUID
  project_id: UUID
  system_id: UUID | null
  point_id: UUID | null
  equipment_id: UUID | null
  wbs_node_id: UUID | null
  construction_task_id: UUID | null
  task_code: string
  name: string
  description: string | null
  planned_date: string | null
  executed_by_user_id: UUID | null
  executed_at: string | null
  status: string
  result: string | null
  issue_id: UUID | null
  result_note: string | null
  version: number
  created_at: string
  updated_at: string
  items: CommissioningItem[]
}

export interface CommissioningHistoryEntry {
  id: UUID
  task_id: UUID
  from_status: string | null
  to_status: string
  from_result: string | null
  to_result: string | null
  reason: string | null
  actor_user_id: UUID | null
  created_at: string
}

export interface Acceptance {
  id: UUID
  project_id: UUID
  acceptance_code: string
  name: string
  system_id: UUID | null
  point_id: UUID | null
  equipment_id: UUID | null
  wbs_node_id: UUID | null
  scope_note: string | null
  acceptance_date: string | null
  status: string
  submitted_at: string | null
  submitted_by_user_id: UUID | null
  decided_at: string | null
  decided_by_user_id: UUID | null
  conclusion: string | null
  reject_reason: string | null
  version: number
  created_at: string
  updated_at: string
}

/** Per-system counters returned by GET /projects/{id}/compliance (systems[]). */
export interface CommissioningSystemCount {
  system_id: UUID
  system_code: string
  system_name: string
  points_total: number
  points_tested: number
  points_failed: number
  points_pending: number
  devices_total: number
  devices_tested: number
  devices_failed: number
  tasks_total: number
  tasks_passed: number
  tasks_failed: number
  tasks_open: number
  issues_open: number
  tests_total: number
  tests_passed: number
  tests_failed: number
  tests_blocked: number
}

/**
 * Project fulfilment counters. The backend computes each ratio from its own
 * numerator/denominator and never blends them; `null` means the denominator is
 * 0 (the UI must show `—`).
 */
export interface ProjectCompliance {
  project_id: UUID
  generated_at: string
  points_total: number
  points_tested: number
  points_failed: number
  devices_total: number
  devices_tested: number
  devices_failed: number
  construction_records_total: number
  construction_records_confirmed: number
  tasks_total: number
  tasks_completed: number
  task_completion_rate: number | null
  commissioning_tasks_total: number
  commissioning_tasks_passed: number
  commissioning_tasks_failed: number
  commissioning_tasks_open: number
  commissioning_test_pass_rate: number | null
  issues_total: number
  issues_open: number
  issues_closed: number
  issue_closure_rate: number | null
  acceptances_total: number
  acceptances_passed: number
  acceptance_pass_rate: number | null
  systems: CommissioningSystemCount[]
}

export interface CommissioningListParams {
  page?: number
  page_size?: number
  status?: string
}

export interface CommissioningTaskCreateInput {
  task_code: string
  name: string
  description?: string | null
  system_id?: UUID | null
  point_id?: UUID | null
  equipment_id?: UUID | null
  wbs_node_id?: UUID | null
  construction_task_id?: UUID | null
  planned_date?: string | null
  items?: Array<{ name: string; required?: boolean; note?: string | null }>
}

export interface CommissioningItemResultInput {
  item_id: UUID
  result: CommissioningItemResult
  note?: string | null
}

export interface CommissioningIssueInput {
  issue_id?: UUID | null
  issue_code?: string | null
  issue_title?: string | null
  issue_description?: string | null
  severity?: 'low' | 'medium' | 'high' | 'critical'
  rectification_deadline?: string | null
}

export interface CommissioningExecuteInput {
  items: CommissioningItemResultInput[]
  result?: CommissioningItemResult | null
  result_note?: string | null
  issue?: CommissioningIssueInput | null
}

export interface CommissioningCancelInput {
  reason: string
}

export interface CommissioningRetestInput {
  task_code: string
  name?: string | null
  reason: string
  planned_date?: string | null
}

export interface AcceptanceCreateInput {
  acceptance_code: string
  name: string
  system_id?: UUID | null
  point_id?: UUID | null
  equipment_id?: UUID | null
  wbs_node_id?: UUID | null
  scope_note?: string | null
  acceptance_date?: string | null
}

export interface AcceptanceDecisionInput {
  decision: 'accepted' | 'rejected'
  conclusion?: string | null
  reject_reason?: string | null
  version: number
}

/** One precondition failure of `acceptance_preconditions_unmet` (details.failures[]). */
export interface AcceptancePreconditionFailure {
  code: string
  message: string
  object_type: string
  object_id?: UUID | null
  detail?: string | null
}

/** Read `details.failures[].message` out of an ApiError raised on submit/decide. */
export function acceptanceFailureMessages(error: unknown): string[] {
  const details = (error as { details?: { failures?: unknown } } | null)?.details
  const failures = Array.isArray(details?.failures) ? details.failures : []
  const messages: string[] = []
  for (const failure of failures) {
    const message =
      typeof failure === 'object' && failure !== null
        ? (failure as { message?: unknown }).message
        : null
    if (typeof message === 'string' && message.trim()) {
      messages.push(message.trim())
    }
  }
  return messages
}

export async function listCommissioningTasks(
  projectId: UUID,
  params: CommissioningListParams = {},
): Promise<Page<CommissioningTask>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 10
  const raw = await get<unknown>(`/projects/${projectId}/commissioning/tasks`, {
    page,
    page_size: pageSize,
    status: params.status,
  })
  return normalizePage(raw as Page<CommissioningTask>, (item) => item as CommissioningTask, {
    page,
    page_size: pageSize,
  })
}

export async function getCommissioningTask(id: UUID): Promise<CommissioningTask> {
  return get<CommissioningTask>(`/commissioning/tasks/${id}`)
}

export async function createCommissioningTask(
  projectId: UUID,
  payload: CommissioningTaskCreateInput,
): Promise<CommissioningTask> {
  return post<CommissioningTask>(`/projects/${projectId}/commissioning/tasks`, payload)
}

export async function executeCommissioningTask(
  id: UUID,
  payload: CommissioningExecuteInput,
): Promise<CommissioningTask> {
  return post<CommissioningTask>(`/commissioning/tasks/${id}/execute`, payload)
}

export async function cancelCommissioningTask(
  id: UUID,
  payload: CommissioningCancelInput,
): Promise<CommissioningTask> {
  return post<CommissioningTask>(`/commissioning/tasks/${id}/cancel`, payload)
}

export async function retestCommissioningTask(
  id: UUID,
  payload: CommissioningRetestInput,
): Promise<CommissioningTask> {
  return post<CommissioningTask>(`/commissioning/tasks/${id}/retest`, payload)
}

export async function getCommissioningHistory(id: UUID): Promise<CommissioningHistoryEntry[]> {
  const raw = await get<unknown>(`/commissioning/tasks/${id}/history`)
  return Array.isArray(raw) ? (raw as CommissioningHistoryEntry[]) : []
}

export interface AcceptanceListParams {
  page?: number
  page_size?: number
  status?: string
}

/** The router answers with a `Page[AcceptanceOut]`, not a bare array. */
export async function listAcceptances(
  projectId: UUID,
  params: AcceptanceListParams = {},
): Promise<Page<Acceptance>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 10
  const raw = await get<unknown>(`/projects/${projectId}/acceptances`, {
    page,
    page_size: pageSize,
    status: params.status,
  })
  return normalizePage(raw as Page<Acceptance>, (item) => item as Acceptance, {
    page,
    page_size: pageSize,
  })
}

export async function createAcceptance(
  projectId: UUID,
  payload: AcceptanceCreateInput,
): Promise<Acceptance> {
  return post<Acceptance>(`/projects/${projectId}/acceptances`, payload)
}

export async function submitAcceptance(id: UUID): Promise<Acceptance> {
  return post<Acceptance>(`/acceptances/${id}/submit`)
}

export async function decideAcceptance(
  id: UUID,
  payload: AcceptanceDecisionInput,
): Promise<Acceptance> {
  return post<Acceptance>(`/acceptances/${id}/decide`, payload)
}

export async function getProjectCompliance(projectId: UUID): Promise<ProjectCompliance> {
  return get<ProjectCompliance>(`/projects/${projectId}/compliance`)
}
