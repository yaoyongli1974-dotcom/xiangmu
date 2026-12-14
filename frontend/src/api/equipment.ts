import { del, get, patch, post } from './client'
import { normalizePage } from './normalize'
import type {
  BindingCreateInput,
  ConstructionRecord,
  ConstructionRecordCreateInput,
  ConstructionRecordUpdateInput,
  Equipment,
  EquipmentCreateInput,
  EquipmentImportResult,
  EquipmentImportRow,
  EquipmentPointBinding,
  EquipmentUpdateInput,
  LocationPoint,
  Page,
  PointCreateInput,
  PointImportResult,
  PointImportRow,
  PointUpdateInput,
  StatusTransitionInput,
  StatusTransitionResult,
  UUID,
} from './types'

export interface EquipmentListParams {
  page?: number
  page_size?: number
  system_id?: UUID | null
  status?: string
  q?: string
}

export async function listEquipment(
  projectId: UUID,
  params: EquipmentListParams = {},
): Promise<Page<Equipment>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/equipment`, {
    page,
    page_size: pageSize,
    system_id: params.system_id,
    status: params.status,
    q: params.q,
  })
  return normalizePage(raw as Page<Equipment>, (item) => item as Equipment, {
    page,
    page_size: pageSize,
  })
}

export async function getEquipment(equipmentId: UUID): Promise<Equipment> {
  return get<Equipment>(`/equipment/${equipmentId}`)
}

export async function createEquipment(
  projectId: UUID,
  input: EquipmentCreateInput,
): Promise<Equipment> {
  return post<Equipment>(`/projects/${projectId}/equipment`, input)
}

export async function updateEquipment(
  equipmentId: UUID,
  input: EquipmentUpdateInput,
): Promise<Equipment> {
  return patch<Equipment>(`/equipment/${equipmentId}`, input)
}

export async function importEquipment(
  projectId: UUID,
  rows: EquipmentImportRow[],
): Promise<EquipmentImportResult> {
  return post<EquipmentImportResult>(`/projects/${projectId}/equipment/import`, rows)
}

export interface PointListParams {
  page?: number
  page_size?: number
  system_id?: UUID | null
  status?: string
  q?: string
}

export async function listPoints(
  projectId: UUID,
  params: PointListParams = {},
): Promise<Page<LocationPoint>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/points`, {
    page,
    page_size: pageSize,
    system_id: params.system_id,
    status: params.status,
    q: params.q,
  })
  return normalizePage(raw as Page<LocationPoint>, (item) => item as LocationPoint, {
    page,
    page_size: pageSize,
  })
}

export async function getPoint(pointId: UUID): Promise<LocationPoint> {
  return get<LocationPoint>(`/points/${pointId}`)
}

export async function createPoint(projectId: UUID, input: PointCreateInput): Promise<LocationPoint> {
  return post<LocationPoint>(`/projects/${projectId}/points`, input)
}

export async function updatePoint(
  pointId: UUID,
  input: PointUpdateInput,
): Promise<LocationPoint> {
  return patch<LocationPoint>(`/points/${pointId}`, input)
}

export async function importPoints(
  projectId: UUID,
  rows: PointImportRow[],
): Promise<PointImportResult> {
  return post<PointImportResult>(`/projects/${projectId}/points/import`, rows)
}

export async function listBindings(equipmentId: UUID): Promise<EquipmentPointBinding[]> {
  const raw = await get<unknown>(`/equipment/${equipmentId}/bindings`)
  return Array.isArray(raw) ? (raw as EquipmentPointBinding[]) : []
}

export async function addBinding(
  equipmentId: UUID,
  input: BindingCreateInput,
): Promise<EquipmentPointBinding> {
  return post<EquipmentPointBinding>(`/equipment/${equipmentId}/bindings`, input)
}

export async function removeBinding(bindingId: UUID): Promise<void> {
  await del<void>(`/bindings/${bindingId}`)
}

export interface RecordListParams {
  page?: number
  page_size?: number
  point_id?: UUID | null
  equipment_id?: UUID | null
  task_id?: UUID | null
  status?: string
}

export async function listRecords(
  projectId: UUID,
  params: RecordListParams = {},
): Promise<Page<ConstructionRecord>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/construction-records`, {
    page,
    page_size: pageSize,
    point_id: params.point_id,
    equipment_id: params.equipment_id,
    task_id: params.task_id,
    status: params.status,
  })
  return normalizePage(raw as Page<ConstructionRecord>, (item) => item as ConstructionRecord, {
    page,
    page_size: pageSize,
  })
}

export async function createRecord(
  projectId: UUID,
  input: ConstructionRecordCreateInput,
  asDraft = false,
): Promise<ConstructionRecord> {
  return post<ConstructionRecord>(
    `/projects/${projectId}/construction-records`,
    input,
    asDraft ? { query: { as_draft: true } } : undefined,
  )
}

export async function updateRecord(
  recordId: UUID,
  input: ConstructionRecordUpdateInput,
): Promise<ConstructionRecord> {
  return patch<ConstructionRecord>(`/construction-records/${recordId}`, input)
}

export async function transitionEquipment(
  equipmentId: UUID,
  input: StatusTransitionInput,
): Promise<StatusTransitionResult> {
  return post<StatusTransitionResult>(`/equipment/${equipmentId}/transitions`, input)
}

export async function transitionPoint(
  pointId: UUID,
  input: StatusTransitionInput,
): Promise<StatusTransitionResult> {
  return post<StatusTransitionResult>(`/points/${pointId}/transitions`, input)
}

export async function transitionRecord(
  recordId: UUID,
  input: StatusTransitionInput,
): Promise<StatusTransitionResult> {
  return post<StatusTransitionResult>(`/construction-records/${recordId}/transitions`, input)
}

export async function submitRecord(recordId: UUID, version?: number): Promise<ConstructionRecord> {
  return post<ConstructionRecord>(`/construction-records/${recordId}/submit`, { version })
}

export async function confirmRecord(
  recordId: UUID,
  input: { reason?: string | null; version?: number } = {},
): Promise<ConstructionRecord> {
  return post<ConstructionRecord>(`/construction-records/${recordId}/confirm`, input)
}

export async function rejectRecord(
  recordId: UUID,
  input: { reason: string; version?: number },
): Promise<ConstructionRecord> {
  return post<ConstructionRecord>(`/construction-records/${recordId}/reject`, input)
}
