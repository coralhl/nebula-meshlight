import { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { useI18n } from './i18n'
import { AuthProvider, useAuth } from './auth'
import Layout from './layout'
import { StepUpProvider } from './stepup'

const AuditPage = lazy(() => import('./pages/AuditPage'))
const BackupPage = lazy(() => import('./pages/BackupPage'))
const CasPage = lazy(() => import('./pages/CasPage'))
const CertificatesPage = lazy(() => import('./pages/CertificatesPage'))
const DnsPage = lazy(() => import('./pages/DnsPage'))
const GroupsPage = lazy(() => import('./pages/GroupsPage'))
const InstallPage = lazy(() => import('./pages/InstallPage'))
const InvitationsPage = lazy(() => import('./pages/InvitationsPage'))
const InviteAcceptPage = lazy(() => import('./pages/InviteAcceptPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const MapPage = lazy(() => import('./pages/MapPage'))
const NetworksPage = lazy(() => import('./pages/NetworksPage'))
const OverviewPage = lazy(() => import('./pages/OverviewPage'))
const PeersPage = lazy(() => import('./pages/PeersPage'))
const PoliciesPage = lazy(() => import('./pages/PoliciesPage'))
const ResourcesPage = lazy(() => import('./pages/ResourcesPage'))
const RoutesPage = lazy(() => import('./pages/RoutesPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const SetupKeysPage = lazy(() => import('./pages/SetupKeysPage'))
const UpdatesPage = lazy(() => import('./pages/UpdatesPage'))
const UsersPage = lazy(() => import('./pages/UsersPage'))
const SecurityPage = lazy(() => import('./pages/SecurityPage'))
const SetupWizard = lazy(() => import('./pages/SetupWizard'))

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  const { t } = useI18n()
  if (loading) {
    return <div className="centered muted">{t('Загрузка...')}</div>
  }
  if (!user) return <Navigate to="/login" replace />
  return <>{children}</>
}

export default function App() {
  const { t } = useI18n()
  return (
    <BrowserRouter>
      <AuthProvider>
        <Suspense fallback={<div className="centered muted">{t('Загрузка...')}</div>}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/invite/:token" element={<InviteAcceptPage />} />
          <Route path="/setup" element={<SetupWizard />} />
          <Route
            element={
              <RequireAuth>
                <StepUpProvider>
                  <Layout />
                </StepUpProvider>
              </RequireAuth>
            }
          >
            <Route index element={<OverviewPage />} />
            <Route path="map" element={<MapPage />} />
            <Route path="peers" element={<PeersPage />} />
            <Route path="certificates" element={<CertificatesPage />} />
            <Route path="setup-keys" element={<SetupKeysPage />} />
            <Route path="install" element={<InstallPage />} />
            <Route path="groups" element={<GroupsPage />} />
            <Route path="policies" element={<PoliciesPage />} />
            <Route path="resources" element={<ResourcesPage />} />
            <Route path="routes" element={<RoutesPage />} />
            <Route path="dns" element={<DnsPage />} />
            <Route path="networks" element={<NetworksPage />} />
            <Route path="cas" element={<CasPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="updates" element={<UpdatesPage />} />
            <Route path="audit" element={<AuditPage />} />
            <Route path="users" element={<UsersPage />} />
            <Route path="invitations" element={<InvitationsPage />} />
            <Route path="security" element={<SecurityPage />} />
            <Route path="backup" element={<BackupPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  )
}