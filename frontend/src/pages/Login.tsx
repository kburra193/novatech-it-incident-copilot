import { useState, type FormEvent } from 'react'
import { ApiError, login } from '../api'

export default function Login({ notice }: { notice?: string }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(username, password)
    } catch (failure) {
      setError((failure as ApiError).message)
      setPassword('')
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <aside>
        <p className="brand">NovaTech<span>IT Operations</span></p>
        <p>Incidents, service levels and support workload in one place.</p>
        <p className="login-note">Simulated environment. NovaTech is a fictional company and all data is synthetic.</p>
      </aside>
      <main>
        <form onSubmit={submit}>
          <h1>Sign in</h1>
          {notice && <p className="notice notice-info" role="status">{notice}</p>}
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <label>Username<input autoComplete="username" required maxLength={50} value={username} onChange={(e) => setUsername(e.target.value)} autoFocus /></label>
          <label>Password<input type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <button type="submit" className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
          <p className="muted">Local development accounts only. Ask an administrator for access or a password reset.</p>
        </form>
      </main>
    </div>
  )
}
