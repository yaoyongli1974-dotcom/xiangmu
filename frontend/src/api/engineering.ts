import { del, get, patch, post } from './client'
import type {
  EngineeringSystem,
  EngineeringSystemInput,
  EngineeringSystemUpdateInput,
  UUID,
} from './types'

export async function listSystems(projectId: UUID): Promise<EngineeringSystem[]> {
  const raw = await get<unknown>(`/projects/${projectId}/systems`)
  return Array.isArray(raw) ? (raw as EngineeringSystem[]) : []
}

export async function createSystem(
  projectId: UUID,
  input: EngineeringSystemInput,
): Promise<EngineeringSystem> {
  return post<EngineeringSystem>(`/projects/${projectId}/systems`, input)
}

export async function updateSystem(
  systemId: UUID,
  input: EngineeringSystemUpdateInput,
): Promise<EngineeringSystem> {
  return patch<EngineeringSystem>(`/systems/${systemId}`, input)
}

export async function deleteSystem(systemId: UUID): Promise<void> {
  await del<void>(`/systems/${systemId}`)
}
