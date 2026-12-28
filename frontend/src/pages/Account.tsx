import { Link } from 'react-router-dom'
import { useSession } from '../auth'
import { PageHeader } from '../components'

const PERMISSION_TEXT: Record<string, string> = {
  'incidents.read': 'View incidents',
  'incidents.read_requester': 'See who raised an incident',
  'dashboard.read': 'View the executive dashboard',
  'sla.read': 'View SLA reporting',
  'teams.read': 'View support teams',
  'services.read': 'View the service catalog',
  'engineers.read': 'View engineer workload',
  'scope.all_teams': 'See every team',
  'users.manage': 'Manage users',
  'audit.read': 'Read the security audit',
  'classification.use': 'Run incident classification and view model evaluation',
  'copilot.use': 'Use the AI troubleshooting copilot',
  'knowledge.read': 'Search and read the knowledge base',
  'knowledge.read_restricted': 'Read restricted documents of your teams',
}

export function Profile() {
  const { user } = useSession()
  if (!user) return null
  return (
    <>
      <PageHeader title="Your profile" />
      <section className="panel narrow">
        <dl>
          <div><dt>Name</dt><dd>{user.full_name}</dd></div>
          <div><dt>Username</dt><dd>{user.username}</dd></div>
          <div><dt>Role</dt><dd>{user.role_name}</dd></div>
          <div><dt>Team access</dt><dd>{user.all_teams ? 'All teams' : user.teams.map((t) => t.name).join(', ') || 'None assigned'}</dd></div>
          <div>
            <dt>What your role allows</dt>
            <dd><ul>{user.permissions.map((p) => <li key={p}>{PERMISSION_TEXT[p] ?? p}</li>)}</ul></dd>
          </div>
        </dl>
      </section>
    </>
  )
}

export function AccessDenied() {
  const { user } = useSession()
  return (
    <>
      <PageHeader title="Access denied" />
      <div className="notice notice-error" role="alert">
        <strong>The {user?.role_name} role cannot open this page.</strong>
        <p>If you need it for your work, ask an administrator to change your role.</p>
        <Link to="/">Go to your start page</Link>
      </div>
    </>
  )
}
