import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { query, useApi } from '../api'
import { Async, Empty, PageHeader, Pager, PriorityTag, SlaTag, SortHeader, StatusTag } from '../components'
import { formatDateTime, formatMinutes, STATUS_LABELS } from '../format'
import type { IncidentSummary, Meta, Page } from '../types'

// Grouped choices used by the dashboard links.
const STATUS_GROUPS: Record<string, string[]> = { active: ['open', 'assigned', 'in_progress'], done: ['resolved', 'closed'] }
const PRIORITY_GROUPS: Record<string, string[]> = { high: ['P1', 'P2'] }

export default function Incidents({ meta }: { meta?: Meta }) {
  const [params, setParams] = useSearchParams()
  const value = (key: string) => params.get(key) ?? ''
  const sort = value('sort') || 'opened_at'
  const order = value('order') || 'desc'
  const page = Number(value('page')) || 1

  function update(changes: Record<string, string>) {
    setParams((current) => {
      const next = new URLSearchParams(current)
      if (!('page' in changes)) next.delete('page')
      for (const [key, v] of Object.entries(changes)) v ? next.set(key, v) : next.delete(key)
      return next
    }, { replace: true })
  }

  const [search, setSearch] = useState(value('q'))
  useEffect(() => setSearch(params.get('q') ?? ''), [params])
  useEffect(() => {
    if (search === value('q')) return
    const timer = setTimeout(() => update({ q: search }), 300)
    return () => clearTimeout(timer)
  }, [search])

  const status = value('status')
  const priority = value('priority')
  const state = useApi<Page<IncidentSummary>>(
    `/incidents${query({
      q: value('q'),
      status: STATUS_GROUPS[status] ?? status,
      priority: PRIORITY_GROUPS[priority] ?? priority,
      category_id: value('category_id'),
      service_id: value('service_id'),
      team_id: value('team_id'),
      assignee_id: value('assignee_id'),
      sla: value('sla'),
      opened_from: value('opened_from'),
      opened_to: value('opened_to'),
      sort, order, page, page_size: 25,
    })}`,
  )

  const select = (key: string, label: string, options: [string, string][]) => (
    <label>
      {label}
      <select value={value(key)} onChange={(e) => update({ [key]: e.target.value })}>
        <option value="">All</option>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
  )
  const refs = (items: { id: number; name: string }[] = []) => items.map((r): [string, string] => [String(r.id), r.name])
  const onSort = (field: string) => update({ sort: field, order: sort === field && order === 'desc' ? 'asc' : 'desc' })
  const header = (label: string, field: string) => <SortHeader label={label} field={field} sort={sort} order={order} onSort={onSort} />

  return (
    <>
      <PageHeader title="Incident explorer" asOf={meta?.dataset.as_of} />
      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        <label className="search">
          Number or title
          <input type="search" value={search} maxLength={100} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {select('status', 'Status', [['active', 'All active'], ['done', 'Resolved or closed'], ...Object.entries(STATUS_LABELS)])}
        {select('priority', 'Priority', [['high', 'P1 and P2'], ['P1', 'P1'], ['P2', 'P2'], ['P3', 'P3'], ['P4', 'P4']])}
        {select('sla', 'SLA', [['breached', 'Breached'], ['pending', 'Running'], ['met', 'Met']])}
        {select('category_id', 'Category', refs(meta?.categories))}
        {select('service_id', 'Service', refs(meta?.services))}
        {select('team_id', 'Team', refs(meta?.teams))}
        <label>Opened from<input type="date" value={value('opened_from')} onChange={(e) => update({ opened_from: e.target.value })} /></label>
        <label>Opened to<input type="date" value={value('opened_to')} onChange={(e) => update({ opened_to: e.target.value })} /></label>
        <button type="button" onClick={() => setParams({}, { replace: true })}>Clear filters</button>
      </form>
      {value('assignee_id') && <p className="muted">Limited to one engineer. Clear filters to see everyone.</p>}
      <Async state={state}>
        {(data) => data.items.length === 0 ? (
          <Empty>No incidents match these filters. Widen the date range or clear the filters.</Empty>
        ) : (
          <>
            <div className="table-card scroll">
              <table>
                <thead>
                  <tr>
                    {header('Incident', 'number')}
                    {header('Priority', 'priority')}
                    {header('Status', 'status')}
                    <th scope="col">Service and team</th>
                    <th scope="col">Assignee</th>
                    {header('Opened', 'opened_at')}
                    {header('Elapsed', 'elapsed')}
                    {header('Resolution SLA', 'resolution_due_at')}
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((i) => (
                    <tr key={i.number}>
                      <td className="title-cell"><Link to={`/incidents/${i.number}`}>{i.number}</Link><span>{i.title}</span></td>
                      <td><PriorityTag value={i.priority} /></td>
                      <td><StatusTag value={i.status} /></td>
                      <td className="stack">{i.service}<span>{i.team}</span></td>
                      <td>{i.assignee ?? 'Unassigned'}</td>
                      <td>{formatDateTime(i.opened_at)}</td>
                      <td>{i.resolved_at ? formatMinutes(i.elapsed_resolution_minutes) : 'Unresolved'}</td>
                      <td><SlaTag value={i.resolution_sla} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(p) => update({ page: String(p) })} />
          </>
        )}
      </Async>
    </>
  )
}
