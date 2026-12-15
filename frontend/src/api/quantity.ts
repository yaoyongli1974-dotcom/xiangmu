import { del, get, patch, post } from './client'
import type {
  Page,
  QuantityItem,
  QuantityItemInput,
  QuantityItemUpdateInput,
  QuantityProgressEntry,
  QuantityProgressHistory,
  QuantityRevision,
  UUID,
} from './types'
import { normalizePage } from './normalize'

export interface QuantityListParams {
  page?: number
  page_size?: number
  status?: string
  wbs_node_id?: UUID | null
  q?: string
}

export async function listQuantities(
  projectId: UUID,
  params: QuantityListParams = {},
): Promise<Page<QuantityItem>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/quantities`, {
    page,
    page_size: pageSize,
    status: params.status,
    wbs_node_id: params.wbs_node_id,
    q: params.q,
  })
  return normalizePage(raw as Page<QuantityItem>, (item) => item as QuantityItem, {
    page,
    page_size: pageSize,
  })
}

export async function createQuantity(projectId: UUID, input: QuantityItemInput): Promise<QuantityItem> {
  return post<QuantityItem>(`/projects/${projectId}/quantities`, input)
}

export async function getQuantity(quantityId: UUID): Promise<QuantityItem> {
  return get<QuantityItem>(`/quantities/${quantityId}`)
}

export async function updateQuantity(
  quantityId: UUID,
  input: QuantityItemUpdateInput,
): Promise<QuantityItem> {
  return patch<QuantityItem>(`/quantities/${quantityId}`, input)
}

export async function approveQuantity(
  quantityId: UUID,
  input: { version?: number } = {},
): Promise<QuantityItem> {
  return post<QuantityItem>(`/quantities/${quantityId}/approve`, input)
}

export async function listQuantityRevisions(quantityId: UUID): Promise<QuantityRevision[]> {
  const raw = await get<unknown>(`/quantities/${quantityId}/revisions`)
  return Array.isArray(raw) ? (raw as QuantityRevision[]) : []
}

export async function submitQuantityProgress(
  projectId: UUID,
  input: {
    quantity_id: UUID
    task_id?: UUID | null
    quantity: string | number
    note?: string | null
  },
): Promise<QuantityProgressEntry> {
  return post<QuantityProgressEntry>(`/projects/${projectId}/quantity-progress`, input)
}

export async function listQuantityProgress(
  projectId: UUID,
  params: { page?: number; page_size?: number; status?: string; quantity_id?: UUID | null } = {},
): Promise<Page<QuantityProgressEntry>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/quantity-progress`, {
    page,
    page_size: pageSize,
    status: params.status,
    quantity_id: params.quantity_id,
  })
  return normalizePage(raw as Page<QuantityProgressEntry>, (item) => item as QuantityProgressEntry, {
    page,
    page_size: pageSize,
  })
}

export async function confirmQuantityProgress(
  entryId: UUID,
  input: { version?: number } = {},
): Promise<QuantityProgressEntry> {
  return post<QuantityProgressEntry>(`/quantity-progress/${entryId}/confirm`, input)
}

export async function rejectQuantityProgress(
  entryId: UUID,
  input: { note: string; version?: number },
): Promise<QuantityProgressEntry> {
  return post<QuantityProgressEntry>(`/quantity-progress/${entryId}/reject`, input)
}

export async function cancelQuantityProgress(entryId: UUID): Promise<QuantityProgressEntry> {
  return post<QuantityProgressEntry>(`/quantity-progress/${entryId}/cancel`, {})
}

export async function listQuantityProgressHistory(
  entryId: UUID,
): Promise<QuantityProgressHistory[]> {
  const raw = await get<unknown>(`/quantity-progress/${entryId}/history`)
  return Array.isArray(raw) ? (raw as QuantityProgressHistory[]) : []
}

export async function linkQuantityTask(quantityId: UUID, taskId: UUID): Promise<unknown> {
  return post<unknown>(`/quantities/${quantityId}/tasks/${taskId}`, {})
}

export async function unlinkQuantityTask(quantityId: UUID, taskId: UUID): Promise<void> {
  await del<void>(`/quantities/${quantityId}/tasks/${taskId}`)
}

export async function listQuantityTasks(quantityId: UUID): Promise<UUID[]> {
  const raw = await get<unknown>(`/quantities/${quantityId}/tasks`)
  return Array.isArray(raw) ? (raw as UUID[]) : []
}
