import { API_BASE_URL, API_PREFIX, ApiError, del, get, toApiError } from './client'
import { tokenStore } from '../auth/session'
import type { Page, UUID } from './types'

export interface FileObjectOut {
  id: UUID
  project_id: UUID | null
  uploaded_by: UUID
  original_name: string
  content_type: string
  size_bytes: number
  sha256: string
  storage_backend: string
  status?: string
  reference_count?: number
  created_at: string
}

/**
 * List documents in the caller's authorised scope.
 * Without projectId the backend returns tenant-public files (when the caller
 * has tenant document.read) plus files of projects the caller belongs to.
 */
export async function listDocuments(params: {
  projectId?: UUID
  keyword?: string
  status?: string
  contentType?: string
  scope?: 'all' | 'public'
  cursor?: string
  page?: number
  page_size?: number
} = {}): Promise<Page<FileObjectOut>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>('/documents', {
    project_id: params.projectId,
    keyword: params.keyword || undefined,
    status: params.status || undefined,
    content_type: params.contentType || undefined,
    scope: params.projectId ? undefined : (params.scope ?? 'all'),
    cursor: params.cursor,
    page,
    page_size: pageSize,
  })
  if (Array.isArray(raw)) {
    return { items: raw as FileObjectOut[], total: raw.length, page, page_size: pageSize }
  }
  const record = (raw ?? {}) as Record<string, unknown>
  const items = Array.isArray(record.items) ? (record.items as FileObjectOut[]) : []
  const total = typeof record.total === 'number' ? record.total : items.length
  return {
    items,
    total,
    page: typeof record.page === 'number' ? record.page : page,
    page_size: typeof record.page_size === 'number' ? record.page_size : pageSize,
    next_cursor: typeof record.next_cursor === 'string' ? record.next_cursor : null,
  }
}

export async function uploadDocument(file: File, projectId?: UUID): Promise<FileObjectOut> {
  const form = new FormData()
  form.append('file', file)
  if (projectId) {
    form.append('project_id', projectId)
  }
  const headers: Record<string, string> = { Accept: 'application/json' }
  const accessToken = tokenStore.getAccessToken()
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`
  }
  const response = await fetch(`${API_BASE_URL}${API_PREFIX}/documents`, {
    method: 'POST',
    headers,
    body: form,
    credentials: 'include',
  })
  if (!response.ok) {
    throw await toApiError(response)
  }
  return (await response.json()) as FileObjectOut
}

export async function downloadDocument(documentId: UUID): Promise<Blob> {
  const headers: Record<string, string> = {}
  const accessToken = tokenStore.getAccessToken()
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`
  }
  const response = await fetch(`${API_BASE_URL}${API_PREFIX}/documents/${documentId}/download`, {
    headers,
    credentials: 'include',
  })
  if (!response.ok) {
    throw await toApiError(response)
  }
  return response.blob()
}

export async function deleteDocument(documentId: UUID): Promise<void> {
  await del<void>(`/documents/${documentId}`)
}

export function isUnsupportedFileError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 413 || error.status === 415 || error.status === 422)
}

export function isFileInUseError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && error.code === 'file_in_use'
}

/** Human-readable guidance for document operation failures (403/404/409/413/415). */
export function documentErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) {
    return error instanceof Error ? error.message : fallback
  }
  if (error.status === 409 && error.code === 'file_in_use') {
    const details = error.details as { reference_count?: number } | undefined
    const count = details?.reference_count
    return count
      ? `该文件仍被 ${count} 条工程证据引用，请先解除关联后再删除。`
      : '该文件仍被工程证据引用，请先解除关联后再删除。'
  }
  if (error.status === 413) {
    return '文件超过大小限制，无法上传。'
  }
  if (error.status === 415) {
    return '文件类型不受支持或内容与扩展名不一致。'
  }
  if (error.status === 403) {
    return '没有执行该文档操作的权限。'
  }
  if (error.status === 404) {
    return '文件不存在，或您无权访问该项目资料。'
  }
  return error.message || fallback
}
