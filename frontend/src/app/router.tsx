import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from '../components/auth/ProtectedRoute'
import { DashboardLayout } from '../components/layout/DashboardLayout'
import { NAVIGATION_ITEMS } from '../config/navigation'
import { useAuth } from '../hooks/useAuth'
import { ChangePasswordPage } from '../pages/auth/ChangePasswordPage'
import { ForgotPasswordPage } from '../pages/auth/ForgotPasswordPage'
import { LoginPage } from '../pages/auth/LoginPage'
import { ResetPasswordPage } from '../pages/auth/ResetPasswordPage'
import { ModulePlaceholderPage } from '../pages/ModulePlaceholderPage'
import { AdministrationPage } from '../pages/AdministrationPage'
import { DataImportsPage } from '../pages/DataImportsPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { OverviewPage } from '../pages/OverviewPage'
import { TransactionsPage } from '../pages/TransactionsPage'

function AuthenticatedIndexRedirect() {
  const { user, activeMembership } = useAuth()
  if (user?.is_super_admin && !activeMembership) {
    return <Navigate to="/administration" replace />
  }
  return <Navigate to="/overview" replace />
}

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route
        path="/change-password"
        element={
          <ProtectedRoute allowPasswordChangePending>
            <ChangePasswordPage />
          </ProtectedRoute>
        }
      />

      <Route element={<ProtectedRoute />}>
        <Route element={<DashboardLayout />}>
          <Route index element={<AuthenticatedIndexRedirect />} />
          {NAVIGATION_ITEMS.map((item) => {
            const page =
              item.id === 'overview' ? (
                <OverviewPage />
              ) : item.id === 'data-imports' ? (
                <DataImportsPage />
              ) : item.id === 'transactions' ? (
                <TransactionsPage />
              ) : item.id === 'administration' ? (
                <AdministrationPage />
              ) : (
                <ModulePlaceholderPage item={item} />
              )

            const guardedPage =
              item.id === 'administration' ? (
                <ProtectedRoute allowAdministrationAccess>{page}</ProtectedRoute>
              ) : (
                <ProtectedRoute requireWorkspaceMembership>
                  {page}
                </ProtectedRoute>
              )

            return <Route key={item.id} path={item.path} element={guardedPage} />
          })}
          <Route
            path="/data-imports/:batchId"
            element={
              <ProtectedRoute requireWorkspaceMembership>
                <DataImportsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/data-imports/:batchId/files/:fileId"
            element={
              <ProtectedRoute requireWorkspaceMembership>
                <DataImportsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/transactions/:documentType/:documentId"
            element={
              <ProtectedRoute requireWorkspaceMembership>
                <TransactionsPage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
