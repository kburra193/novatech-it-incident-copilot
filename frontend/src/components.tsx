import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { ApiError, Loaded } from './api'
import { formatDateTime, formatNumber, STATUS_LABELS } from './format'
import type { Priority, SlaState, Status } from './types'

export function PageHeader({ title, asOf, children }: { title: string; asOf?: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {asOf && <p className="muted">Position as of {formatDateTime(asOf)}</p>}
      </div>
      {children}
    </header>
  )
}

export function ErrorNotice({ error, retry }: { error: ApiError; retry: () => void }) {
  return (
    <div className="notice notice-error" role="alert">
      <strong>This information could not be loaded.</strong>
      <p>{error.message}</p>
      {error.requestId && <p className="muted">Request ID {error.requestId}</p>}
      <button type="button" onClick={retry}>Try again</button>
    </div>
  )
}

/** Loading and error handling shared by every data view. */
export function Async<T>({ state, children }: { state: Loaded<T>; children: (data: T) => ReactNode }) {
  if (state.error) return <ErrorNotice error={state.error} retry={state.retry} />
  if (state.data === undefined) {
    return state.loading ? <div className="notice" role="status">Loading…</div> : null
  }
  return <div aria-busy={state.loading} className={state.loading ? 'refreshing' : undefined}>{children(state.data)}</div>
}

export const Empty = ({ children }: { children: ReactNode }) => <div className="notice">{children}</div>

export function Panel({ title, note, table, wide, children }: { title: string; note?: string; table?: { head: string[]; rows: (string | number)[][] }; wide?: boolean; children: ReactNode }) {
  const [asTable, setAsTable] = useState(false)
  return (
    <section className={wide ? 'panel panel-wide' : 'panel'}>
      <div className="panel-head">
        <h2>{title}</h2>
        {table && (
          <button type="button" className="link-button" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
            {asTable ? 'Show chart' : 'Show table'}
          </button>
        )}
      </div>
      {note && <p className="muted panel-note">{note}</p>}
      {asTable && table ? (
        <div className="scroll">
          <table>
            <thead><tr>{table.head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
            <tbody>{table.rows.map((row) => <tr key={String(row[0])}>{row.map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : children}
    </section>
  )
}

export function Figure({ label, value, detail, to, alert }: { label: string; value: string; detail?: string; to?: string; alert?: boolean }) {
  const body = (
    <>
      <span className="figure-label">{label}</span>
      <span className={alert ? 'figure-value alert' : 'figure-value'}>{value}</span>
      {detail && <span className="figure-detail">{detail}</span>}
    </>
  )
  return to ? <Link className="figure" to={to}>{body}</Link> : <div className="figure">{body}</div>
}

export const PriorityTag = ({ value }: { value: Priority }) => <span className={`priority priority-${value}`}>{value}</span>
export const StatusTag = ({ value }: { value: Status }) => <span className={`status status-${value}`}>{STATUS_LABELS[value]}</span>

const SLA_TEXT: Record<SlaState, [string, string]> = { met: ['✓', 'Met'], breached: ['!', 'Breached'], pending: ['○', 'Running'] }

export const SlaTag = ({ value }: { value: SlaState }) => (
  <span className={`sla sla-${value}`}><span aria-hidden="true">{SLA_TEXT[value][0]}</span> {SLA_TEXT[value][1]}</span>
)

export function SortHeader({ label, field, sort, order, onSort }: { label: string; field: string; sort: string; order: string; onSort: (field: string) => void }) {
  const active = sort === field
  return (
    <th scope="col" aria-sort={active ? (order === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button type="button" className="sort" onClick={() => onSort(field)}>
        {label}<span aria-hidden="true">{active ? (order === 'asc' ? ' ▲' : ' ▼') : ''}</span>
      </button>
    </th>
  )
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <nav className="pager" aria-label="Pages">
      <span>{formatNumber(total)} {total === 1 ? 'result' : 'results'}, page {page} of {pages}</span>
      <button type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <button type="button" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </nav>
  )
}
