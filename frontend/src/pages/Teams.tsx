import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { query, useApi } from '../api'
import { useSession } from '../auth'
import { Async, Empty, PageHeader, Pager, SortHeader } from '../components'
import { compliancePercent } from '../format'
import type { Page, TeamSummary, Workload } from '../types'

export default function Teams() {
  const showEngineers = useSession().can('engineers.read')
  const [params, setParams] = useSearchParams()
  const teamId = params.get('team') ?? ''
  const [sorting, setSorting] = useState({ sort: 'active', order: 'desc' })
  const [page, setPage] = useState(1)
  const teams = useApi<TeamSummary[]>('/teams')
  const engineers = useApi<Page<Workload>>(showEngineers ? `/engineers${query({ team_id: teamId, ...sorting, page, page_size: 20 })}` : null)

  const choose = (id: string) => { setPage(1); setParams(id ? { team: id } : {}) }
  const onSort = (sort: string) => { setPage(1); setSorting((s) => ({ sort, order: s.sort === sort && s.order === 'desc' ? 'asc' : 'desc' })) }
  const header = (label: string, field: string) => <SortHeader label={label} field={field} {...sorting} onSort={onSort} />
  const name = teams.data?.find((t) => String(t.id) === teamId)?.name

  return (
    <>
      <PageHeader title="Support teams" />
      <Async state={teams}>
        {(data) => data.length === 0 ? <Empty>No teams are loaded.</Empty> : (
          <div className="team-grid">
            {data.map((t) => (
              <button key={t.id} type="button" className="team" aria-pressed={String(t.id) === teamId} onClick={() => choose(String(t.id) === teamId ? '' : String(t.id))}>
                <strong>{t.name}</strong>
                <span className="muted">{t.description}</span>
                <span className="team-figures">
                  <span><b>{t.engineers}</b> engineers</span>
                  <span><b>{t.active_incidents}</b> active</span>
                  <span><b>{t.unassigned_incidents}</b> unassigned</span>
                </span>
                <span>Response {compliancePercent(t.response_sla)}, resolution {compliancePercent(t.resolution_sla)}</span>
              </button>
            ))}
          </div>
        )}
      </Async>
      {showEngineers && <section className="panel">
        <div className="panel-head">
          <h2>{name ? `Engineers in ${name}` : 'All engineers'}</h2>
          {teamId && <button type="button" className="link-button" onClick={() => choose('')}>Show all teams</button>}
        </div>
        <Async state={engineers}>
          {(data) => (
            <>
              <div className="scroll">
                <table>
                  <thead><tr>{header('Engineer', 'name')}<th scope="col">Team</th>{header('Level', 'level')}{header('Active', 'active')}{header('Resolved', 'resolved')}</tr></thead>
                  <tbody>
                    {data.items.map((e) => (
                      <tr key={e.engineer_id}>
                        <td><Link to={`/incidents?assignee_id=${e.engineer_id}`}>{e.name}</Link></td>
                        <td>{e.team}</td><td>{e.level}</td><td>{e.active}</td><td>{e.resolved}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
            </>
          )}
        </Async>
      </section>}
    </>
  )
}
