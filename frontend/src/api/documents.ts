import { API_BASE_URL, API_PREFIX, ApiError, toApiError } from './client'
import { tokenStore } from '../auth/session'
import type { UUID } from './types'

export interface FileObjectOut {
  id: UUID
  project_id: UUID | null
  uploaded_by: UUID
  original_name: string
  content_type: string
  size_bytes: number
  sha256: string
  storage_backend: string
  created_at: string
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

export function isUnsupportedFileError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 413 || error.status === 422)
}
