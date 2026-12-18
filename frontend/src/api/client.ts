import type { ApiErrorPayload } from './types'
import { tokenStore } from '../auth/session'

const configuredBase = import.meta.env.VITE_API_BASE_URL
/**
 * Default to the local FastAPI service as required by the deployment contract.
 * In production builds the default is an empty base (same-origin `/api/v1`
 * via the Nginx proxy); in dev the default points at the local FastAPI
 * service. Set VITE_API_BASE_URL explicitly to override either default.
 */
export const API_BASE_URL = (configuredBase ?? (import.meta.env.PROD ? '' : 'http://localhost:8000')).replace(/\/+$/, '')
export const API_PREFIX = '/api/v1'

type QueryValue = string | number | boolean | null | undefined | Array<string | number>

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  query?: Record<string, QueryValue>
  body?: unknown
  signal?: AbortSignal
  skipAuth?: boolean
  skipAuthRefresh?: boolean
  headers?: Record<string, string>
}

interface AuthHooks {
  /** Attempt to rotate the access token. Returns true when a new token exists. */
  refresh: () => Promise<boolean>
  /** Called once when a 401 could not be recovered. */
  onSessionExpired: () => void
}

let authHooks: AuthHooks | null = null
let refreshInFlight: Promise<boolean> | null = null

export function configureApiAuth(hooks: AuthHooks | null): void {
  authHooks = hooks
}

const STATUS_CODE_FALLBACK: Record<number, string> = {
  400: 'bad_request',
  401: 'unauthorized',
  403: 'forbidden',
  404: 'not_found',
  409: 'conflict',
  422: 'validation_error',
  429: 'rate_limited',
  500: 'internal_error',
  502: 'bad_gateway',
  503: 'service_unavailable',
}

const STATUS_MESSAGE_FALLBACK: Record<number, string> = {
  400: '请求参数不正确',
  401: '登录已失效，请重新登录',
  403: '没有执行该操作的权限',
  404: '请求的资源不存在',
  409: '数据冲突，请刷新后重试',
  422: '提交的数据未通过校验',
  429: '操作过于频繁，请稍后再试',
  500: '服务器内部错误',
  502: '上游服务不可用',
  503: '服务暂时不可用',
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null
  readonly details: unknown

  constructor(params: {
    status: number
    code: string
    message: string
    requestId?: string | null
    details?: unknown
  }) {
    super(params.message)
    this.name = 'ApiError'
    this.status = params.status
    this.code = params.code
    this.requestId = params.requestId ?? null
    this.details = params.details
  }

  get isForbidden(): boolean {
    return this.status === 403 || this.code === 'forbidden'
  }

  get isNotFound(): boolean {
    return this.status === 404 || this.code === 'not_found'
  }

  /** Business/state conflicts (409) as opposed to a transport failure. */
  get isConflict(): boolean {
    return this.status === 409
  }

  /** Same Idempotency-Key was already used for a different receipt payload. */
  get isIdempotencyConflict(): boolean {
    return this.isConflict && this.code === 'idempotency_key_conflict'
  }

  get isUnauthorized(): boolean {
    return this.status === 401 || this.code === 'unauthorized'
  }

  /** Login throttling / account lockout is surfaced as 429 or a known code. */
  get isLockout(): boolean {
    return (
      this.status === 429 ||
      ['rate_limited', 'account_locked', 'login_locked', 'too_many_attempts', 'locked'].includes(
        this.code,
      )
    )
  }

  get isNetworkError(): boolean {
    return this.status === 0
  }
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const url = `${API_BASE_URL}${API_PREFIX}${normalizedPath}`
  if (!query) {
    return url
  }
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') {
      continue
    }
    if (Array.isArray(value)) {
      for (const item of value) {
        params.append(key, String(item))
      }
    } else {
      params.append(key, String(value))
    }
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function normalizePayload(value: unknown): ApiErrorPayload {
  return isRecord(value) ? (value as ApiErrorPayload) : {}
}

async function parseBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return undefined
  }
  const text = await response.text()
  if (!text) {
    return undefined
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  const raw = await parseBody(response)
  const payload = normalizePayload(raw)
  const fallbackCode = STATUS_CODE_FALLBACK[response.status] ?? 'http_error'
  const fallbackMessage =
    STATUS_MESSAGE_FALLBACK[response.status] ?? `请求失败（HTTP ${response.status}）`
  const rawRecord = isRecord(raw) ? raw : {}
  const detail =
    typeof rawRecord.detail === 'string' && rawRecord.detail.trim()
      ? rawRecord.detail
      : null
  const message =
    typeof payload.message === 'string' && payload.message.trim()
      ? payload.message
      : response.status < 500 && (detail || (typeof raw === 'string' && raw.trim()))
        ? (detail ?? (raw as string))
        : fallbackMessage
  return new ApiError({
    status: response.status,
    code: typeof payload.code === 'string' && payload.code ? payload.code : fallbackCode,
    message,
    requestId:
      (typeof payload.request_id === 'string' && payload.request_id) ||
      response.headers.get('x-request-id'),
    details: payload.details,
  })
}

function networkError(error: unknown): ApiError {
  const message =
    error instanceof Error && error.message
      ? `无法连接后端服务：${error.message}`
      : '无法连接后端服务，请检查网络或后端地址配置'
  return new ApiError({ status: 0, code: 'network_error', message })
}

async function execute<T>(path: string, options: RequestOptions, retried: boolean): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (options.headers) {
    for (const [key, value] of Object.entries(options.headers)) {
      if (value !== undefined) {
        headers[key] = value
      }
    }
  }
  const accessToken = tokenStore.getAccessToken()
  if (accessToken && !options.skipAuth) {
    headers.Authorization = `Bearer ${accessToken}`
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: 'include',
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw networkError(error)
  }

  if (response.status === 401 && !retried && !options.skipAuth && !options.skipAuthRefresh) {
    if (authHooks) {
      refreshInFlight ??= authHooks.refresh().finally(() => {
        refreshInFlight = null
      })
      const refreshed = await refreshInFlight
      if (refreshed) {
        return execute<T>(path, options, true)
      }
      authHooks.onSessionExpired()
    }
  }

  if (!response.ok) {
    throw await toApiError(response)
  }

  const data = await parseBody(response)
  return data as T
}

export function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return execute<T>(path, options, false)
}

export function get<T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) {
  return request<T>(path, { method: 'GET', query, signal })
}

export function post<T>(path: string, body?: unknown, options: RequestOptions = {}) {
  return request<T>(path, { ...options, method: 'POST', body })
}

export function patch<T>(path: string, body?: unknown, options: RequestOptions = {}) {
  return request<T>(path, { ...options, method: 'PATCH', body })
}

export function put<T>(path: string, body?: unknown, options: RequestOptions = {}) {
  return request<T>(path, { ...options, method: 'PUT', body })
}

export function del<T>(path: string, options: RequestOptions = {}) {
  return request<T>(path, { ...options, method: 'DELETE' })
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function errorMessage(error: unknown, fallback = '加载失败，请稍后重试'): string {
  if (isApiError(error)) {
    return error.requestId ? `${error.message}（请求编号：${error.requestId}）` : error.message
  }
  return error instanceof Error && error.message ? error.message : fallback
}
