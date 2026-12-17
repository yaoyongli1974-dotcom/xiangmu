import { get, post } from './client'

type Json = Record<string, unknown>
type Query = Record<string, string | number | boolean | null | undefined>

export interface PageResult<T = Json> {
  items: T[]
  page: number
  page_size: number
  total: number
}

function asList<T = Json>(raw: unknown): T[] {
  if (Array.isArray(raw)) return raw as T[]
  if (raw && typeof raw === 'object' && Array.isArray((raw as { items?: unknown }).items)) {
    return (raw as { items: T[] }).items
  }
  return []
}

export async function listPartners(params: Query = {}): Promise<PageResult> {
  const raw = await get<PageResult>('/business-partners', params)
  return raw
}

export async function createPartner(body: Json): Promise<Json> {
  return post<Json>('/business-partners', body)
}

export async function getBudget(projectId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/budgets`)
}

export async function createBudgetVersion(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/versions`, body)
}

export async function getBudgetVersion(projectId: string, versionId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/budgets/versions/${versionId}`)
}

export async function submitBudgetVersion(projectId: string, versionId: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/versions/${versionId}/submit`, {})
}

export async function reviewBudgetVersion(projectId: string, versionId: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/versions/${versionId}/review`, { approve, comment })
}

export async function createBudgetAdjustment(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/adjustments`, body)
}

export async function submitBudgetAdjustment(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/adjustments/${id}/submit`, {})
}

export async function reviewBudgetAdjustment(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/budgets/adjustments/${id}/review`, { approve, comment })
}

export async function listBudgetAdjustments(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/budgets/adjustments`)
}

export async function listProcurementRequests(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/procurement/requests`)
}

export async function createProcurementRequest(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/requests`, body)
}

export async function submitProcurementRequest(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/requests/${id}/submit`, {})
}

export async function reviewProcurementRequest(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/requests/${id}/review`, { approve, comment })
}

export async function listProcurementOrders(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/procurement/orders`)
}

export async function createProcurementOrder(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders`, body)
}

export async function submitProcurementOrder(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders/${id}/submit`, {})
}

export async function reviewProcurementOrder(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/orders/${id}/review`, { approve, comment })
}

export async function listProcurementReceipts(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/procurement/receipts`)
}

export async function createProcurementReceipt(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/receipts`, body)
}

export async function reverseProcurementReceipt(projectId: string, id: string, reason: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/procurement/receipts/${id}/reverse`, { approve: false, comment: reason })
}

export async function listSubcontracts(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/subcontracts`)
}

export async function createSubcontract(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts`, body)
}

export async function submitSubcontract(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/${id}/submit`, {})
}

export async function reviewSubcontract(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/${id}/review`, { approve, comment })
}

export async function listSubcontractMeasurements(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/subcontracts/measurements`)
}

export async function createSubcontractMeasurement(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/measurements`, body)
}

export async function submitSubcontractMeasurement(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/measurements/${id}/submit`, {})
}

export async function reviewSubcontractMeasurement(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/measurements/${id}/review`, { approve, comment })
}

export async function listSubcontractSettlements(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/subcontracts/settlements`)
}

export async function createSubcontractSettlement(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/settlements`, body)
}

export async function submitSubcontractSettlement(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/settlements/${id}/submit`, {})
}

export async function reviewSubcontractSettlement(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/subcontracts/settlements/${id}/review`, { approve, comment })
}

export async function listMaterialCategories(): Promise<PageResult> {
  return get<PageResult>('/material-categories')
}

export async function createMaterialCategory(body: Json): Promise<Json> {
  return post<Json>('/material-categories', body)
}

export async function listMaterialUnits(): Promise<PageResult> {
  return get<PageResult>('/material-units')
}

export async function createMaterialUnit(body: Json): Promise<Json> {
  return post<Json>('/material-units', body)
}

export async function listMaterials(): Promise<PageResult> {
  return get<PageResult>('/materials')
}

export async function createMaterial(body: Json): Promise<Json> {
  return post<Json>('/materials', body)
}

export async function listWarehouses(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/warehouses`)
}

export async function createWarehouse(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/materials/warehouses`, body)
}

export async function listStock(projectId: string, params: Query = {}): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/stock`, params)
}

export async function listStockTransactions(projectId: string, params: Query = {}): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/stock/transactions`, params)
}

export async function listMaterialIssues(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/issues`)
}

export async function createMaterialIssue(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/materials/issues`, body)
}

export async function listMaterialReturns(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/returns`)
}

export async function createMaterialReturn(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/materials/returns`, body)
}

export async function listMaterialAdjustments(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/materials/adjustments`)
}

export async function createMaterialAdjustment(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/materials/adjustments`, body)
}

export async function listLaborTeams(): Promise<PageResult> {
  return get<PageResult>('/labor-teams')
}

export async function createLaborTeam(body: Json): Promise<Json> {
  return post<Json>('/labor-teams', body)
}

export async function listLaborContracts(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/labor/contracts`)
}

export async function createLaborContract(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/contracts`, body)
}

export async function submitLaborContract(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/contracts/${id}/submit`, {})
}

export async function reviewLaborContract(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/contracts/${id}/review`, { approve, comment })
}

export async function listLaborWorkRecords(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/labor/work-records`)
}

export async function createLaborWorkRecord(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/work-records`, body)
}

export async function submitLaborWorkRecord(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/work-records/${id}/submit`, {})
}

export async function reviewLaborWorkRecord(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/work-records/${id}/review`, { approve, comment })
}

export async function listLaborSettlements(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/labor/settlements`)
}

export async function createLaborSettlement(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/settlements`, body)
}

export async function submitLaborSettlement(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/settlements/${id}/submit`, {})
}

export async function reviewLaborSettlement(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/labor/settlements/${id}/review`, { approve, comment })
}

export async function listPayables(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/payables`)
}

export async function getPayable(projectId: string, id: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/payables/${id}`)
}

export async function payableSummary(projectId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/payables/summary`)
}

export async function payableAging(projectId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/payables/aging`)
}

export async function listPaymentApplications(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/payment-applications`)
}

export async function createPaymentApplication(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/payment-applications`, body)
}

export async function submitPaymentApplication(projectId: string, id: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/payment-applications/${id}/submit`, {})
}

export async function reviewPaymentApplication(projectId: string, id: string, approve: boolean, comment?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/payment-applications/${id}/review`, { approve, comment })
}

export async function listSupplierPayments(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/supplier-payments`)
}

export async function registerSupplierPayment(projectId: string, body: Json, idempotencyKey?: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/supplier-payments`, body, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  })
}

export async function listPaymentReversals(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/payment-reversals`)
}

export async function createPaymentReversal(projectId: string, body: Json): Promise<Json> {
  return post<Json>(`/projects/${projectId}/payment-reversals`, body)
}

export async function getFourQuadrants(projectId: string, params: Query = {}): Promise<Json> {
  return get<Json>(`/projects/${projectId}/cost/four-quadrants`, params)
}

export async function getQuadrantDetail(projectId: string, quadrant: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/cost/quadrants/detail`, { quadrant })
}

export async function listReconciliations(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/cost/reconciliations`)
}

export async function runReconciliation(projectId: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/cost/reconciliations`, {})
}

export async function listReconciliationIssues(projectId: string): Promise<PageResult> {
  return get<PageResult>(`/projects/${projectId}/cost/reconciliation/issues`)
}

export async function resolveReconciliationIssue(projectId: string, issueId: string, action: string, note: string): Promise<Json> {
  return post<Json>(`/projects/${projectId}/cost/reconciliation/issues/${issueId}/resolve`, { action, note })
}

export async function getBusinessSummary(projectId: string): Promise<Json> {
  return get<Json>(`/projects/${projectId}/business-summary`)
}

export { asList }
