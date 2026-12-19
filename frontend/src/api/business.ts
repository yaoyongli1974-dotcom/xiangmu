import { get, post } from './client'

type Json = Record<string, unknown>
type Query = Record<string, string | number | boolean | null | undefined>

export interface PageResult<T = Json> {
  items: T[]
  page: number
  page_size: number
  total: number
}

// --- Enterprise dashboard (v0.11.0) -----------------------------------------

export async function getEnterpriseOverview(params: Query = {}): Promise<Json> {
  return get<Json>('/workbench/enterprise/overview', params)
}

export async function listEnterpriseProjects(params: Query = {}): Promise<PageResult> {
  return get<PageResult>('/workbench/enterprise/projects', params)
}

export async function getEnterpriseCostRanking(params: Query = {}): Promise<Json> {
  return get<Json>('/workbench/enterprise/cost-ranking', params)
}

export async function getEnterpriseRiskRanking(params: Query = {}): Promise<Json> {
  return get<Json>('/workbench/enterprise/risk-ranking', params)
}

// --- Project business (v0.11.0) ---------------------------------------------

export async function getProjectBusinessOverview(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/overview`, params)
}

export async function getProjectProfitForecast(projectId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/profit-forecast`)
}

export async function getProjectCostTrend(
  projectId: string,
  params: Query = {},
): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/cost-trend`, params)
}

export async function getProjectCostVariance(
  projectId: string,
  params: Query = {},
): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/cost-variance`, params)
}

// --- Alerts -----------------------------------------------------------------

export async function listBusinessAlerts(projectId: string, params: Query = {}): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/business/alerts`, params)
}

export async function getBusinessAlert(projectId: string, alertId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/alerts/${alertId}`)
}

export async function evaluateBusinessAlerts(projectId: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/business/alerts/evaluate`, {})
}

export async function assignBusinessAlert(
  projectId: string,
  alertId: string,
  body: { assignee_user_id: string; note?: string },
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/business/alerts/${alertId}/assign`, body)
}

export async function resolveBusinessAlert(
  projectId: string,
  alertId: string,
  body: { action: 'resolve' | 'close' | 'escalate' | 'reopen'; note?: string },
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/business/alerts/${alertId}/resolve`, body)
}

// --- Cash planning ----------------------------------------------------------

export async function getCashPlanningOverview(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/cash-planning/overview`, params)
}

export async function getCashPlanningAging(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/cash-planning/aging`, params)
}

export async function getCashPlanningForecast(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/cash-planning/forecast`, params)
}

// --- Change impacts ---------------------------------------------------------

export async function listChangeImpacts(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/change-impacts`, params)
}

export async function getChangeImpactDetail(
  projectId: string,
  domain: string,
  changeId: string,
): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/change-impacts/${domain}/${changeId}`)
}

// --- WBS costs --------------------------------------------------------------

export async function getProjectWbsCosts(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/wbs-costs`, params)
}

export async function getProjectWbsCostDetail(projectId: string, wbsId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business/wbs-costs/${wbsId}`)
}

// --- Change frontends (procurement / subcontract / labor) -------------------

export async function listOrderChanges(projectId: string, orderId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/procurement/orders/${orderId}/changes`)
}

export async function createOrderChange(
  projectId: string,
  orderId: string,
  body: Json,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders/${orderId}/changes`, body)
}

export async function submitOrderChange(
  projectId: string,
  orderId: string,
  changeId: string,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders/${orderId}/changes/${changeId}/submit`, {})
}

export async function reviewOrderChange(
  projectId: string,
  orderId: string,
  changeId: string,
  approve: boolean,
  comment?: string,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders/${orderId}/changes/${changeId}/review`, {
    approve,
    comment,
  })
}

export async function listSubcontractChanges(projectId: string, subId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/subcontracts/${subId}/changes`)
}

export async function createSubcontractChange(
  projectId: string,
  subId: string,
  body: Json,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/${subId}/changes`, body)
}

export async function submitSubcontractChange(
  projectId: string,
  subId: string,
  changeId: string,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/${subId}/changes/${changeId}/submit`, {})
}

export async function reviewSubcontractChange(
  projectId: string,
  subId: string,
  changeId: string,
  approve: boolean,
  comment?: string,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/${subId}/changes/${changeId}/review`, {
    approve,
    comment,
  })
}

export async function listLaborContractChanges(
  projectId: string,
  contractId: string,
): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/labor/contracts/${contractId}/changes`)
}

export async function createLaborContractChange(
  projectId: string,
  contractId: string,
  body: Json,
): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/contracts/${contractId}/changes`, body)
}

export async function submitLaborContractChange(
  projectId: string,
  contractId: string,
  changeId: string,
): Promise<Json> {
  return post<Json>(
    `/projects/${projectId}/labor/contracts/${contractId}/changes/${changeId}/submit`,
    {},
  )
}

export async function reviewLaborContractChange(
  projectId: string,
  contractId: string,
  changeId: string,
  approve: boolean,
  comment?: string,
): Promise<Json> {
  return post<Json>(
    `/projects/${projectId}/labor/contracts/${contractId}/changes/${changeId}/review`,
    { approve, comment },
  )
}
