import { useState, type FormEvent } from 'react'
import { Link, useParams, useNavigate } from 'react-router-dom'
import { request, useApi, type ApiError } from '../api'
import { useSession } from '../auth'
import { Async, Empty, PageHeader, Panel } from '../components'
import { formatDateTime } from '../format'
import type { Page, ServiceSummary } from '../types'
import { AnswerCard, type Answer } from './Copilot'

interface Ticket {
  number: string; created_at: string; title: string; description: string; service: string | null
  team: string | null; impact: string | null; urgency: string | null; redactions: number
}
interface Source { label?: string; kind: 'document' | 'incident'; id: string; title: string; excerpt: string }
interface Evidence { sources?: Source[] }
interface Run {
  id: number; created_at: string; status: string; withheld: boolean; generate: boolean; reason: string | null
  triage: { category: string | null; suggested_team: string | null; team_reason: string; priority: string | null; priority_reason: string; note: string } | null
  knowledge: Evidence | null; history: Evidence | null; resolution: Answer | null
  verification: { safety: string; citations: string; factual_support: string } | null
  missing: string[]; errors: { node: string }[]
  trace: { node: string; duration_ms: number; routed_to?: string }[]
}

const STATUS: Record<string, string> = {
  awaiting_review: 'Ready for engineer review', needs_clarification: 'More detail needed', escalated: 'Escalated to a person',
  failed: 'Failed', running: 'Running', interrupted: 'Interrupted',
}
const REASONS: Record<string, string> = {
  ticket_too_vague: 'The report is too vague to investigate.',
  no_runbook_evidence: 'No current runbook you can read covers this.',
  unsafe_recommendation: 'The safety screen withheld the recommendation.',
  model_abstained: 'The model judged the evidence insufficient.',
  no_cited_claims: 'No generated statement could be tied to a source.',
  sources_not_readable: 'A source could no longer be read, so its content was dropped.',
}
const NODES: Record<string, string> = {
  intake: 'Intake check', triage: 'Triage', knowledge: 'Runbook search', history: 'Past incidents',
  resolution: 'Recommendation', verifier: 'Verifier', clarify: 'Ask for detail', escalate: 'Escalate', review: 'Hand to engineer',
}
const LEVELS = ['high', 'medium', 'low']
const link = (s: Source) => (s.kind === 'document' ? `/knowledge/documents/${s.id}` : `/incidents/${s.id}`)

function Sources({ title, items }: { title: string; items: Source[] }) {
  return (
    <>
      <h3>{title}</h3>
      {items.length === 0 ? <p className="muted">Nothing relevant that you can read.</p> : items.map((s) => (
        <details key={s.id}>
          <summary>{s.title}</summary>
          <p>{s.excerpt}</p>
          <p><Link to={link(s)}>Open {s.id.replace('@', ', version ')}</Link></p>
        </details>
      ))}
    </>
  )
}

function RunView({ run }: { run: Run }) {
  const heading = `Investigation of ${formatDateTime(run.created_at)}`
  if (run.withheld) return <Panel title={heading}><p>Withheld: you cannot read one of the sources this run used.</p></Panel>
  const t = run.triage
  return (
    <>
      <section className="panel answer" aria-label={heading}>
        <div className="panel-head"><h2>{heading}</h2><span className="tag">{STATUS[run.status] ?? run.status}</span></div>
        {run.reason && <p className="notice notice-review">{REASONS[run.reason] ?? run.reason}</p>}
        <p className="muted">Path: {run.trace.filter((s) => s.node !== 'orchestrator').map((s) => NODES[s.node] ?? s.node).join(', then ')}.</p>
        {t && (
          <dl className="checks" aria-label="Triage suggestions">
            <dt>Category</dt><dd>{t.category ?? 'Not agreed. A person decides.'}</dd>
            <dt>Team</dt><dd>{t.suggested_team ?? 'No suggestion'} ({t.team_reason})</dd>
            <dt>Priority</dt><dd>{t.priority ?? 'Not set'} ({t.priority_reason}). Entered values are not verified.</dd>
          </dl>
        )}
        {t && <p className="muted">{t.note}</p>}
        {run.missing?.length > 0 && <><h3>Missing</h3><ul>{run.missing.map((m) => <li key={m}>{m}</li>)}</ul></>}
        {!run.resolution && run.knowledge && <Sources title="Runbook evidence" items={run.knowledge.sources ?? []} />}
        {!run.resolution && run.history && <Sources title="Similar past incidents, not proof of the cause" items={run.history.sources ?? []} />}
      </section>
      {run.resolution && <AnswerCard a={run.resolution} />}
    </>
  )
}

function Detail({ number }: { number: string }) {
  const state = useApi<Ticket & { runs: Run[] }>(`/intake/${number}`)
  const [generate, setGenerate] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function investigate() {
    setBusy(true)
    setError('')
    try {
      await request(`/intake/${number}/run`, { method: 'POST', json: { generate } })
    } catch (failure) {
      setError((failure as ApiError).message)
    }
    setBusy(false)
    state.retry()
  }

  return (
    <>
      <PageHeader title={number} />
      <p><Link to="/intake">All reported incidents</Link></p>
      <Async state={state}>
        {(ticket) => (
          <>
            <Panel title={ticket.title} note={`Reported ${formatDateTime(ticket.created_at)}. ${ticket.service ?? 'Service not given'}${ticket.team ? `, ${ticket.team}` : ''}.`}>
              <p>{ticket.description}</p>
              {ticket.redactions > 0 && <p className="muted">{ticket.redactions} sensitive {ticket.redactions === 1 ? 'value was' : 'values were'} redacted before saving.</p>}
              <label className="check"><input type="checkbox" checked={generate} onChange={(e) => setGenerate(e.target.checked)} /> Also ask the local model for a recommendation (slower, often withheld)</label>
              <button type="button" className="primary" disabled={busy} onClick={() => void investigate()}>{busy ? 'Investigating…' : 'Investigate'}</button>
              {error && <p className="notice notice-error" role="alert">{error}</p>}
            </Panel>
            <div aria-live="polite">
              {ticket.runs.length === 0 ? <Empty>Not investigated yet.</Empty> : <RunView key={ticket.runs[0].id} run={ticket.runs[0]} />}
            </div>
          </>
        )}
      </Async>
    </>
  )
}

function List() {
  const { can } = useSession()
  const navigate = useNavigate()
  const tickets = useApi<Page<Ticket>>('/intake')
  const services = useApi<Page<ServiceSummary>>(can('services.read') ? '/services?page_size=100' : null)
  const [form, setForm] = useState({ title: '', description: '', service_id: '', impact: '', urgency: '' })
  const [error, setError] = useState('')
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    try {
      const made = await request<Ticket>('/intake', { method: 'POST', json: {
        title: form.title, description: form.description, service_id: form.service_id ? Number(form.service_id) : null,
        impact: form.impact || null, urgency: form.urgency || null,
      } })
      navigate(`/intake/${made.number}`)
    } catch (failure) {
      setError((failure as ApiError).message)
    }
  }

  return (
    <>
      <PageHeader title="Incident intake" />
      <div className="notice notice-review" role="note">
        <strong>Reported incidents are kept apart from the simulated history.</strong>
        <p>Nothing is assigned, prioritised or changed automatically. Do not paste secrets: detection is pattern based and can miss things.</p>
      </div>
      <section className="panel">
        <form className="classify" onSubmit={submit}>
          <label>Title<input maxLength={200} required value={form.title} onChange={set('title')} /></label>
          <label>What is affected, and what happens<textarea rows={4} maxLength={2000} required value={form.description} onChange={set('description')} /></label>
          <div className="levels">
            <label className="grow">Service (optional)
              <select value={form.service_id} onChange={set('service_id')}>
                <option value="">Not known</option>
                {services.data?.items.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </label>
            {(['impact', 'urgency'] as const).map((name) => (
              <label key={name}>{name === 'impact' ? 'Impact' : 'Urgency'}
                <select value={form[name]} onChange={set(name)}>
                  <option value="">Not known</option>
                  {LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
                </select>
              </label>
            ))}
          </div>
          <button type="submit" className="primary">Report incident</button>
          {error && <p className="notice notice-error" role="alert">{error}</p>}
        </form>
      </section>
      <h2 className="section-title">Reported incidents</h2>
      <Async state={tickets}>
        {({ items }) => items.length === 0 ? <Empty>Nothing has been reported that you can see.</Empty> : (
          <div className="table-card scroll">
            <table>
              <thead><tr><th scope="col">Number</th><th scope="col">Title</th><th scope="col">Team</th><th scope="col">Reported</th></tr></thead>
              <tbody>
                {items.map((t) => (
                  <tr key={t.number}><td><Link to={`/intake/${t.number}`}>{t.number}</Link></td><td className="title-cell">{t.title}</td><td>{t.team ?? 'Not routed'}</td><td>{formatDateTime(t.created_at)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </>
  )
}

export default function Intake() {
  const { number } = useParams()
  return number ? <Detail key={number} number={number} /> : <List />
}
