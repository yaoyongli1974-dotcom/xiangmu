import { get, patch, post } from './client'
import type {
  WbsHistoryItem,
  WbsMoveInput,
  WbsNode,
  WbsNodeInput,
  WbsNodeUpdateInput,
  WbsTreeNode,
  UUID,
} from './types'

export async function getWbsTree(projectId: UUID): Promise<WbsTreeNode[]> {
  const raw = await get<unknown>(`/projects/${projectId}/wbs/tree`)
  return Array.isArray(raw) ? (raw as WbsTreeNode[]) : []
}

export async function createWbsNode(projectId: UUID, input: WbsNodeInput): Promise<WbsNode> {
  return post<WbsNode>(`/projects/${projectId}/wbs/nodes`, input)
}

export async function getWbsNode(nodeId: UUID): Promise<WbsNode> {
  return get<WbsNode>(`/wbs/nodes/${nodeId}`)
}

export async function getWbsSubtree(nodeId: UUID): Promise<WbsTreeNode> {
  return get<WbsTreeNode>(`/wbs/nodes/${nodeId}/subtree`)
}

export async function getWbsPath(nodeId: UUID): Promise<WbsNode[]> {
  const raw = await get<unknown>(`/wbs/nodes/${nodeId}/path`)
  return Array.isArray(raw) ? (raw as WbsNode[]) : []
}

export async function updateWbsNode(nodeId: UUID, input: WbsNodeUpdateInput): Promise<WbsNode> {
  return patch<WbsNode>(`/wbs/nodes/${nodeId}`, input)
}

export async function moveWbsNode(nodeId: UUID, input: WbsMoveInput): Promise<WbsNode> {
  return post<WbsNode>(`/wbs/nodes/${nodeId}/move`, input)
}

export async function archiveWbsNode(
  nodeId: UUID,
  input: { version?: number; reason?: string | null } = {},
): Promise<WbsNode> {
  return post<WbsNode>(`/wbs/nodes/${nodeId}/archive`, input)
}

export async function listWbsHistory(nodeId: UUID): Promise<WbsHistoryItem[]> {
  const raw = await get<unknown>(`/wbs/nodes/${nodeId}/history`)
  return Array.isArray(raw) ? (raw as WbsHistoryItem[]) : []
}
