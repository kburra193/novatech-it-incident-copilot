import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans-condensed/600.css'
import './styles.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import { useApi } from './api'
import { Empty } from './components'
import Dashboard from './pages/Dashboard'
import IncidentDetail from './pages/IncidentDetail'
import Incidents from './pages/Incidents'
import Services from './pages/Services'
import Sla from './pages/Sla'
import Teams from './pages/Teams'
import type { Meta } from './types'

const NAV = [
  ['/', 'Executive dashboard'],
  ['/incidents', 'Incident explorer'],
  ['/services', 'Service catalog'],
  ['/sla', 'SLA dashboard'],
  ['/teams', 'Support teams'],
]

function App() {
  const meta = useApi<Meta>('/meta')
  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <aside className="rail">
        <p className="brand">NovaTech<span>IT Operations</span></p>
        <nav aria-label="Main">
          {NAV.map(([to, label]) => <NavLink key={to} to={to} end={to === '/'}>{label}</NavLink>)}
        </nav>
        <div className="provenance">
          <strong>Simulated environment</strong>
          <p>Fictional company, synthetic data, read-only.</p>
          {meta.data?.database_is_fallback && <p className="fallback">SQLite development fallback. PostgreSQL is the target and is untested.</p>}
        </div>
      </aside>
      <main id="main">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/incidents" element={<Incidents meta={meta.data} />} />
          <Route path="/incidents/:number" element={<IncidentDetail />} />
          <Route path="/services" element={<Services meta={meta.data} />} />
          <Route path="/sla" element={<Sla />} />
          <Route path="/teams" element={<Teams />} />
          <Route path="*" element={<Empty>There is no page at this address. Use the menu to continue.</Empty>} />
        </Routes>
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
