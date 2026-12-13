import { get, patch, post } from './client'
import type {
  Issue,
  IssueCreateInput,
  IssueStatusHistory,
  IssueTransitionInput,
  IssueUpdateInput,
  UUID,
} from './types'

export async function listIssues(
  projectId: UUID,
  params: { status?: string; assignee?: UUID; kind?: string; severity?: string } = {},
): Promise<Issue[]> {
  const raw = await get<unknown>(`/projects/${projectId}/issues`, {
    status: params.status,
    assignee: params.assignee,
    kind: params.kind,
    severity: params.severity,
  })
  return Array.isArray(raw) ? (raw as Issue[]) : []
}

export async function createIssue(projectId: UUID, input: IssueCreateInput): Promise<Issue> {
  return post<Issue>(`/projects/${projectId}/issues`, input)
}

export async function getIssue(issueId: UUID): Promise<Issue> {
  return get<Issue>(`/issues/${issueId}`)
}

export async function updateIssue(issueId: UUID, input: IssueUpdateInput): Promise<Issue> {
  return patch<Issue>(`/issues/${issueId}`, input)
}

export async function transitionIssue(issueId: UUID, input: IssueTransitionInput): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/transition`, input)
}

export async function addIssueComment(
  issueId: UUID,
  input: { content: string },
): Promise<unknown> {
  return post<unknown>(`/issues/${issueId}/comments`, input)
}

export async function listIssueHistory(issueId: UUID): Promise<IssueStatusHistory[]> {
  const raw = await get<unknown>(`/issues/${issueId}/history`)
  return Array.isArray(raw) ? (raw as IssueStatusHistory[]) : []
}
