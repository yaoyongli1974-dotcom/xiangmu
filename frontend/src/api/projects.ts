import { del, get, patch, post } from './client'
import { normalizePage, normalizeProject, normalizeProjectMember } from './normalize'
import type {
  ListParams,
  Page,
  Project,
  ProjectCreateInput,
  ProjectMember,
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

export async function updateProject(
  id: UUID,
  input: {
    name?: string
    status?: string
    start_date?: string | null
    end_date?: string | null
  },
): Promise<Project> {
  const raw = await patch<unknown>(`/projects/${id}`, input)
  const normalized = normalizeProject(raw)
  if (!normalized) {
    throw new Error('项目更新响应格式不正确')
  }
  return normalized
}

export async function listProjectMembers(
  projectId: UUID,
  params: { page?: number; page_size?: number } = {},
): Promise<Page<ProjectMember>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 100
  const raw = await get<unknown>(`/projects/${projectId}/members`, {
    page,
    page_size: pageSize,
  })
  return normalizePage(raw, normalizeProjectMember, { page, page_size: pageSize })
}

export async function addProjectMember(
  projectId: UUID,
  input: { user_id: UUID; role_codes: string[] },
): Promise<ProjectMember> {
  const raw = await post<unknown>(`/projects/${projectId}/members`, input)
  const normalized = normalizeProjectMember(raw)
  if (!normalized) {
    throw new Error('成员添加响应格式不正确')
  }
  return normalized
}

export async function removeProjectMember(projectId: UUID, userId: UUID): Promise<void> {
  await del<void>(`/projects/${projectId}/members/${userId}`)
}
