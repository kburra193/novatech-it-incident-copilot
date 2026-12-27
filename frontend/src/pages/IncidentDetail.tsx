import { Link, useParams } from 'react-router-dom'
import { useApi } from '../api'
import { useSession } from '../auth'
import { Async, PageHeader, PriorityTag, SlaTag, StatusTag } from '../components'
import { formatDateTime, formatMinutes, STATUS_LABELS } from '../format'
import type { IncidentDetail as Detail, SlaState } from '../types'

/** Share of the window between opening and the due time that has been used. */
function SlaClock({ name, opened, due, done, asOf, state }: { name: string; opened: string; due: string; done: string | null; asOf: string; state: SlaState }) {
  const start = Date.parse(opened)
  const used = (Date.parse(done ?? asOf) - start) / (Date.parse(due) - start)
  const scale = Math.max(1, used)
  return (
    <div className="clock">
      <div className="clock-head"><h3>{name}</h3><SlaTag value={state} /></div>
      <div className="clock-track" role="img" aria-label={`${Math.round(used * 100)} percent of the time to the due date used`}>
        <span className={`clock-fill sla-${state}`} style={{ width: `${(used / scale) * 100}%` }} />
        <span className="clock-due" style={{ left: `${(1 / scale) * 100}%` }} />
      </div>
      <dl>
        <div><dt>Due</dt><dd>{formatDateTime(due)}</dd></div>
        <div><dt>{done ? 'Completed' : 'Still running'}</dt><dd>{done ? formatDateTime(done) : `${Math.round(used * 100)}% of the window used`}</dd></div>
      </dl>
    </div>
  )
}

export default function IncidentDetail() {
  const { number = '' } = useParams()
  const state = useApi<Detail>(`/incidents/${encodeURIComponent(number)}`)
  const { can } = useSession()
  return (
    <>
      <p><Link to="/incidents">Back to incident explorer</Link></p>
      <Async state={state}>
        {(i) => (
          <>
            <PageHeader title={i.title} asOf={i.as_of}>
              <div className="tags"><span className="number">{i.number}</span><PriorityTag value={i.priority} /><StatusTag value={i.status} /></div>
            </PageHeader>
            <section className="panel clocks">
              <SlaClock name="First response" opened={i.opened_at} due={i.response_due_at} done={i.first_responded_at} asOf={i.as_of} state={i.response_sla} />
              <SlaClock name="Resolution" opened={i.opened_at} due={i.resolution_due_at} done={i.resolved_at} asOf={i.as_of} state={i.resolution_sla} />
              <p className="muted">{i.priority} targets run on {i.sla_calendar === '24x7' ? 'a 24x7 clock' : 'business hours, Monday to Friday 09:00 to 17:00 UTC'}. The bar shows wall-clock time.</p>
            </section>
            <div className="grid-2">
              <section className="panel">
                <h2>Details</h2>
                <p>{i.description}</p>
                {can('knowledge.read') && <p><Link to={`/knowledge?tab=incidents&incident=${i.number}`}>Find similar resolved incidents</Link></p>}
                <dl className="facts">
                  <div><dt>Affected service</dt><dd><Link to={`/services?service=${i.service_id}`}>{i.service}</Link> (tier {i.service_tier})</dd></div>
                  <div><dt>Category</dt><dd>{i.category}{i.initial_category !== i.category && `, first logged as ${i.initial_category}`}</dd></div>
                  <div><dt>Impact and urgency</dt><dd>{i.impact} impact, {i.urgency} urgency</dd></div>
                  <div><dt>Support team</dt><dd>{i.team}</dd></div>
                  <div><dt>Assignee</dt><dd>{i.assignee ?? 'Unassigned'}</dd></div>
                  <div><dt>Requester</dt><dd>{i.requester ? `${i.requester}, ${i.requester_department}, ${i.requester_office}` : 'Not shown for your role'}</dd></div>
                  <div><dt>Elapsed resolution time</dt><dd>{i.resolved_at ? formatMinutes(i.elapsed_resolution_minutes) : 'Unresolved'}</dd></div>
                  <div><dt>Hands-on handling time (synthetic)</dt><dd>{i.resolved_at ? formatMinutes(i.active_handling_minutes) : 'Unresolved'}</dd></div>
                </dl>
              </section>
              <section className="panel">
                <h2>History</h2>
                <ol className="timeline">
                  {i.events.map((e) => (
                    <li key={e.event_type}>
                      <strong>{e.note}</strong>
                      <span className="muted">{formatDateTime(e.occurred_at)}{e.actor ? `${e.event_type === 'assigned' ? ', to' : ' by'} ${e.actor}` : ''}</span>
                    </li>
                  ))}
                </ol>
              </section>
              <section className="panel">
                <h2>Resolution</h2>
                {i.resolved_at ? (
                  <dl className="facts">
                    <div><dt>Root cause</dt><dd>{i.root_cause}</dd></div>
                    <div><dt>Resolution notes</dt><dd>{i.resolution_notes}</dd></div>
                  </dl>
                ) : <p className="muted">Not resolved yet.</p>}
              </section>
              <section className="panel">
                <h2>Duplicate records</h2>
                {i.related.length === 0 ? <p className="muted">No duplicates are linked.</p> : (
                  <ul className="plain">
                    {i.related.map((r) => (
                      <li key={r.number}>
                        {r.relation === 'duplicate_of' ? 'Duplicate of ' : 'Duplicated by '}
                        <Link to={`/incidents/${r.number}`}>{r.number}</Link> ({STATUS_LABELS[r.status]})
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </>
        )}
      </Async>
    </>
  )
}
