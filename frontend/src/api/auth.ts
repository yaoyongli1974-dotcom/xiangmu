import { post, request } from './client'
import { asRecord, asString, normalizeAuthMe } from './normalize'
import { listTenants } from './tenants'
import type { AuthMe, LoginInput, Tenant, TokenPair } from './types'
import { tokenStore } from '../auth/session'

function normalizeTokens(raw: unknown): TokenPair {
  const rec = asRecord(raw)
  const nested = asRecord(rec.tokens ?? rec.token ?? rec.data)
  const source = asString(nested.access_token) ? nested : rec
  const accessToken = asString(source.access_token)
  if (!accessToken) {
    throw new Error('登录响应缺少 access_token')
  }
  return {
    access_token: accessToken,
    refresh_token: asString(source.refresh_token),
    token_type: asString(source.token_type) ?? 'bearer',
    expires_in: typeof source.expires_in === 'number' ? source.expires_in : undefined,
    user_id: asString(source.user_id) ?? undefined,
    tenant_id: asString(source.tenant_id) ?? undefined,
    membership_id: asString(source.membership_id) ?? undefined,
  }
}

export async function login(input: LoginInput): Promise<TokenPair> {
  const raw = await post<unknown>('/auth/login', input, { skipAuth: true })
  const tokens = normalizeTokens(raw)
  tokenStore.set(tokens)
  return tokens
}

/** Rotates the access token using the stored refresh token or HttpOnly cookie. */
export async function refresh(): Promise<TokenPair> {
  const refreshToken = tokenStore.getRefreshToken()
  const raw = await request<unknown>('/auth/refresh', {
    method: 'POST',
    body: refreshToken ? { refresh_token: refreshToken } : {},
    skipAuth: true,
    skipAuthRefresh: true,
  })
  const tokens = normalizeTokens(raw)
  tokenStore.set(tokens)
  return tokens
}

export async function me(): Promise<AuthMe> {
  const [raw, tenants] = await Promise.all([
    request<unknown>('/auth/me'),
    // `/auth/me` only exposes the current tenant; this tenant-scoped endpoint
    // supplies the switcher options visible to the principal.
    listTenants().catch(() => ({ items: [] as Tenant[], page: 1, page_size: 50, total: 0 })),
  ])
  return normalizeAuthMe(raw, tenants.items)
}

export async function switchTenant(tenantId: string): Promise<TokenPair> {
  const raw = await post<unknown>('/auth/switch-tenant', { tenant_id: tenantId })
  const tokens = normalizeTokens(raw)
  tokenStore.set(tokens)
  return tokens
}

export async function logout(): Promise<void> {
  await request<void>('/auth/logout', { method: 'POST', skipAuthRefresh: true })
}
