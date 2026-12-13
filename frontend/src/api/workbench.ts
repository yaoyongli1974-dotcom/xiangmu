import { get } from './client'
import type { WorkbenchSummary } from './types'

export async function getWorkbenchSummary(): Promise<WorkbenchSummary> {
  return get<WorkbenchSummary>('/workbench/summary')
}
