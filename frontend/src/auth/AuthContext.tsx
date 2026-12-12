/* eslint-disable react-refresh/only-export-components -- provider + hook + context are intentionally colocated */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useQueryClient } from '@tanstack/react-query'
import * as authApi from '../api/auth'
import { configureApiAuth } from '../api/client'
import type { AuthMe, LoginInput, Membership, Tenant, User } from '../api/types'
import { tokenStore } from './session'

export type AuthStatus = 'loading' | 'authenticated' | 'anonymous'

export interface AuthState {
  status: AuthStatus
  user: User | null
  tenant: Tenant | null
  membership: Membership | null
  memberships: Membership[]
  permissions: string[]
  roles: string[]
}

export interface AuthContextValue extends AuthState {
  login: (input: LoginInput) => Promise<AuthMe>
  logout: () => Promise<void>
  switchTenant: (tenantId: string) => Promise<void>
  reload: () => Promise<void>
  hasPermission: (code: string) => boolean
}

const EMPTY_STATE: AuthState = {
  status: 'loading',
  user: null,
  tenant: null,
  membership: null,
  memberships: [],
  permissions: [],
  roles: [],
}

export const AuthContext = createContext<AuthContextValue | null>(null)

function stateFromMe(me: AuthMe): AuthState {
  return {
    status: 'authenticated',
    user: me.user,
    tenant: me.tenant,
    membership: me.membership,
    memberships: me.memberships,
    permissions: me.permissions,
    roles: me.roles,
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<AuthState>(EMPTY_STATE)
  const mountedRef = useRef(true)

  const expire = useCallback(() => {
    tokenStore.clear()
    queryClient.clear()
    if (mountedRef.current) {
      setState({ ...EMPTY_STATE, status: 'anonymous' })
    }
  }, [queryClient])

  const fetchMe = useCallback(async () => {
    const me = await authApi.me()
    if (mountedRef.current) {
      setState(stateFromMe(me))
    }
    return me
  }, [])

  const refreshAccessToken = useCallback(async () => {
    try {
      await authApi.refresh()
      await fetchMe()
      return true
    } catch {
      return false
    }
  }, [fetchMe])

  const login = useCallback(
    async (input: LoginInput) => {
      await authApi.login(input)
      try {
        const me = await fetchMe()
        queryClient.clear()
        return me
      } catch (error) {
        tokenStore.clear()
        if (mountedRef.current) {
          setState({ ...EMPTY_STATE, status: 'anonymous' })
        }
        throw error
      }
    },
    [fetchMe, queryClient],
  )

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // A revoked/expired session is already logged out locally. Network
      // failures must not trap the user inside the app.
    } finally {
      tokenStore.clear()
      queryClient.clear()
      if (mountedRef.current) {
        setState({ ...EMPTY_STATE, status: 'anonymous' })
      }
    }
  }, [queryClient])

  const switchTenant = useCallback(
    async (tenantId: string) => {
      await authApi.switchTenant(tenantId)
      // Never reuse cached data from the previous tenant.
      queryClient.clear()
      await fetchMe()
    },
    [fetchMe, queryClient],
  )

  const reload = useCallback(async () => {
    await fetchMe()
  }, [fetchMe])

  useEffect(() => {
    mountedRef.current = true
    configureApiAuth({ refresh: refreshAccessToken, onSessionExpired: expire })
    return () => {
      mountedRef.current = false
      configureApiAuth(null)
    }
  }, [expire, refreshAccessToken])

  useEffect(() => {
    let cancelled = false
    async function bootstrap() {
      try {
        // Restores a session from the HttpOnly refresh cookie after reload.
        await authApi.refresh()
        const me = await authApi.me()
        if (!cancelled) {
          setState(stateFromMe(me))
        }
      } catch {
        tokenStore.clear()
        if (!cancelled) {
          setState({ ...EMPTY_STATE, status: 'anonymous' })
        }
      }
    }
    void bootstrap()
    return () => {
      cancelled = true
    }
  }, [])

  const hasPermission = useCallback(
    (code: string) => {
      if (state.permissions.includes('*') || state.permissions.includes(code)) {
        return true
      }
      const resource = code.split(/[.:]/)[0]
      return Boolean(
        resource &&
          (state.permissions.includes(`${resource}:*`) ||
            state.permissions.includes(`${resource}.*`)),
      )
    },
    [state.permissions],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      ...state,
      login,
      logout,
      switchTenant,
      reload,
      hasPermission,
    }),
    [state, login, logout, switchTenant, reload, hasPermission],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth 必须在 AuthProvider 内使用')
  }
  return context
}
