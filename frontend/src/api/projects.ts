import { del, get, patch, post } from './client'
import { normalizePage, normalizeProject } from './normalize'
import type {
  ListParams,
  Page,
  Project,
  ProjectCreateInput,
  ProjectMilestone,
  ProjectMilestoneInput,
  ProjectMilestoneUpdateInput,
  ProjectParticipant,
  ProjectParticipantInput,
  ProjectStatusHistory,
  ProjectTransitionInput,
  ProjectUpdateInput,
  UUID,
} from './types'

export async function listProjects(params: ListParams = {}): Promise<Page<Project>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>('/projects', {
    page,
    page_size: pageSize,
    q: params.q,
    status: params.status,
  })
  return normalizePage(raw, normalizeProject, { page, page_size: pageSize })
}

export async function getProject(id: UUID): Promise<Project> {
  const raw = await get<unknown>(`/projects/${id}`)
  const normalized = normalizeProject(raw)
  if (!normalized) {
    throw new Error('项目详情响应格式不正确')
  }
  return normalized
}

export async function createProject(input: ProjectCreateInput): Promise<Project> {
  const raw = await post<unknown>('/projects', input)
  const normalized = normalizeProject(raw)
  if (!normalized) {
    throw new Error('项目创建响应格式不正确')
  }
  return normalized
}

export async function updateProject(id: UUID, input: ProjectUpdateInput): Promise<Project> {
  const raw = await patch<unknown>(`/projects/${id}`, input)
  const normalized = normalizeProject(raw)
  if (!normalized) {
    throw new Error('项目更新响应格式不正确')
  }
  return normalized
}

export async function transitionProject(
  id: UUID,
  input: ProjectTransitionInput,
): Promise<Project> {
  const raw = await post<unknown>(`/projects/${id}/transition`, input)
  const normalized = normalizeProject(raw)
  if (!normalized) {
    throw new Error('项目状态变更响应格式不正确')
  }
  return normalized
}

export async function listProjectHistory(projectId: UUID): Promise<ProjectStatusHistory[]> {
  const raw = await get<unknown>(`/projects/${projectId}/history`)
  return Array.isArray(raw) ? (raw as ProjectStatusHistory[]) : []
}

export async function listParticipants(projectId: UUID): Promise<ProjectParticipant[]> {
  const raw = await get<unknown>(`/projects/${projectId}/participants`)
  return Array.isArray(raw) ? (raw as ProjectParticipant[]) : []
}

export async function addParticipant(
  projectId: UUID,
  input: ProjectParticipantInput,
): Promise<ProjectParticipant> {
  return post<ProjectParticipant>(`/projects/${projectId}/participants`, input)
}

export async function removeParticipant(projectId: UUID, participantId: UUID): Promise<void> {
  await del<void>(`/projects/${projectId}/participants/${participantId}`)
}

export async function listMilestones(projectId: UUID): Promise<ProjectMilestone[]> {
  const raw = await get<unknown>(`/projects/${projectId}/milestones`)
  return Array.isArray(raw) ? (raw as ProjectMilestone[]) : []
}

export async function createMilestone(
  projectId: UUID,
  input: ProjectMilestoneInput,
): Promise<ProjectMilestone> {
  return post<ProjectMilestone>(`/projects/${projectId}/milestones`, input)
}

export async function updateMilestone(
  projectId: UUID,
  milestoneId: UUID,
  input: ProjectMilestoneUpdateInput,
): Promise<ProjectMilestone> {
  return patch<ProjectMilestone>(`/projects/${projectId}/milestones/${milestoneId}`, input)
}

export async function deleteProject(id: UUID): Promise<void> {
  await del<void>(`/projects/${id}`)
}
