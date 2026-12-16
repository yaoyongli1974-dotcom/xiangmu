import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, request } from '../api/client'
import { tokenStore } from '../auth/session'

function jsonResponse(body: unknown, status: number, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

describe('API client', () => {
  afterEach(() => {
    tokenStore.clear()
  })

  it('maps the unified error payload to a typed ApiError', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse(
        {
          code: 'conflict',
          message: '数据版本冲突',
          request_id: 'req-409',
          details: { current_version: 3 },
        },
        409,
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const error = await request('/projects/abc').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    const apiError = error as ApiError
    expect(apiError.status).toBe(409)
    expect(apiError.code).toBe('conflict')
    expect(apiError.message).toBe('数据版本冲突')
    expect(apiError.requestId).toBe('req-409')
    expect(apiError.details).toEqual({ current_version: 3 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(init.credentials).toBe('include')
  })

  it('maps a 429 response to a lockout error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ code: 'rate_limited', message: '稍后再试' }, 429)),
    )

    const error = (await request('/auth/login', {
      method: 'POST',
      body: { email: 'a@b.com', password: 'x' },
      skipAuth: true,
    }).catch((caught: unknown) => caught)) as ApiError

    expect(error).toBeInstanceOf(ApiError)
    expect(error.isLockout).toBe(true)
  })

  it('uses the HTTP status fallback when the error body is not JSON', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('gateway down', { status: 502 })),
    )

    const error = (await request('/projects').catch((caught: unknown) => caught)) as ApiError

    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(502)
    expect(error.code).toBe('bad_gateway')
    expect(error.message).toBe('上游服务不可用')
  })

  it('attaches the in-memory Bearer token and omits it when skipAuth is set', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse({ ok: true }, 200),
    )
    vi.stubGlobal('fetch', fetchMock)
    tokenStore.set({ access_token: 'memory-token' })

    await request('/auth/me')
    await request('/auth/login', { method: 'POST', body: {}, skipAuth: true })

    const firstHeaders = fetchMock.mock.calls[0]?.[1] as RequestInit
    const secondHeaders = fetchMock.mock.calls[1]?.[1] as RequestInit
    expect((firstHeaders.headers as Record<string, string>).Authorization).toBe('Bearer memory-token')
    expect((secondHeaders.headers as Record<string, string>).Authorization).toBeUndefined()
  })

  it('merges custom request headers such as Idempotency-Key without dropping auth', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse({ id: 'receipt-1' }, 201),
    )
    vi.stubGlobal('fetch', fetchMock)
    tokenStore.set({ access_token: 'memory-token' })

    await request('/contracts/c1/receipts', {
      method: 'POST',
      body: { receipt_no: 'SK-1' },
      headers: { 'Idempotency-Key': 'key-1' },
    })

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    const headers = init.headers as Record<string, string>
    expect(headers['Idempotency-Key']).toBe('key-1')
    expect(headers['Content-Type']).toBe('application/json')
    expect(headers.Accept).toBe('application/json')
    expect(headers.Authorization).toBe('Bearer memory-token')
  })
})
