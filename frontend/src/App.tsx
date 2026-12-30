import { Suspense, lazy, type ComponentType, type LazyExoticComponent } from 'react'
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

function PageFallback() {
  const { t } = useI18n()
  return <div className="centered muted">{t('Загрузка...')}</div>
}

function lazyElement(Component: LazyExoticComponent<ComponentType>) {
  return (
    <Suspense fallback={<PageFallback />}>
      <Component />
    </Suspense>
  )
}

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
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={lazyElement(LoginPage)} />
          <Route path="/invite/:token" element={lazyElement(InviteAcceptPage)} />
          <Route path="/setup" element={lazyElement(SetupWizard)} />
          <Route
            element={
              <RequireAuth>
                <StepUpProvider>
                  <Layout />
                </StepUpProvider>
              </RequireAuth>
            }
          >
            <Route index element={lazyElement(OverviewPage)} />
            <Route path="map" element={lazyElement(MapPage)} />
            <Route path="peers" element={lazyElement(PeersPage)} />
            <Route path="certificates" element={lazyElement(CertificatesPage)} />
            <Route path="setup-keys" element={lazyElement(SetupKeysPage)} />
            <Route path="install" element={lazyElement(InstallPage)} />
            <Route path="groups" element={lazyElement(GroupsPage)} />
            <Route path="policies" element={lazyElement(PoliciesPage)} />
            <Route path="resources" element={lazyElement(ResourcesPage)} />
            <Route path="routes" element={lazyElement(RoutesPage)} />
            <Route path="dns" element={lazyElement(DnsPage)} />
            <Route path="networks" element={lazyElement(NetworksPage)} />
            <Route path="cas" element={lazyElement(CasPage)} />
            <Route path="settings" element={lazyElement(SettingsPage)} />
            <Route path="updates" element={lazyElement(UpdatesPage)} />
            <Route path="audit" element={lazyElement(AuditPage)} />
            <Route path="users" element={lazyElement(UsersPage)} />
            <Route path="invitations" element={lazyElement(InvitationsPage)} />
            <Route path="security" element={lazyElement(SecurityPage)} />
            <Route path="backup" element={lazyElement(BackupPage)} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}