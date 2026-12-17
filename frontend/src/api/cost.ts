import { get, patch, post } from './client'
import { normalizePage } from './normalize'
import type {
  CostCategory,
  CostCategoryCreateInput,
  CostCategoryUpdateInput,
  CostHistory,
  CostRecord,
  CostRecordCreateInput,
  CostRecordUpdateInput,
  CostSummary,
  Page,
  UUID,
} from './types'

export interface CostRecordListParams {
  page?: number
  page_size?: number
  status?: string
  category_id?: UUID
  contract_id?: UUID
  date_from?: string
  date_to?: string
}

function asArray<T>(raw: unknown): T[] {
  return Array.isArray(raw) ? (raw as T[]) : []
}

export async function listCostCategories(): Promise<CostCategory[]> {
  return asArray<CostCategory>(await get<unknown>('/cost-categories'))
}

export async function createCostCategory(input: CostCategoryCreateInput): Promise<CostCategory> {
  return post<CostCategory>('/cost-categories', input)
}

export async function updateCostCategory(
  categoryId: UUID,
  input: CostCategoryUpdateInput,
): Promise<CostCategory> {
  return patch<CostCategory>(`/cost-categories/${categoryId}`, input)
}

export async function listCostRecords(
  projectId: UUID,
  params: CostRecordListParams = {},
): Promise<Page<CostRecord>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/cost-records`, {
    page,
    page_size: pageSize,
    status: params.status,
    category_id: params.category_id,
    contract_id: params.contract_id,
    date_from: params.date_from,
    date_to: params.date_to,
  })
  return normalizePage(raw as Page<CostRecord>, (item) => item as CostRecord, {
    page,
    page_size: pageSize,
  })
}

export async function getCostRecord(recordId: UUID): Promise<CostRecord> {
  return get<CostRecord>(`/cost-records/${recordId}`)
}

export async function createCostRecord(
  projectId: UUID,
  input: CostRecordCreateInput,
): Promise<CostRecord> {
  return post<CostRecord>(`/projects/${projectId}/cost-records`, input)
}

export async function updateCostRecord(
  recordId: UUID,
  input: CostRecordUpdateInput,
): Promise<CostRecord> {
  return patch<CostRecord>(`/cost-records/${recordId}`, input)
}

export async function submitCostRecord(recordId: UUID): Promise<CostRecord> {
  return post<CostRecord>(`/cost-records/${recordId}/submit`, {})
}

export async function confirmCostRecord(recordId: UUID): Promise<CostRecord> {
  return post<CostRecord>(`/cost-records/${recordId}/confirm`, {})
}

export async function reverseCostRecord(recordId: UUID, reason: string): Promise<CostRecord> {
  return post<CostRecord>(`/cost-records/${recordId}/reverse`, { reason })
}

export async function listCostHistory(recordId: UUID): Promise<CostHistory[]> {
  return asArray<CostHistory>(await get<unknown>(`/cost-records/${recordId}/history`))
}

export async function getProjectCostSummary(
  projectId: UUID,
  params: { date_from?: string; date_to?: string } = {},
): Promise<CostSummary> {
  return get<CostSummary>(`/projects/${projectId}/cost-summary`, {
    date_from: params.date_from,
    date_to: params.date_to,
  })
}
