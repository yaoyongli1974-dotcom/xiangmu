import { Navigate, createBrowserRouter, type RouteObject } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { PublicOnly, RequireAuth } from './auth/guards'
import { AuditPage } from './pages/AuditPage'
import { ContractDetailPage } from './pages/ContractDetailPage'
import { ContractsPage } from './pages/ContractsPage'
import { CostsPage } from './pages/CostsPage'
import { DashboardPage } from './pages/DashboardPage'
import { DocumentCenterPage } from './pages/DocumentCenterPage'
import { EnterpriseWorkbenchPage } from './pages/EnterpriseWorkbenchPage'
import { ForbiddenPage, NotFoundPage } from './pages/ErrorPages'
import { LoginPage } from './pages/LoginPage'
import { OrganizationMembersPage } from './pages/OrganizationMembersPage'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { ProjectDetailPage } from './pages/ProjectDetailPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { ReceivablesPage } from './pages/ReceivablesPage'
import { RolesPage } from './pages/RolesPage'
import { TenantsPage } from './pages/TenantsPage'

export const routes: RouteObject[] = [
  {
    path: '/login',
    element: <PublicOnly />,
    children: [{ index: true, element: <LoginPage /> }],
  },
  {
    path: '/',
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <Navigate to="/dashboard" replace /> },
          { path: 'dashboard', element: <DashboardPage /> },
          { path: 'enterprise-workbench', element: <EnterpriseWorkbenchPage /> },
          { path: 'tenants', element: <TenantsPage /> },
          { path: 'organizations', element: <OrganizationsPage /> },
          { path: 'organizations/members', element: <OrganizationMembersPage /> },
          { path: 'projects', element: <ProjectsPage /> },
          { path: 'projects/:id', element: <ProjectDetailPage /> },
          { path: 'contracts', element: <ContractsPage /> },
          { path: 'contracts/:id', element: <ContractDetailPage /> },
          { path: 'receivables', element: <ReceivablesPage /> },
          { path: 'costs', element: <CostsPage /> },
          { path: 'documents', element: <DocumentCenterPage /> },
          { path: 'settings/roles', element: <RolesPage /> },
          { path: 'settings/audit', element: <AuditPage /> },
          { path: '403', element: <ForbiddenPage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
  { path: '*', element: <NotFoundPage standalone /> },
]

export const router = createBrowserRouter(routes)
