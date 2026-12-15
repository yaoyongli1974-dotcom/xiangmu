import { del, get, patch, post } from './client'
import { normalizePage } from './normalize'
import type {
  EquipmentModel,
  EquipmentModelInput,
  LocationInput,
  LocationNode,
  Page,
  UUID,
} from './types'

export interface EquipmentModelListParams {
  page?: number
  page_size?: number
  status?: string
  q?: string
}

export async function listEquipmentModels(
  projectId: UUID,
  params: EquipmentModelListParams = {},
): Promise<Page<EquipmentModel>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/equipment-models`, {
    page,
    page_size: pageSize,
    status: params.status,
    q: params.q,
  })
  return normalizePage(raw as Page<EquipmentModel>, (item) => item as EquipmentModel, {
    page,
    page_size: pageSize,
  })
}

export async function getEquipmentModel(modelId: UUID): Promise<EquipmentModel> {
  return get<EquipmentModel>(`/equipment-models/${modelId}`)
}

export async function createEquipmentModel(
  projectId: UUID,
  input: EquipmentModelInput,
): Promise<EquipmentModel> {
  return post<EquipmentModel>(`/projects/${projectId}/equipment-models`, input)
}

export async function updateEquipmentModel(
  modelId: UUID,
  input: EquipmentModelInput,
): Promise<EquipmentModel> {
  return patch<EquipmentModel>(`/equipment-models/${modelId}`, input)
}

export async function deleteEquipmentModel(modelId: UUID): Promise<void> {
  await del<void>(`/equipment-models/${modelId}`)
}

export interface LocationListParams {
  page?: number
  page_size?: number
  status?: string
}

export async function listLocations(
  projectId: UUID,
  params: LocationListParams = {},
): Promise<Page<LocationNode>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/locations`, {
    page,
    page_size: pageSize,
    status: params.status,
  })
  return normalizePage(raw as Page<LocationNode>, (item) => item as LocationNode, {
    page,
    page_size: pageSize,
  })
}

export async function getLocation(locationId: UUID): Promise<LocationNode> {
  return get<LocationNode>(`/locations/${locationId}`)
}

export async function createLocation(
  projectId: UUID,
  input: LocationInput,
): Promise<LocationNode> {
  return post<LocationNode>(`/projects/${projectId}/locations`, input)
}

export async function updateLocation(
  locationId: UUID,
  input: LocationInput,
): Promise<LocationNode> {
  return patch<LocationNode>(`/locations/${locationId}`, input)
}

export async function deleteLocation(locationId: UUID): Promise<void> {
  await del<void>(`/locations/${locationId}`)
}
