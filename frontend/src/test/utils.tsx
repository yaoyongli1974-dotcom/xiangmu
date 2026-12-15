import type { ReactElement } from 'react'
import { render } from '@testing-library/react'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import type { AuthContextValue } from '../auth/AuthContext'
import { AuthContext } from '../auth/AuthContext'
import type { AuthMe, Tenant, User } from '../api/types'

export const testUser: User = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'admin@example.com',
  full_name: '测试管理员',
  is_active: true,
}

export const testTenant: Tenant = {
  id: '22222222-2222-4222-8222-222222222222',
  code: 'demo',
  name: '示例租户',
  status: 'active',
}

export const testAuthMe: AuthMe = {
  user: testUser,
  tenant: testTenant,
  membership: {
    id: '33333333-3333-4333-8333-333333333333',
    tenant_id: testTenant.id,
    user_id: testUser.id,
    status: 'active',
    user: testUser,
    tenant: testTenant,
    roles: [],
  },
  memberships: [
    {
      id: '33333333-3333-4333-8333-333333333333',
      tenant_id: testTenant.id,
      user_id: testUser.id,
      status: 'active',
      user: testUser,
      tenant: testTenant,
      roles: [],
    },
  ],
  permissions: ['*'],
  roles: ['tenant_admin'],
}

export function makeAuthValue(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  return {
    status: 'authenticated',
    user: testUser,
    tenant: testTenant,
    membership: testAuthMe.membership,
    memberships: testAuthMe.memberships,
    permissions: ['*'],
    roles: ['tenant_admin'],
    login: async () => testAuthMe,
    logout: async () => {},
    switchTenant: async () => {},
    reload: async () => {},
    hasPermission: () => true,
    ...overrides,
  }
}

export function renderWithProviders(ui: ReactElement, auth: AuthContextValue = makeAuthValue()) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
  return render(
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
      <AntdApp>
        <QueryClientProvider client={queryClient}>
          <AuthContext.Provider value={auth}>
            <MemoryRouter initialEntries={['/']}>{ui}</MemoryRouter>
          </AuthContext.Provider>
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>,
  )
}
