import { get, patch, post } from './client'
import { normalizePage } from './normalize'
import type {
  Issue,
  IssueCreateInput,
  IssueRectification,
  IssueReinspection,
  IssueStatusHistory,
  IssueTransitionInput,
  IssueUpdateInput,
  Page,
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

export async function listIssuesPage(
  projectId: UUID,
  params: { page?: number; page_size?: number; status?: string; kind?: string } = {},
): Promise<Page<Issue>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/issues/page`, {
    page,
    page_size: pageSize,
    status: params.status,
    kind: params.kind,
  })
  return normalizePage(raw as Page<Issue>, (item) => item as Issue, {
    page,
    page_size: pageSize,
  })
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

export async function assignIssue(
  issueId: UUID,
  input: { assignee_user_id: UUID; rectification_deadline?: string | null; reason?: string | null },
): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/assign`, input)
}

export async function startRectification(issueId: UUID): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/rectify/start`, {})
}

export async function submitRectification(
  issueId: UUID,
  input: { description: string; evidence_note?: string | null; reason?: string | null },
): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/rectifications`, input)
}

export async function listRectifications(issueId: UUID): Promise<IssueRectification[]> {
  const raw = await get<unknown>(`/issues/${issueId}/rectifications`)
  return Array.isArray(raw) ? (raw as IssueRectification[]) : []
}

export async function submitReinspection(
  issueId: UUID,
  input: { result: 'passed' | 'rejected'; opinion?: string | null; reject_reason?: string | null },
): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/reinspections`, input)
}

export async function listReinspections(issueId: UUID): Promise<IssueReinspection[]> {
  const raw = await get<unknown>(`/issues/${issueId}/reinspections`)
  return Array.isArray(raw) ? (raw as IssueReinspection[]) : []
}

export async function acceptIssue(
  issueId: UUID,
  input: { acceptance_result?: string | null; reason?: string | null } = {},
): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/accept`, input)
}

export async function reopenIssue(issueId: UUID, input: { reason: string }): Promise<Issue> {
  return post<Issue>(`/issues/${issueId}/reopen`, input)
}
