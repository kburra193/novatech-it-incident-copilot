import { useState, type FormEvent } from 'react'
import { query, request, useApi, type ApiError } from '../api'
import { useSession } from '../auth'
import { Async, Empty, PageHeader, Pager } from '../components'
import { formatDateTime } from '../format'
import type { Page, Ref } from '../types'

interface User { id: number; username: string; full_name: string; role: string; role_name: string; is_active: boolean; teams: Ref[]; last_login_at: string | null }
interface Options { roles: { key: string; name: string; description: string }[]; teams: Ref[] }
interface AuditEntry { id: number; occurred_at: string; event_type: string; outcome: string; reason: string | null; actor: string; target: string | null; detail: Record<string, unknown> | null; request_id: string | null }

type Editing = User | 'new' | null

function UserForm({ editing, options, onDone, onClose }: { editing: User | 'new'; options: Options; onDone: (message: string) => void; onClose: () => void }) {
  const { user: me } = useSession()
  const existing = editing === 'new' ? undefined : editing
  const self = existing?.id === me?.id
  const [form, setForm] = useState({
    username: '', password: '',
    full_name: existing?.full_name ?? '',
    role: existing?.role ?? 'viewer',
    team_ids: existing?.teams.map((t) => t.id) ?? [],
    is_active: existing?.is_active ?? true,
  })
  const [error, setError] = useState('')

  async function run(action: () => Promise<unknown>, message: string) {
    setError('')
    try {
      await action()
      onDone(message)
    } catch (failure) {
      setError((failure as ApiError).message)
    }
  }

  function save(event: FormEvent) {
    event.preventDefault()
    const { username, password, full_name, role, team_ids, is_active } = form
    if (!existing) {
      run(() => request('/admin/users', { method: 'POST', json: { username, password, full_name, role, team_ids } }), `Created ${username}.`)
    } else {
      const json = self ? { full_name, team_ids } : { full_name, role, team_ids, is_active }
      run(() => request(`/admin/users/${existing.id}`, { method: 'PATCH', json }), `Saved ${existing.username}.`)
    }
  }

  const passwordField = (
    <label>
      {existing ? 'New password' : 'Temporary password'}
      <input type="password" autoComplete="new-password" minLength={12} maxLength={128} required={!existing} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
    </label>
  )

  return (
    <section className="panel drawer">
      <div className="panel-head">
        <h2>{existing ? `Edit ${existing.username}` : 'Add a user'}</h2>
        <button type="button" className="link-button" onClick={onClose}>Close</button>
      </div>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <form className="form" onSubmit={save}>
        {!existing && <label>Username<input required pattern="[a-z0-9][a-z0-9._\-]{2,49}" title="3 to 50 lower-case letters, digits, dots, dashes or underscores" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></label>}
        <label>Full name<input required maxLength={80} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></label>
        <label>Role
          <select value={form.role} disabled={self} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {options.roles.map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}
          </select>
          <span>{options.roles.find((r) => r.key === form.role)?.description}</span>
        </label>
        {!existing && passwordField}
        <fieldset>
          <legend>Team access (incident managers see all teams regardless)</legend>
          {options.teams.map((t) => (
            <label key={t.id} className="check">
              <input type="checkbox" checked={form.team_ids.includes(t.id)} onChange={(e) => setForm({ ...form, team_ids: e.target.checked ? [...form.team_ids, t.id] : form.team_ids.filter((id) => id !== t.id) })} />
              {t.name}
            </label>
          ))}
        </fieldset>
        {existing && (
          <label className="check"><input type="checkbox" checked={form.is_active} disabled={self} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />Account is active</label>
        )}
        {self && <p className="muted">You cannot change your own role or deactivate yourself.</p>}
        <button type="submit" className="primary">{existing ? 'Save changes' : 'Add user'}</button>
      </form>
      {existing && (
        <form className="form" onSubmit={(e) => { e.preventDefault(); run(() => request(`/admin/users/${existing.id}/password`, { method: 'POST', json: { password: form.password } }), `Password reset for ${existing.username}. Their sessions have ended.`) }}>
          {passwordField}
          <button type="submit" disabled={form.password.length < 12}>Reset password</button>
        </form>
      )}
    </section>
  )
}

export function Users() {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Editing>(null)
  const [message, setMessage] = useState('')
  const users = useApi<Page<User>>(`/admin/users${query({ q: search, page, page_size: 20 })}`)
  const options = useApi<Options>('/admin/options')

  return (
    <>
      <PageHeader title="User management">
        <button type="button" className="primary" onClick={() => { setMessage(''); setEditing('new') }}>Add user</button>
      </PageHeader>
      {message && <p className="notice notice-info" role="status">{message}</p>}
      {editing && options.data && (
        <UserForm key={editing === 'new' ? 'new' : editing.id} editing={editing} options={options.data} onClose={() => setEditing(null)}
          onDone={(text) => { setMessage(text); setEditing(null); users.retry() }} />
      )}
      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        <label className="search">Username or name<input type="search" maxLength={50} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} /></label>
      </form>
      <Async state={users}>
        {(data) => data.items.length === 0 ? <Empty>No users match this search.</Empty> : (
          <>
            <div className="table-card scroll">
              <table>
                <thead><tr><th scope="col">User</th><th scope="col">Role</th><th scope="col">Team access</th><th scope="col">Status</th><th scope="col">Last sign-in</th><th scope="col">Action</th></tr></thead>
                <tbody>
                  {data.items.map((u) => (
                    <tr key={u.id}>
                      <td className="stack">{u.full_name}<span>{u.username}</span></td>
                      <td>{u.role_name}</td>
                      <td>{u.role === 'incident_manager' ? 'All teams' : u.teams.map((t) => t.name).join(', ') || 'None'}</td>
                      <td>{u.is_active ? 'Active' : 'Disabled'}</td>
                      <td>{u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</td>
                      <td><button type="button" onClick={() => { setMessage(''); setEditing(u) }} aria-label={`Edit ${u.username}`}>Edit</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </Async>
    </>
  )
}

const EVENT_TYPES = ['auth.login', 'auth.logout', 'auth.refresh', 'access.denied', 'user.created', 'user.updated', 'user.password_reset']

export function Audit() {
  const [filters, setFilters] = useState({ event_type: '', outcome: '' })
  const [page, setPage] = useState(1)
  const audit = useApi<Page<AuditEntry>>(`/admin/audit${query({ ...filters, page, page_size: 25 })}`)
  const select = (key: 'event_type' | 'outcome', label: string, options: string[]) => (
    <label>{label}
      <select value={filters[key]} onChange={(e) => { setFilters({ ...filters, [key]: e.target.value }); setPage(1) }}>
        <option value="">All</option>
        {options.map((o) => <option key={o}>{o}</option>)}
      </select>
    </label>
  )
  return (
    <>
      <PageHeader title="Security audit" />
      <form className="filters">
        {select('event_type', 'Event', EVENT_TYPES)}
        {select('outcome', 'Outcome', ['success', 'failure', 'denied'])}
        <button type="button" onClick={audit.retry}>Refresh</button>
      </form>
      <Async state={audit}>
        {(data) => data.items.length === 0 ? <Empty>No events match these filters.</Empty> : (
          <>
            <div className="table-card scroll">
              <table>
                <thead><tr><th scope="col">Time</th><th scope="col">Event</th><th scope="col">Outcome</th><th scope="col">Actor</th><th scope="col">Target and reason</th><th scope="col">Request ID</th></tr></thead>
                <tbody>
                  {data.items.map((e) => (
                    <tr key={e.id}>
                      <td>{formatDateTime(e.occurred_at)}</td>
                      <td>{e.event_type}</td>
                      <td className={e.outcome === 'success' ? undefined : 'audit-bad'}>{e.outcome}</td>
                      <td>{e.actor}</td>
                      <td className="stack wrap">{e.target ?? e.reason ?? ''}<span>{e.target ? e.reason : ''} {e.detail ? JSON.stringify(e.detail) : ''}</span></td>
                      <td title={e.request_id ?? ''}>{e.request_id?.slice(0, 8)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </Async>
    </>
  )
}
