import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { useI18n } from './i18n'
import { AuthProvider, useAuth } from './auth'
import Layout from './layout'
import AuditPage from './pages/AuditPage'
import BackupPage from './pages/BackupPage'
import CasPage from './pages/CasPage'
import CertificatesPage from './pages/CertificatesPage'
import DnsPage from './pages/DnsPage'
import GroupsPage from './pages/GroupsPage'
import InstallPage from './pages/InstallPage'
import InvitationsPage from './pages/InvitationsPage'
import InviteAcceptPage from './pages/InviteAcceptPage'
import LoginPage from './pages/LoginPage'
import MapPage from './pages/MapPage'
import NetworksPage from './pages/NetworksPage'
import OverviewPage from './pages/OverviewPage'
import PeersPage from './pages/PeersPage'
import PoliciesPage from './pages/PoliciesPage'
import ResourcesPage from './pages/ResourcesPage'
import RoutesPage from './pages/RoutesPage'
import SettingsPage from './pages/SettingsPage'
import SetupKeysPage from './pages/SetupKeysPage'
import UpdatesPage from './pages/UpdatesPage'
import UsersPage from './pages/UsersPage'
import SecurityPage from './pages/SecurityPage'
import SetupWizard from './pages/SetupWizard'
import { StepUpProvider } from './stepup'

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
      </AuthProvider>
    </BrowserRouter>
  )
}
