import { request, type APIRequestContext, type APIResponse } from '@playwright/test'

/**
 * API helpers for E2E setup.
 *
 * These talk to the same real stack the browser talks to (nginx -> FastAPI ->
 * PostgreSQL/Redis). They are used only to bootstrap state (users, tenants,
 * projects) so the browser specs can assert real HTTP/UI behaviour; every
 * security-relevant assertion is still made through the browser or a raw
 * request replay, never by trusting a helper's optimism.
 */
export const BASE_URL = (process.env.E2E_BASE_URL ?? 'http://localhost:8080').replace(/\/+$/, '')
export const API_ROOT = `${BASE_URL}/api/v1`

// Shared, non-guessable password for bootstrap users. Meets the backend
// policy (length + character classes); bcrypt cost is lowered only in the temp
// .env so registration stays fast for test setup.
export const TEST_PASSWORD = 'E2e!Passw0rd-2026'

export interface CreatedUser {
  email: string
  password: string
  userId: string
  tenantId: string
  membershipId: string
  token: string
  fullName: string
  tenantCode: string
}

export interface BootstrapOptions {
  label?: string
  fullName?: string
  tenantName?: string
}

let seq = 0

/** Globally-unique-ish suffix: timestamp + pid-independent counter + random. */
function uniqueSuffix(): string {
  seq += 1
  const rand = Math.random().toString(36).slice(2, 8)
  return `${Date.now()}-${process.pid}-${seq}-${rand}`
}

/** Code-safe suffix: lowercase alnum + hyphen, suitable for tenant/project codes. */
function codeSuffix(): string {
  seq += 1
  const rand = Math.random().toString(36).slice(2, 7)
  return `${Date.now().toString(36)}-${seq}-${rand}`.toLowerCase()
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

async function readJson(res: APIResponse): Promise<unknown> {
  const text = await res.text()
  try {
    return text ? JSON.parse(text) : null
  } catch {
    return text
  }
}

/** Create a fresh browser-like request context (its own cookie jar, no proxy). */
export async function newApiContext(): Promise<APIRequestContext> {
  return request.newContext({ baseURL: BASE_URL })
}

export interface CreateTenantUserInput {
  label?: string
  fullName?: string
  tenantName?: string
  api?: APIRequestContext
}

/**
 * Register a brand-new user; the API creates a user AND a tenant where the user
 * is `tenant_owner`. Returns the ids and a live access token.
 *
 * Pass an existing `api` context to reuse connections; ownership of a passed
 * context stays with the caller.
 */
export async function createTenantUser(options: CreateTenantUserInput = {}): Promise<CreatedUser> {
  const ownsContext = options.api === undefined
  const api = options.api ?? (await newApiContext())
  const suffix = uniqueSuffix()
  const label = options.label ?? 'user'
  const email = `e2e_${label}_${suffix}@example.com`
  const fullName = options.fullName ?? `E2E ${label} ${suffix}`
  const tenantCode = `e2e-${codeSuffix()}`
  const tenantName = options.tenantName ?? `E2E Tenant ${suffix}`

  try {
    const res = await api.post('/api/v1/auth/register', {
      data: {
        email,
        password: TEST_PASSWORD,
        full_name: fullName,
        tenant_name: tenantName,
        tenant_code: tenantCode,
      },
    })
    if (res.status() !== 201) {
      throw new Error(`createTenantUser register failed: HTTP ${res.status()} ${await res.text()}`)
    }
    const body = await readJson(res)
    if (
      !isRecord(body) ||
      typeof body.access_token !== 'string' ||
      typeof body.user_id !== 'string' ||
      typeof body.tenant_id !== 'string' ||
      typeof body.membership_id !== 'string'
    ) {
      throw new Error(`createTenantUser unexpected register payload: ${JSON.stringify(body)}`)
    }
    return {
      email,
      password: TEST_PASSWORD,
      userId: body.user_id,
      tenantId: body.tenant_id,
      membershipId: body.membership_id,
      token: body.access_token,
      fullName,
      tenantCode,
    }
  } finally {
    if (ownsContext) {
      await api.dispose()
    }
  }
}

export interface InvitedMember {
  email: string
  userId: string
  membershipId: string
}

/**
 * Invite a second member into an existing tenant. The backend has no password
 * for this synthetic user, so this member is used only as a project-membership
 * target, never to log in.
 */
export async function inviteTenantMember(
  ownerToken: string,
  tenantId: string,
  options: { label?: string; roleCodes?: string[]; api?: APIRequestContext } = {},
): Promise<InvitedMember> {
  const ownsContext = options.api === undefined
  const api = options.api ?? (await newApiContext())
  const email = `e2e_invitee_${uniqueSuffix()}@example.com`
  try {
    const res = await api.post(`/api/v1/tenants/${tenantId}/memberships`, {
      headers: { Authorization: `Bearer ${ownerToken}` },
      data: {
        email,
        full_name: options.label ?? 'Invited Member',
        role_codes: options.roleCodes ?? ['member'],
      },
    })
    if (res.status() !== 201) {
      throw new Error(`inviteTenantMember failed: HTTP ${res.status()} ${await res.text()}`)
    }
    const body = await readJson(res)
    if (!isRecord(body) || typeof body.user_id !== 'string' || typeof body.id !== 'string') {
      throw new Error(`inviteTenantMember unexpected payload: ${JSON.stringify(body)}`)
    }
    return { email, userId: body.user_id, membershipId: body.id }
  } finally {
    if (ownsContext) {
      await api.dispose()
    }
  }
}

export interface CreatedProject {
  id: string
  code: string
  name: string
}

/** Create a project via the API and return its identity. */
export async function createProject(
  token: string,
  input: { code?: string; name?: string; api?: APIRequestContext } = {},
): Promise<CreatedProject> {
  const ownsContext = input.api === undefined
  const api = input.api ?? (await newApiContext())
  const code = input.code ?? `PRJ-${codeSuffix()}`
  const name = input.name ?? `Project ${uniqueSuffix()}`
  try {
    const res = await api.post('/api/v1/projects', {
      headers: { Authorization: `Bearer ${token}` },
      data: { code, name },
    })
    if (res.status() !== 201) {
      throw new Error(`createProject failed: HTTP ${res.status()} ${await res.text()}`)
    }
    const body = await readJson(res)
    if (!isRecord(body) || typeof body.id !== 'string') {
      throw new Error(`createProject unexpected payload: ${JSON.stringify(body)}`)
    }
    return { id: body.id, code: typeof body.code === 'string' ? body.code : code, name: typeof body.name === 'string' ? body.name : name }
  } finally {
    if (ownsContext) {
      await api.dispose()
    }
  }
}

export interface ApiErrorBody {
  code: string
  message: string
  request_id?: string
}

interface JsonReadable {
  json(): Promise<unknown>
}

/** Parse a unified error payload; throws if the shape is wrong. */
export async function readError(res: JsonReadable): Promise<ApiErrorBody> {
  const body: unknown = await res.json().catch(() => null)
  if (!isRecord(body) || typeof body.code !== 'string' || typeof body.message !== 'string') {
    throw new Error(`expected unified error payload, got ${JSON.stringify(body)}`)
  }
  return {
    code: body.code,
    message: body.message,
    request_id: typeof body.request_id === 'string' ? body.request_id : undefined,
  }
}
