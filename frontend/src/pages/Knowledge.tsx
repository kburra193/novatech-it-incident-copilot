import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { query, request, useApi, type ApiError } from '../api'
import { useSession } from '../auth'
import { BarList } from '../charts'
import { Async, Empty, Figure, PageHeader, Panel, PriorityTag } from '../components'
import { formatDateTime, formatNumber } from '../format'
import type { IncidentSummary, Page, Priority } from '../types'

type Method = 'keyword' | 'semantic' | 'hybrid'
type Corpus = 'documents' | 'incidents'
type Tab = 'documents' | 'search' | 'incidents' | 'performance'

interface DocumentMeta {
  key: string; document_id: string; version: string; title: string; category: string; service: string; team: string
  access: 'internal' | 'team' | 'restricted'; status: 'current' | 'superseded'; effective_date: string; last_reviewed: string; source: string
}
interface Document extends DocumentMeta { body: string; current_key: string | null }
interface IncidentMeta { service: string; team: string; category: string; priority: Priority; resolved_at: string; similar_resolved: number }
interface Result {
  kind: 'document' | 'incident'; id: string; title: string; snippet: string; rank: number
  metadata: DocumentMeta & IncidentMeta
  scores: { keyword: number | null; similarity: number | null; fused: number | null; keyword_rank: number | null; semantic_rank: number | null }
}
interface MethodResult { method: Method; outcome: 'ok' | 'empty' | 'degraded' | 'failed'; note: string | null; latency_ms: number; results: Result[] }
interface Search { current_incident: { number: string; title: string; status: string } | null; query: string; methods: MethodResult[] }
interface Info { index_version: string | null; embed_model: string; dimension: number | null; semantic_available: boolean; min_similarity: number; visible_documents: number }
interface Scores { cases: number; reciprocal_rank: number; [metric: string]: number }
interface MethodSummary {
  documents: Scores; incidents: Scores; by_type: Record<string, Scores>; unknown_cases: number; unknown_returned_nothing: number
  unauthorized_results: number; superseded_results: number; errors: number; latency_ms: { p50: number; p95: number }
  cases?: { id: string; type: string; returned: number; scores: Record<string, number> }[]
}
interface Evaluation { generated_at: string; suite: { version: string; cases: number }; results: Record<Method, MethodSummary> }

const METHODS: Method[] = ['keyword', 'semantic', 'hybrid']
const NAMES: Record<Method, string> = { keyword: 'Keyword', semantic: 'Semantic', hybrid: 'Hybrid' }
const HOW: Record<Method, string> = {
  keyword: 'Matches the words you typed.',
  semantic: 'Compares meaning using the local embedding model.',
  hybrid: 'Combines the two rankings.',
}
const ACCESS_TEXT = { internal: 'Internal', team: 'Team only', restricted: 'Restricted' }
const TABS: [Tab, string][] = [['documents', 'Documents'], ['search', 'Search documents'], ['incidents', 'Similar incidents'], ['performance', 'Retrieval performance']]
const date = (value: string) => new Date(value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const millis = (value: number) => (value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`)

const AccessTag = ({ value }: { value: DocumentMeta['access'] }) => <span className={`tag tag-${value}`}>{ACCESS_TEXT[value]}</span>

function Documents() {
  const state = useApi<{ items: DocumentMeta[] }>('/knowledge/documents')
  const [text, setText] = useState('')
  const [category, setCategory] = useState('')
  const [superseded, setSuperseded] = useState(false)
  return (
    <Async state={state}>
      {({ items }) => {
        const shown = items.filter((d) => (superseded || d.status === 'current') && (!category || d.category === category)
          && `${d.document_id} ${d.title} ${d.service} ${d.team}`.toLowerCase().includes(text.trim().toLowerCase()))
        return (
          <>
            <div className="filters">
              <label>Filter by title, service or team<input type="search" value={text} onChange={(e) => setText(e.target.value)} /></label>
              <label>Category
                <select value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="">All categories</option>
                  {[...new Set(items.map((d) => d.category))].sort().map((c) => <option key={c}>{c}</option>)}
                </select>
              </label>
              <label className="check"><input type="checkbox" checked={superseded} onChange={(e) => setSuperseded(e.target.checked)} /> Show superseded versions</label>
            </div>
            <p className="muted">{shown.length} {shown.length === 1 ? 'document' : 'documents'} shown. Only documents you are allowed to read are listed.</p>
            {shown.length === 0 ? <Empty>No document matches these filters.</Empty> : (
              <div className="table-card scroll">
                <table>
                  <thead><tr><th scope="col">Document</th><th scope="col">Category</th><th scope="col">Service</th><th scope="col">Owning team</th><th scope="col">Access</th><th scope="col">Version</th><th scope="col">Effective</th></tr></thead>
                  <tbody>
                    {shown.map((d) => (
                      <tr key={d.key}>
                        <td className="title-cell"><Link to={`/knowledge/documents/${d.key}`}>{d.title}</Link><span>{d.document_id}</span></td>
                        <td>{d.category}</td><td>{d.service}</td><td>{d.team}</td>
                        <td><AccessTag value={d.access} /></td>
                        <td>{d.version}{d.status === 'superseded' && <span className="review-flag">Superseded</span>}</td>
                        <td>{date(d.effective_date)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )
      }}
    </Async>
  )
}

export function KnowledgeDocument() {
  const { key = '' } = useParams()
  const state = useApi<Document>(`/knowledge/documents/${encodeURIComponent(key)}`)
  return (
    <>
      <p><Link to="/knowledge">Back to the knowledge base</Link></p>
      <Async state={state}>
        {(d) => (
          <>
            <PageHeader title={d.title} />
            {d.status === 'superseded' && (
              <div className="notice notice-review" role="note">
                <strong>This version has been superseded. Do not follow it.</strong>
                {d.current_key && <p><Link to={`/knowledge/documents/${d.current_key}`}>Open the current version</Link></p>}
              </div>
            )}
            <div className="document">
              <article className="panel">
                {d.body.split(/^## /m).filter((s) => s.trim()).map((section) => {
                  const [heading, ...rest] = section.split('\n')
                  return (
                    <section key={heading}>
                      <h2>{heading}</h2>
                      {rest.join('\n').trim().split('\n').map((line, i) => <p key={i}>{line}</p>)}
                    </section>
                  )
                })}
              </article>
              <aside className="panel" aria-label="Document details">
                <dl className="compact">
                  {([['Document ID', d.document_id], ['Version', d.version], ['Status', d.status === 'current' ? 'Current' : 'Superseded'],
                    ['Access', ACCESS_TEXT[d.access]], ['Owning team', d.team], ['Service', d.service], ['Category', d.category],
                    ['Effective date', date(d.effective_date)], ['Last reviewed', date(d.last_reviewed)], ['Source', d.source]] as const)
                    .map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
                </dl>
              </aside>
            </div>
          </>
        )}
      </Async>
    </>
  )
}

function ResultItem({ r }: { r: Result }) {
  const s = r.scores
  return (
    <li>
      <p className="result-title">
        <span className="rank">{r.rank}.</span>{' '}
        <Link to={r.kind === 'document' ? `/knowledge/documents/${r.id}` : `/incidents/${r.id}`}>{r.title}</Link>
      </p>
      {r.kind === 'document' ? (
        <p className="result-meta">{r.id.replace('@', ', version ')}. {r.metadata.team}. <AccessTag value={r.metadata.access} />{r.metadata.status === 'superseded' && <span className="review-flag"> Superseded</span>}</p>
      ) : (
        <p className="result-meta">
          {r.id}, resolved {date(r.metadata.resolved_at)}. <PriorityTag value={r.metadata.priority} /> {r.metadata.service}, {r.metadata.team}.
          {r.metadata.similar_resolved > 1 && ` ${formatNumber(r.metadata.similar_resolved)} resolved incidents share this description.`}
        </p>
      )}
      <p>{r.snippet}</p>
      <p className="score">
        {s.keyword !== null && `Keyword score ${s.keyword.toFixed(2)}`}
        {s.similarity !== null && `Similarity ${s.similarity.toFixed(2)}`}
        {s.fused !== null && `Keyword rank ${s.keyword_rank ?? 'none'}, semantic rank ${s.semantic_rank ?? 'none'}`}
      </p>
    </li>
  )
}

function MethodColumn({ m }: { m: MethodResult }) {
  return (
    <section className="panel" aria-label={`${NAMES[m.method]} results`}>
      <div className="panel-head"><h2>{NAMES[m.method]}</h2><span className="muted">{millis(m.latency_ms)}</span></div>
      <p className="muted panel-note">{HOW[m.method]}</p>
      {m.note && <p className="review-flag" role="alert">{m.note}</p>}
      {m.results.length === 0
        ? m.outcome !== 'failed' && <p>No matching content that you can access. Try other words.</p>
        : <ol className="results">{m.results.map((r) => <ResultItem key={r.id} r={r} />)}</ol>}
    </section>
  )
}

function SearchForm({ corpus, info }: { corpus: Corpus; info?: Info }) {
  const { can } = useSession()
  const [params] = useSearchParams()
  const linked = corpus === 'incidents' ? params.get('incident') ?? '' : ''
  const [source, setSource] = useState<'text' | 'incident'>(linked ? 'incident' : 'text')
  const [text, setText] = useState('')
  const [filter, setFilter] = useState(linked)
  const [number, setNumber] = useState(linked)
  const [choice, setChoice] = useState<Method | 'compare'>('hybrid')
  const [superseded, setSuperseded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [found, setFound] = useState<Search>()
  const picking = corpus === 'incidents' && source === 'incident'
  const incidents = useApi<Page<IncidentSummary>>(picking && can('incidents.read') ? `/incidents${query({ q: filter, page_size: 8 })}` : null)

  async function run(event?: FormEvent) {
    event?.preventDefault()
    setBusy(true)
    setError('')
    setFound(undefined)
    try {
      setFound(await request<Search>('/knowledge/search', {
        method: 'POST',
        json: {
          corpus, methods: choice === 'compare' ? METHODS : [choice], include_superseded: superseded,
          ...(picking ? { incident_number: number } : { query: text }),
        },
      }))
    } catch (failure) {
      setError((failure as ApiError).message)
    }
    setBusy(false)
  }

  // Arriving from an incident page runs the search straight away.
  useEffect(() => { if (linked) void run() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <section className="panel">
        <form className="classify" onSubmit={run}>
          {corpus === 'incidents' && (
            <fieldset className="source">
              <legend>Find resolved incidents similar to</legend>
              <label><input type="radio" name="source" checked={source === 'text'} onChange={() => setSource('text')} /> A description</label>
              <label><input type="radio" name="source" checked={source === 'incident'} onChange={() => setSource('incident')} /> An existing incident</label>
            </fieldset>
          )}
          {picking ? (
            <div className="levels">
              <label>Find by number or title<input type="search" maxLength={100} value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
              <label className="grow">Incident
                <select required value={number} onChange={(e) => setNumber(e.target.value)}>
                  <option value="">Choose an incident</option>
                  {incidents.data?.items.map((i) => <option key={i.number} value={i.number}>{i.number}: {i.title}</option>)}
                </select>
              </label>
            </div>
          ) : (
            <label>{corpus === 'documents' ? 'What do you need help with?' : 'Describe the problem'}
              <input type="search" required maxLength={500} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          <fieldset className="source">
            <legend>Search method</legend>
            {METHODS.map((m) => <label key={m}><input type="radio" name="method" checked={choice === m} onChange={() => setChoice(m)} /> {NAMES[m]}</label>)}
            <label><input type="radio" name="method" checked={choice === 'compare'} onChange={() => setChoice('compare')} /> Compare all three</label>
          </fieldset>
          {corpus === 'documents' && <label className="check"><input type="checkbox" checked={superseded} onChange={(e) => setSuperseded(e.target.checked)} /> Include superseded versions</label>}
          {info && !info.semantic_available && <p className="review-flag">Semantic search is not available at the moment. Keyword search works.</p>}
          <button type="submit" className="primary" disabled={busy}>{busy ? 'Searching…' : 'Search'}</button>
        </form>
      </section>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {found && (
        <div aria-live="polite">
          {found.current_incident && (
            <div className="notice notice-info">
              <strong>Current incident: <Link to={`/incidents/${found.current_incident.number}`}>{found.current_incident.number}</Link> {found.current_incident.title}</strong>
              <p>Its description was used as the query. It is not part of the evidence below.</p>
            </div>
          )}
          <h2 className="section-title">{corpus === 'incidents' ? 'Historical evidence: resolved incidents' : 'Ranked results'}</h2>
          <p className="muted">
            {corpus === 'incidents' && 'What fixed an earlier incident may not apply to this one. '}
            Scores order the results. A similarity or keyword score is not the probability that a result is correct.
          </p>
          <div className={found.methods.length > 1 ? 'predictions' : undefined}>{found.methods.map((m) => <MethodColumn key={m.method} m={m} />)}</div>
        </div>
      )}
    </>
  )
}

function Performance({ data }: { data: Evaluation }) {
  const s = (m: Method) => data.results[m]
  const chart = (title: string, value: (r: MethodSummary) => number, display: (v: number) => string, max?: number, note?: string) => (
    <Panel title={title} note={note}>
      <BarList max={max} bars={METHODS.map((m) => ({ key: m, label: NAMES[m], value: value(s(m)), display: display(value(s(m))) }))} />
    </Panel>
  )
  const two = (v: number) => v.toFixed(2)
  const metrics = ['recall@1', 'recall@3', 'recall@5', 'precision@1', 'precision@3', 'precision@5', 'reciprocal_rank']
  const metricName = (m: string) => (m === 'reciprocal_rank' ? 'Mean reciprocal rank' : `${m[0].toUpperCase()}${m.slice(1).replace('@', ' at ')}`)
  const cases = data.results.hybrid.cases
  return (
    <>
      <p className="muted">
        Suite {data.suite.version}: {data.suite.cases} frozen cases, the same for all three methods, run {formatDateTime(data.generated_at)}.
        One author wrote both the documents and the questions from a small synthetic library, so these figures are optimistic and say little about real use.
      </p>
      <div className="model-cards">
        {METHODS.map((m) => (
          <section key={m} className="board" aria-label={`${NAMES[m]} results`}>
            <h2>{NAMES[m]}</h2>
            <div className="figures">
              <Figure label="Documents, recall at 5" value={two(s(m).documents['recall@5'])} detail="Target 0.85" alert={s(m).documents['recall@5'] < 0.85} />
              <Figure label="Incidents, reciprocal rank" value={two(s(m).incidents.reciprocal_rank)} detail="Target 0.70" alert={s(m).incidents.reciprocal_rank < 0.7} />
              <Figure label="Unauthorized results" value={formatNumber(s(m).unauthorized_results)} alert={s(m).unauthorized_results > 0} />
              <Figure label="Superseded results" value={formatNumber(s(m).superseded_results)} alert={s(m).superseded_results > 0} />
            </div>
          </section>
        ))}
      </div>
      <div className="grid-2">
        {chart('Documents, recall at 1', (r) => r.documents['recall@1'], two, 1, 'Share of the relevant documents ranked first.')}
        {chart('Documents, mean reciprocal rank', (r) => r.documents.reciprocal_rank, two, 1, '1.00 means a relevant document is always first.')}
        {chart('Incidents, precision at 5', (r) => r.incidents['precision@5'], two, 1, 'Share of the first five that describe the same kind of fault.')}
        {chart('Latency, 95th percentile', (r) => r.latency_ms.p95, millis, undefined, 'Measured on the reference workstation during evaluation.')}
        {(['documents', 'incidents'] as const).map((corpus) => (
          <Panel key={corpus} title={`${corpus === 'documents' ? 'Document' : 'Incident'} search, ${s('hybrid')[corpus].cases} cases`} wide>
            <div className="scroll">
              <table>
                <thead><tr><th scope="col">Metric</th>{METHODS.map((m) => <th key={m} scope="col">{NAMES[m]}</th>)}</tr></thead>
                <tbody>{metrics.map((metric) => <tr key={metric}><th scope="row">{metricName(metric)}</th>{METHODS.map((m) => <td key={m}>{two(s(m)[corpus][metric])}</td>)}</tr>)}</tbody>
              </table>
            </div>
          </Panel>
        ))}
        <Panel title="Unknown topics" note={`Out of ${s('hybrid').unknown_cases} questions with no answer in the library, how many returned nothing.`} wide>
          <p>{METHODS.map((m) => `${NAMES[m]}: ${s(m).unknown_returned_nothing} of ${s(m).unknown_cases}`).join('. ')}.</p>
        </Panel>
        {cases && (
          <Panel title="Hybrid search by case" note="Shown only to users who can read all the content the suite refers to." wide>
            <div className="scroll">
              <table>
                <thead><tr><th scope="col">Case</th><th scope="col">Type</th><th scope="col">Results</th><th scope="col">Recall at 5</th><th scope="col">Reciprocal rank</th></tr></thead>
                <tbody>{cases.map((c) => <tr key={c.id}><th scope="row">{c.id}</th><td>{c.type.replaceAll('_', ' ')}</td><td>{c.returned}</td><td>{c.scores['recall@5'] === undefined ? 'n/a' : two(c.scores['recall@5'])}</td><td>{c.scores.reciprocal_rank === undefined ? 'n/a' : two(c.scores.reciprocal_rank)}</td></tr>)}</tbody>
              </table>
            </div>
          </Panel>
        )}
      </div>
    </>
  )
}

function PerformanceTab() {
  const state = useApi<Evaluation>('/knowledge/evaluation')
  return <Async state={state}>{(data) => <Performance data={data} />}</Async>
}

export default function Knowledge() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.find(([t]) => t === params.get('tab'))?.[0] ?? 'documents'
  const info = useApi<Info>('/knowledge/info')
  return (
    <>
      <PageHeader title="Knowledge base" />
      <p className="muted">
        Fictional runbooks and resolved synthetic incidents. Search returns existing text only; nothing is generated.
        {info.data && ` You can read ${info.data.visible_documents} document versions. Index ${info.data.index_version ?? 'not built'}.`}
      </p>
      <div className="tabs" role="group" aria-label="Knowledge base views">
        {TABS.map(([t, label]) => <button key={t} type="button" aria-pressed={tab === t} onClick={() => setParams(t === 'documents' ? {} : { tab: t })}>{label}</button>)}
      </div>
      {tab === 'documents' && <Documents />}
      {tab === 'search' && <SearchForm key="documents" corpus="documents" info={info.data} />}
      {tab === 'incidents' && <SearchForm key="incidents" corpus="incidents" info={info.data} />}
      {tab === 'performance' && <PerformanceTab />}
    </>
  )
}
