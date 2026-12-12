import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { Spin } from 'antd'
import { useAuth } from './AuthContext'

/** Route guard: unauthenticated users are sent to /login and returned after sign-in. */
export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <div className="centered-page" role="status" aria-live="polite">
        <Spin size="large" tip="正在恢复登录状态…" />
      </div>
    )
  }
  if (status !== 'authenticated') {
    return <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />
  }
  return <Outlet />
}

/** Prevents an authenticated user from seeing the login form again. */
export function PublicOnly() {
  const { status } = useAuth()
  if (status === 'loading') {
    return (
      <div className="centered-page" role="status" aria-live="polite">
        <Spin size="large" tip="正在检查登录状态…" />
      </div>
    )
  }
  if (status === 'authenticated') {
    return <Navigate to="/dashboard" replace />
  }
  return <Outlet />
}
