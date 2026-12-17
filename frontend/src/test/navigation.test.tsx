import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { AppShell } from '../components/AppShell'
import { AuthContext } from '../auth/AuthContext'
import { makeAuthValue } from './utils'

function renderShell(permissions: string[], initialEntry = '/') {
  const auth = makeAuthValue({
    permissions,
    hasPermission: (code) =>
      permissions.includes('*') || permissions.includes(code),
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const router = createMemoryRouter(
    [
      {
        path: '/',
        element: <AppShell />,
        children: [
          { index: true, element: <div>首页内容</div> },
          { path: 'contracts/:id', element: <div>合同详情内容</div> },
          { path: 'projects/:id', element: <div>项目详情内容</div> },
        ],
      },
    ],
    { initialEntries: [initialEntry] },
  )
  return render(
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
      <AntdApp>
        <QueryClientProvider client={queryClient}>
          <AuthContext.Provider value={auth}>
            <RouterProvider router={router} />
          </AuthContext.Provider>
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>,
  )
}

describe('AppShell business navigation', () => {
  it('shows business menus according to permissions', () => {
    renderShell([
      'business.read',
      'project.read',
      'contract.read',
      'payment.read',
      'cost.read',
      'document.read',
    ])
    expect(screen.getByRole('link', { name: /经营工作台/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /项目管理/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /合同管理/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /收款管理/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /成本管理/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /文档中心/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '项目' })).not.toBeInTheDocument()
  })

  it('hides business menus the user lacks permission for', () => {
    renderShell(['project.read'])
    expect(screen.getByRole('link', { name: /项目管理/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /经营工作台/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /合同管理/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /收款管理/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /成本管理/ })).not.toBeInTheDocument()
  })

  it('keeps the parent menu selected on subpaths', () => {
    renderShell(
      ['business.read', 'project.read', 'contract.read', 'payment.read', 'cost.read'],
      '/contracts/abc',
    )
    expect(screen.getByText('合同详情内容')).toBeInTheDocument()
    const contractsLink = screen.getByRole('link', { name: /合同管理/ })
    expect(contractsLink.closest('li')).toHaveClass('ant-menu-item-selected')
  })
})
