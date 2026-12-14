import { del, get, post } from './client'
import type { EvidenceAttachment, UUID } from './types'

export async function listAttachments(
  projectId: UUID,
  params: { entity_type?: string; entity_id?: UUID } = {},
): Promise<EvidenceAttachment[]> {
  const raw = await get<unknown>(`/projects/${projectId}/attachments`, {
    entity_type: params.entity_type,
    entity_id: params.entity_id,
  })
  return Array.isArray(raw) ? (raw as EvidenceAttachment[]) : []
}

export async function createAttachment(
  projectId: UUID,
  input: {
    entity_type: string
    entity_id: UUID
    file_id: UUID
    evidence_kind?: string
    note?: string | null
  },
): Promise<EvidenceAttachment> {
  return post<EvidenceAttachment>(`/projects/${projectId}/attachments`, input)
}

export async function deleteAttachment(attachmentId: UUID): Promise<void> {
  await del<void>(`/attachments/${attachmentId}`)
}
