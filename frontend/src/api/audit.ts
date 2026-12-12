import { get } from './client'
import { normalizeAuditEvent, normalizePage } from './normalize'
import type { AuditEvent, AuditFilters, Page } from './types'

export async function listAuditEvents(filters: AuditFilters = {}): Promise<Page<AuditEvent>> {
  const page = filters.page ?? 1
  const pageSize = filters.page_size ?? 20
  const raw = await get<unknown>('/audit', {
    page,
    page_size: pageSize,
    action: filters.action?.trim() || undefined,
    // The backend does not expose an actor query parameter yet; the page
    // filters the loaded page by actor and says so explicitly in the UI.
  })
  const normalized = normalizePage(raw, normalizeAuditEvent, { page, page_size: pageSize })
  if (!normalized.total && normalized.has_more) {
    normalized.total = page * pageSize + 1
  }
  return normalized
}
