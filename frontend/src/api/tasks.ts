import { get, patch, post } from './client'
import type {
  Task,
  TaskCreateInput,
  TaskStatusHistory,
  TaskTransitionInput,
  TaskUpdateInput,
  UUID,
} from './types'

export async function listTasks(projectId: UUID): Promise<Task[]> {
  const raw = await get<unknown>(`/projects/${projectId}/tasks`)
  return Array.isArray(raw) ? (raw as Task[]) : []
}

export async function createTask(projectId: UUID, input: TaskCreateInput): Promise<Task> {
  return post<Task>(`/projects/${projectId}/tasks`, input)
}

export async function getTask(taskId: UUID): Promise<Task> {
  return get<Task>(`/tasks/${taskId}`)
}

export async function updateTask(taskId: UUID, input: TaskUpdateInput): Promise<Task> {
  return patch<Task>(`/tasks/${taskId}`, input)
}

export async function transitionTask(taskId: UUID, input: TaskTransitionInput): Promise<Task> {
  return post<Task>(`/tasks/${taskId}/transition`, input)
}

export async function assignTask(
  taskId: UUID,
  input: { user_id: UUID; role?: string },
): Promise<unknown> {
  return post<unknown>(`/tasks/${taskId}/assignments`, input)
}

export async function listTaskHistory(taskId: UUID): Promise<TaskStatusHistory[]> {
  const raw = await get<unknown>(`/tasks/${taskId}/history`)
  return Array.isArray(raw) ? (raw as TaskStatusHistory[]) : []
}

export async function submitTask(taskId: UUID, input: { version?: number } = {}): Promise<Task> {
  return post<Task>(`/tasks/${taskId}/submit`, input)
}

export async function approveTask(
  taskId: UUID,
  input: { reason?: string | null; version?: number } = {},
): Promise<Task> {
  return post<Task>(`/tasks/${taskId}/review/approve`, input)
}

export async function returnTask(
  taskId: UUID,
  input: { reason: string; version?: number },
): Promise<Task> {
  return post<Task>(`/tasks/${taskId}/review/return`, input)
}
