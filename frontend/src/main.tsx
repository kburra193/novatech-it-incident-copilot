import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans-condensed/600.css'
import './styles.css'
import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { useApi } from './api'
import { SessionProvider, useSession } from './auth'
import { Empty } from './components'
import { AccessDenied, Profile } from './pages/Account'
import { Audit, Users } from './pages/Admin'
import Classification from './pages/Classification'
import Copilot from './pages/Copilot'
import Dashboard from './pages/Dashboard'
import IncidentDetail from './pages/IncidentDetail'
import Intake from './pages/Intake'
import Incidents from './pages/Incidents'
import Knowledge, { KnowledgeDocument } from './pages/Knowledge'
import Login from './pages/Login'
import Services from './pages/Services'
import Sla from './pages/Sla'
import Teams from './pages/Teams'
import type { Meta } from './types'

// Navigation follows permissions for convenience only: the API enforces every one of them.
const NAV = [
  ['/', 'Executive dashboard', 'dashboard.read'],
  ['/incidents', 'Incident explorer', 'incidents.read'],
  ['/intake', 'Incident intake', 'workflow.use'],
  ['/classification', 'Classification', 'classification.use'],
  ['/copilot', 'AI Copilot', 'copilot.use'],
  ['/knowledge', 'Knowledge base', 'knowledge.read'],
  ['/services', 'Service catalog', 'services.read'],
  ['/sla', 'SLA dashboard', 'sla.read'],
  ['/teams', 'Support teams', 'teams.read'],
  ['/admin/users', 'User management', 'users.manage'],
  ['/admin/audit', 'Security audit', 'audit.read'],
]

function Guard({ permission, children }: { permission: string; children: ReactNode }) {
  return useSession().can(permission) ? children : <AccessDenied />
}

function Layout() {
  const { user, can, signOut } = useSession()
  const meta = useApi<Meta>('/meta')
  if (!user) return null
  const teams = user.teams.map((t) => t.name).join(', ')
  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <aside className="rail">
        <p className="brand">NovaTech<span>IT Operations</span></p>
        <nav aria-label="Main">
          {NAV.filter(([, , permission]) => can(permission)).map(([to, label]) => <NavLink key={to} to={to} end={to === '/'}>{label}</NavLink>)}
        </nav>
        <div className="account">
          <Link to="/profile"><strong>{user.full_name}</strong></Link>
          <span>{user.role_name}</span>
          <button type="button" onClick={signOut}>Sign out</button>
        </div>
        <div className="provenance">
          <strong>Simulated environment</strong>
          <p>Fictional company, synthetic data. Local development only.</p>
          {meta.data?.database_is_fallback && <p className="fallback">SQLite development fallback. PostgreSQL is the target and is untested.</p>}
        </div>
      </aside>
      <main id="main">
        {can('incidents.read') && !user.all_teams && (
          <p className="scope">{teams ? `Your access is limited to: ${teams}.` : 'No team is assigned to you, so no incident data is shown. Ask an administrator.'}</p>
        )}
        <Routes>
          <Route path="/" element={can('dashboard.read') ? <Dashboard /> : can('users.manage') ? <Navigate to="/admin/users" replace /> : <AccessDenied />} />
          <Route path="/incidents" element={<Guard permission="incidents.read"><Incidents meta={meta.data} /></Guard>} />
          <Route path="/incidents/:number" element={<Guard permission="incidents.read"><IncidentDetail /></Guard>} />
          <Route path="/intake" element={<Guard permission="workflow.use"><Intake /></Guard>} />
          <Route path="/intake/:number" element={<Guard permission="workflow.use"><Intake /></Guard>} />
          <Route path="/classification" element={<Guard permission="classification.use"><Classification /></Guard>} />
          <Route path="/knowledge" element={<Guard permission="knowledge.read"><Knowledge /></Guard>} />
          <Route path="/knowledge/documents/:key" element={<Guard permission="knowledge.read"><KnowledgeDocument /></Guard>} />
          <Route path="/copilot" element={<Guard permission="copilot.use"><Copilot /></Guard>} />
          <Route path="/services" element={<Guard permission="services.read"><Services meta={meta.data} /></Guard>} />
          <Route path="/sla" element={<Guard permission="sla.read"><Sla /></Guard>} />
          <Route path="/teams" element={<Guard permission="teams.read"><Teams /></Guard>} />
          <Route path="/admin/users" element={<Guard permission="users.manage"><Users /></Guard>} />
          <Route path="/admin/audit" element={<Guard permission="audit.read"><Audit /></Guard>} />
          <Route path="/profile" element={<Profile />} />
          <Route path="*" element={<Empty>There is no page at this address. Use the menu to continue.</Empty>} />
        </Routes>
      </main>
    </div>
  )
}

function App() {
  const { status, user, notice, restore } = useSession()
  if (status === 'loading') return <div className="splash" role="status">Checking your session…</div>
  if (status === 'unreachable') {
    return (
      <div className="splash" role="alert">
        <p>The API is not reachable. Check that the backend is running on port 8001.</p>
        <button type="button" onClick={restore}>Try again</button>
      </div>
    )
  }
  // Keyed by user so nothing from a previous account stays on screen.
  return user ? <Layout key={user.id} /> : <Login notice={notice} />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <App />
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
)
