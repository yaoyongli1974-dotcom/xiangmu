/**
 * Token store.
 *
 * Only the short-lived access token is kept here, in memory: a successful XSS
 * cannot read persistent credentials. The refresh token is NEVER exposed to
 * JavaScript -- the backend sets it as an HttpOnly + Secure + SameSite=Strict
 * cookie scoped to `/api/v1/auth`, so refresh/logout need no client token.
 *
 * Rotation is handled server-side: each `/auth/refresh` replaces the cookie,
 * and replaying a consumed token revokes the whole family.
 */
let accessToken: string | null = null

export const tokenStore = {
  getAccessToken(): string | null {
    return accessToken
  },
  set(tokens: { access_token?: string | null }): void {
    if (tokens.access_token) {
      accessToken = tokens.access_token
    }
  },
  clear(): void {
    accessToken = null
  },
}
