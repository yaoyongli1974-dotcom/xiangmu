/**
 * Token store.
 *
 * The access token deliberately lives only in memory: a successful XSS cannot
 * read it from persistent storage. The backend currently returns a refresh
 * token in the JSON body (no HttpOnly cookie), so the refresh token is kept in
 * sessionStorage to survive a reload within the same tab. It is never placed
 * in localStorage, never rendered, and is cleared on logout/expiry.
 *
 * When the backend starts issuing an HttpOnly refresh cookie, the
 * sessionStorage fallback can be removed without touching call sites.
 */
const REFRESH_STORAGE_KEY = 'xiangmu.refresh_token'

function readStoredRefreshToken(): string | null {
  try {
    return typeof sessionStorage === 'undefined'
      ? null
      : sessionStorage.getItem(REFRESH_STORAGE_KEY)
  } catch {
    return null
  }
}

let accessToken: string | null = null
let refreshToken: string | null = readStoredRefreshToken()

export const tokenStore = {
  getAccessToken(): string | null {
    return accessToken
  },
  getRefreshToken(): string | null {
    return refreshToken
  },
  set(tokens: { access_token?: string | null; refresh_token?: string | null }): void {
    if (tokens.access_token) {
      accessToken = tokens.access_token
    }
    if (tokens.refresh_token !== undefined) {
      refreshToken = tokens.refresh_token
      try {
        if (tokens.refresh_token) {
          sessionStorage.setItem(REFRESH_STORAGE_KEY, tokens.refresh_token)
        } else {
          sessionStorage.removeItem(REFRESH_STORAGE_KEY)
        }
      } catch {
        // Storage can be unavailable in private modes; memory still works.
      }
    }
  },
  clear(): void {
    accessToken = null
    refreshToken = null
    try {
      sessionStorage.removeItem(REFRESH_STORAGE_KEY)
    } catch {
      // ignore
    }
  },
}
