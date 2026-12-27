import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { query, useApi } from '../api'
import { useSession } from '../auth'
import { Async, Empty, PageHeader, SortHeader } from '../components'
import { compliancePercent } from '../format'
import type { Meta, Page, ServiceDetail, ServiceSummary } from '../types'

export default function Services({ meta }: { meta?: Meta }) {
  const canRead = useSession().can('incidents.read')
  const [filters, setFilters] = useState({ q: '', tier: '', team_id: '' })
  const [sorting, setSorting] = useState({ sort: 'name', order: 'asc' })
  const [params, setParams] = useSearchParams()
  const selected = params.get('service')
  const list = useApi<Page<ServiceSummary>>(`/services${query({ ...filters, ...sorting, page_size: 100 })}`)
  const detail = useApi<ServiceDetail>(selected ? `/services/${encodeURIComponent(selected)}` : null)

  const onSort = (sort: string) => setSorting((s) => ({ sort, order: s.sort === sort && s.order === 'asc' ? 'desc' : 'asc' }))
  const header = (label: string, field: string) => <SortHeader label={label} field={field} {...sorting} onSort={onSort} />
  const links = (items: { id: number; name: string }[]) => items.length === 0 ? 'None recorded' : items.map((r) => (
    <button key={r.id} type="button" className="chip" onClick={() => setParams({ service: String(r.id) })}>{r.name}</button>
  ))

  return (
    <>
      <PageHeader title="Service catalog" asOf={meta?.dataset.as_of} />
      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        <label className="search">Service name<input type="search" maxLength={100} value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} /></label>
        <label>Tier
          <select value={filters.tier} onChange={(e) => setFilters({ ...filters, tier: e.target.value })}>
            <option value="">All</option><option value="1">Tier 1, critical</option><option value="2">Tier 2</option><option value="3">Tier 3</option>
          </select>
        </label>
        <label>Owning team
          <select value={filters.team_id} onChange={(e) => setFilters({ ...filters, team_id: e.target.value })}>
            <option value="">All</option>
            {meta?.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </label>
      </form>
      {selected && (
        <section className="panel drawer" aria-live="polite">
          <Async state={detail}>
            {(s) => (
              <>
                <div className="panel-head">
                  <h2>{s.name}</h2>
                  <button type="button" className="link-button" onClick={() => setParams({})}>Close</button>
                </div>
                <p className="muted">Tier {s.tier} {s.kind}, owned by {s.team}. {s.total_incidents === null ? 'Incident figures are outside your access.' : `${s.active_incidents} active of ${s.total_incidents} incidents.`}</p>
                <dl className="facts">
                  <div><dt>Depends on</dt><dd className="chips">{links(s.depends_on)}</dd></div>
                  <div><dt>Used by</dt><dd className="chips">{links(s.used_by)}</dd></div>
                </dl>
                {canRead && s.total_incidents !== null && <p><Link to={`/incidents?service_id=${s.id}`}>View incidents for {s.name}</Link></p>}
              </>
            )}
          </Async>
        </section>
      )}
      <Async state={list}>
        {(data) => data.items.length === 0 ? <Empty>No services match these filters.</Empty> : (
          <div className="table-card scroll">
            <table>
              <thead>
                <tr>
                  {header('Service', 'name')}
                  {header('Tier', 'tier')}
                  <th scope="col">Category</th>
                  <th scope="col">Owning team</th>
                  {header('Active', 'active_incidents')}
                  {header('All incidents', 'total_incidents')}
                  <th scope="col">Resolution SLA</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((s) => (
                  <tr key={s.id} className={String(s.id) === selected ? 'selected' : undefined}>
                    <td><button type="button" className="link-button" onClick={() => setParams({ service: String(s.id) })}>{s.name}</button></td>
                    <td>{s.tier}</td>
                    <td>{s.category}</td>
                    <td>{s.team}</td>
                    <td>{s.active_incidents ?? 'Restricted'}</td>
                    <td>{s.total_incidents ?? 'Restricted'}</td>
                    <td>{s.resolution_sla ? compliancePercent(s.resolution_sla) : 'Restricted'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </>
  )
}
