import { Link } from 'react-router-dom'
import { useApi } from '../api'
import { ComplianceDots } from '../charts'
import { Async, Figure, PageHeader, Panel, PriorityTag } from '../components'
import { compliancePercent, formatMonth, formatNumber, formatPercent } from '../format'
import type { SlaReport } from '../types'

const target = (minutes: number, calendar: string) => {
  if (calendar === '24x7') return minutes < 60 ? `${minutes} min` : `${minutes / 60} h`
  const days = minutes / 480
  return days >= 1 ? `${days} business ${days === 1 ? 'day' : 'days'}` : `${minutes / 60} business hours`
}

export default function Sla() {
  const state = useApi<SlaReport>('/sla')
  return (
    <>
      <PageHeader title="SLA dashboard" asOf={state.data?.as_of} />
      <Async state={state}>
        {(data) => (
          <>
            <section className="board" aria-label="Summary">
              <div className="figures">
                <Figure label="First-response compliance" value={compliancePercent(data.response)} detail={`${formatNumber(data.response.met)} met, ${data.response.breached} missed`} />
                <Figure label="Resolution compliance" value={compliancePercent(data.resolution)} detail={`${formatNumber(data.resolution.met)} met, ${data.resolution.breached} missed`} />
                <Figure label="Clocks still running" value={formatNumber(data.resolution.pending)} detail="Resolution targets not yet due" to="/incidents?sla=pending" />
                <Figure label="Active and breached" value={formatNumber(data.active_breached)} detail="Need attention now" to="/incidents?status=active&sla=breached&sort=opened_at&order=asc" alert={data.active_breached > 0} />
              </div>
            </section>
            <div className="grid-2">
              <section className="panel panel-wide">
                <h2>Targets and compliance by priority</h2>
                <p className="muted panel-note">Business hours are Monday to Friday, 09:00 to 17:00 UTC, with no holiday calendar.</p>
                <div className="scroll">
                  <table>
                    <thead><tr><th scope="col">Priority</th><th scope="col">Response target</th><th scope="col">Response met</th><th scope="col">Resolution target</th><th scope="col">Resolution met</th><th scope="col">Resolution missed</th></tr></thead>
                    <tbody>
                      {data.by_priority.map((p) => (
                        <tr key={p.priority}>
                          <td><PriorityTag value={p.priority} /></td>
                          <td>{target(p.response_minutes, p.calendar)}</td>
                          <td>{compliancePercent(p.response)}</td>
                          <td>{target(p.resolution_minutes, p.calendar)}</td>
                          <td>{compliancePercent(p.resolution)}</td>
                          <td><Link to={`/incidents?priority=${p.priority}&sla=breached`}>{p.resolution.breached}</Link></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
              <Panel title="Compliance by support team" note="First response / resolution." table={{ head: ['Team', 'First response', 'Resolution'], rows: data.by_team.map((t) => [t.team, formatPercent(t.response.percent), formatPercent(t.resolution.percent)]) }}>
                <ComplianceDots rows={data.by_team} />
              </Panel>
              <section className="panel">
                <h2>Compliance by month opened</h2>
                <p className="muted panel-note">The latest months include clocks that are still running.</p>
                <div className="scroll">
                  <table>
                    <thead><tr><th scope="col">Month</th><th scope="col">First response</th><th scope="col">Resolution</th><th scope="col">Running</th></tr></thead>
                    <tbody>
                      {data.by_month.map((m) => (
                        <tr key={m.month}>
                          <td>{formatMonth(m.month)}</td>
                          <td>{compliancePercent(m.response)}</td>
                          <td>{compliancePercent(m.resolution)}</td>
                          <td>{m.resolution.pending}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          </>
        )}
      </Async>
    </>
  )
}
