import { get } from './client'
import type {
  EnterpriseWorkbench,
  ProjectBusiness,
  ProjectExecutionSummary,
  ProjectExecutionWorkbench,
  UUID,
  WorkbenchSummary,
} from './types'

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

export async function getEnterpriseWorkbench(params: {
  project_id?: UUID
  date_from?: string
  date_to?: string
} = {}): Promise<EnterpriseWorkbench> {
  return get<EnterpriseWorkbench>('/workbench/enterprise', {
    project_id: params.project_id,
    date_from: params.date_from,
    date_to: params.date_to,
  })
}

export async function getProjectBusiness(projectId: UUID): Promise<ProjectBusiness> {
  return get<ProjectBusiness>(`/workbench/projects/${projectId}/business`)
}
