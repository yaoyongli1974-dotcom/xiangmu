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
import { lazy, Suspense, type ReactNode } from 'react'

const LazyBusinessWorkspace = lazy(() => import('./pages/ProjectBusinessWorkspace').then((m) => ({ default: m.ProjectBusinessWorkspace })))
const LazyBudget = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.BudgetPage })))
const LazyReconciliation = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.CostReconciliationPage })))
const LazyLabor = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.LaborPage })))
const LazyLaborSettlements = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.LaborSettlementsPage })))
const LazyLaborWork = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.LaborWorkRecordsPage })))
const LazyMaterialReturns = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.MaterialReturnsPage })))
const LazyMaterials = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.MaterialsPage })))
const LazyMaterialStock = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.MaterialStockPage })))
const LazyPayables = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.PayablesPage })))
const LazyApplications = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.PaymentApplicationsPage })))
const LazyProcOrders = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.ProcurementOrdersPage })))
const LazyProcReceipts = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.ProcurementReceiptsPage })))
const LazyProcRequests = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.ProcurementRequestsPage })))
const LazySubMeasurements = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.SubcontractMeasurementsPage })))
const LazySubSettlements = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.SubcontractSettlementsPage })))
const LazySubcontracts = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.SubcontractsPage })))
const LazyPayments = lazy(() => import('./pages/ProjectEnterprisePages').then((m) => ({ default: m.SupplierPaymentsPage })))

function wrapLazy(node: ReactNode) {
  return <Suspense fallback={<div>加载中…</div>}>{node}</Suspense>
}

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
          { path: 'projects/:id/budget', element: wrapLazy(<LazyBudget />) },
          { path: 'projects/:id/procurement/requests', element: wrapLazy(<LazyProcRequests />) },
          { path: 'projects/:id/procurement/orders', element: wrapLazy(<LazyProcOrders />) },
          { path: 'projects/:id/procurement/receipts', element: wrapLazy(<LazyProcReceipts />) },
          { path: 'projects/:id/subcontracts', element: wrapLazy(<LazySubcontracts />) },
          { path: 'projects/:id/subcontracts/measurements', element: wrapLazy(<LazySubMeasurements />) },
          { path: 'projects/:id/subcontracts/settlements', element: wrapLazy(<LazySubSettlements />) },
          { path: 'projects/:id/materials', element: wrapLazy(<LazyMaterials />) },
          { path: 'projects/:id/materials/stock', element: wrapLazy(<LazyMaterialStock />) },
          { path: 'projects/:id/materials/returns', element: wrapLazy(<LazyMaterialReturns />) },
          { path: 'projects/:id/labor', element: wrapLazy(<LazyLabor />) },
          { path: 'projects/:id/labor/work-records', element: wrapLazy(<LazyLaborWork />) },
          { path: 'projects/:id/labor/settlements', element: wrapLazy(<LazyLaborSettlements />) },
          { path: 'projects/:id/payables', element: wrapLazy(<LazyPayables />) },
          { path: 'projects/:id/payment-applications', element: wrapLazy(<LazyApplications />) },
          { path: 'projects/:id/payments', element: wrapLazy(<LazyPayments />) },
          { path: 'projects/:id/cost/reconciliation', element: wrapLazy(<LazyReconciliation />) },
          { path: 'projects/:id/business', element: wrapLazy(<LazyBusinessWorkspace />) },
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
