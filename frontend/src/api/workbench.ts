import { get } from './client'
import type { ProjectExecutionSummary, ProjectExecutionWorkbench, UUID, WorkbenchSummary } from './types'

export async function getWorkbenchSummary(): Promise<WorkbenchSummary> {
  return get<WorkbenchSummary>('/workbench/summary')
}

export async function getProjectExecutionSummary(projectId: UUID): Promise<ProjectExecutionSummary> {
  return get<ProjectExecutionSummary>(`/workbench/projects/${projectId}`)
}

export async function getProjectExecutionWorkbench(
  projectId: UUID,
): Promise<ProjectExecutionWorkbench> {
  return get<ProjectExecutionWorkbench>(`/workbench/projects/${projectId}/execution`)
}
