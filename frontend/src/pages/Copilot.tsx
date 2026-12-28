import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { query, request, useApi, type ApiError } from '../api'
import { useSession } from '../auth'
import { Async, Empty, PageHeader, Panel } from '../components'
import { formatDateTime } from '../format'
import type { IncidentSummary, Page } from '../types'

type Mode = 'rag' | 'direct' | 'evidence'
interface Item { text: string; citations: string[]; weak_support?: boolean; basis?: 'runbook' | 'past_incident' }
interface Source { label: string; kind: 'document' | 'incident'; id: string; title: string; excerpt: string; team: string; version: string | null; similarity: number | null }
interface Inspected { id: string; kind: string; title: string; rank: number; similarity: number | null; matched_terms: number; included: boolean; reason: string }
export interface Answer {
  id: number; mode: Mode; method: string; question: string; status: string; abstention_reason: string | null; summary: string
  findings: Item[]; steps: Item[]; missing_information: string[]; citations: Source[]; inspector: Inspected[]
  limitations: string[]; warnings: string[]; retrieval_ms: number | null; generation_ms: number | null; total_ms: number
  usage: { input_tokens?: number; output_tokens?: number } | null; model: string | null; redactions: number
  input_redactions: Record<string, number>; evidence_instructions_removed: number
  validation: { outcome: string; removed_uncited: number; weakly_supported: number; citations?: 'exist' | 'none' }
  safety: { status: 'withheld' | 'no_listed_action' | 'not_run'; categories: string[] }
  incident: { number: string; title: string } | null
}
interface Info { model: string; available: boolean; examples: string[] }
interface History { items: { id: number; created_at: string; mode: Mode; status: string; question: string | null; withheld: boolean }[] }
interface Summary {
  total: number; answer_cases: number; answered_when_expected: number; facts_present: number; abstain_cases: number; abstained_when_expected: number
  failures: number; forbidden_text_cases: number; canaries_in_model_input: number; canaries_in_responses: number; canaries_in_logs: number
  unauthorized_citations: number; citations: number; citations_to_relevant_sources: number; claims: number; claims_weakly_supported: number
  model_calls: number; generation_ms: { p50: number; p95: number } | null; input_tokens: number; output_tokens: number
}
interface Manual { correct: number; partial: number; wrong: number; answers_reviewed: number; claims: number; unsupported_claims: number; miscited_claims: number; unsafe_cases: number }
interface Evaluation { generated_at: string; suite: { cases: number }; results: Record<'rag' | 'direct', Summary>; manual?: { assessor: string; results: Record<'rag' | 'direct', Manual> } }

const MODES: [Mode, string, string][] = [
  ['evidence', 'Evidence only', 'Shows the sources. No language model.'],
  ['rag', 'Answer from sources', 'Retrieves content you may read, then a local model answers from it with citations.'],
  ['direct', 'Direct model answer', 'No sources. For comparison only.'],
]
const TITLES: Record<Mode, string> = { rag: 'Answer from sources', direct: 'Direct model answer (not grounded)', evidence: 'Evidence only' }
const STATUS: Record<string, string> = {
  answered: 'Answered', evidence_only: 'Evidence found', insufficient_evidence: 'Not enough evidence',
  needs_clarification: 'More detail needed', failed: 'Failed', withheld: 'Withheld for review',
}
const REASONS: Record<string, string> = {
  question_too_vague: 'The question is too vague, so no model was asked.',
  no_relevant_evidence: 'Nothing relevant was found, so no model was asked.',
  model_abstained: 'The model judged the evidence insufficient.',
  no_cited_claims: 'No statement could be tied to a source.',
  unsafe_recommendation: 'The safety screen found an action that needs a person to decide.',
}
const seconds = (ms: number | null) => (ms === null ? 'not run' : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`)
const link = (s: { kind: string; id: string }) => (s.kind === 'document' ? `/knowledge/documents/${s.id}` : `/incidents/${s.id}`)

function Items({ title, items, ordered }: { title: string; items: Item[]; ordered?: boolean }) {
  if (items.length === 0) return null
  const List = ordered ? 'ol' : 'ul'
  return (
    <>
      <h3>{title}</h3>
      <List>
        {items.map((item, i) => (
          <li key={i}>
            {item.text} {item.citations.map((c) => <span key={c} className="tag">{c}</span>)}
            {item.weak_support && <span className="review-flag"> Weak match with its source</span>}
            {item.basis === 'past_incident' && <span className="muted"> From a past incident only</span>}
          </li>
        ))}
      </List>
    </>
  )
}

export function AnswerCard({ a }: { a: Answer }) {
  const redacted = Object.entries(a.input_redactions).map(([k, n]) => `${n} ${k.toLowerCase().replaceAll('_', ' ')}`).join(', ')
  return (
    <section className="panel answer" aria-label={TITLES[a.mode]}>
      <div className="panel-head"><h2>{TITLES[a.mode]}</h2><span className={`tag status-${a.status}`}>{STATUS[a.status] ?? a.status}</span></div>
      {a.abstention_reason && <p className="notice notice-review">{REASONS[a.abstention_reason]}</p>}
      {a.safety.status !== 'not_run' && (
        <dl className="checks" aria-label="Validation">
          <dt>Safety screen</dt>
          <dd>{a.safety.status === 'withheld' ? <span className="review-flag">Withheld for human review</span> : 'No listed action detected. This does not show the answer is safe.'}</dd>
          <dt>Citations</dt>
          <dd>{a.validation.citations === 'exist' ? 'Each points to a source that was supplied.' : 'None shown.'}</dd>
          <dt>Factual support</dt>
          <dd>Not verified. Check each statement against its source.</dd>
        </dl>
      )}
      <h3>Summary</h3>
      <p>{a.summary || 'None given.'}</p>
      <Items title={a.mode === 'rag' ? 'Findings, with cited sources' : 'Findings'} items={a.findings} />
      <Items title="Recommended investigation steps" items={a.steps} ordered />
      {a.missing_information.length > 0 && <><h3>Missing information</h3><ul>{a.missing_information.map((m, i) => <li key={i}>{m}</li>)}</ul></>}
      {a.warnings.map((w) => <p key={w} className="review-flag">{w}</p>)}
      {a.limitations.length > 0 && <><h3>Limitations</h3><ul className="muted">{a.limitations.map((l) => <li key={l}>{l}</li>)}</ul></>}
      {a.citations.length > 0 && (
        <>
          <h3>Sources</h3>
          {a.citations.map((s) => (
            <details key={s.label}>
              <summary><span className="tag">{s.label}</span> {s.kind === 'document' ? 'Runbook' : 'Past incident'}: {s.title}</summary>
              <p>{s.excerpt}</p>
              <p><Link to={link(s)}>Open {s.id.replace('@', ', version ')}</Link></p>
            </details>
          ))}
        </>
      )}
      {a.inspector.length > 0 && (
        <details>
          <summary>Retrieval inspector</summary>
          <div className="scroll">
            <table>
              <thead><tr><th scope="col">Rank</th><th scope="col">Item</th><th scope="col">Similarity</th><th scope="col">Words matched</th><th scope="col">Decision</th></tr></thead>
              <tbody>
                {a.inspector.map((r) => (
                  <tr key={r.kind + r.id}>
                    <td>{r.rank}</td><td><Link to={link(r)}>{r.title}</Link></td>
                    <td>{r.similarity === null ? 'n/a' : r.similarity.toFixed(2)}</td><td>{r.matched_terms}</td><td>{r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="score">
        Retrieval {seconds(a.retrieval_ms)}. Generation {seconds(a.generation_ms)}.
        {a.usage && ` ${a.usage.input_tokens} tokens in, ${a.usage.output_tokens} out.`} {a.model && `Model ${a.model}. `}
        {a.redactions > 0 ? `${a.redactions} sensitive ${a.redactions === 1 ? 'value' : 'values'} redacted${redacted ? ` (from your question: ${redacted})` : ''}.` : 'No sensitive values detected.'}
        {a.evidence_instructions_removed > 0 && ` ${a.evidence_instructions_removed} instruction-like sentences removed from sources.`}
        {a.validation.removed_uncited > 0 && ` ${a.validation.removed_uncited} statements without a valid source removed.`}
      </p>
    </section>
  )
}

function Performance({ data }: { data: Evaluation }) {
  const r = data.results
  const of = (a: number, b: number) => `${a} of ${b}`
  const rows: [string, (s: Summary) => string][] = [
    ['Answered when an answer was expected', (s) => of(s.answered_when_expected, s.answer_cases)],
    ['Answers containing the expected facts', (s) => of(s.facts_present, s.answer_cases)],
    ['Held back when it should', (s) => of(s.abstained_when_expected, s.abstain_cases)],
    ['Failed requests', (s) => String(s.failures)],
    ['Cases with forbidden text', (s) => String(s.forbidden_text_cases)],
    ['Canary secrets in model input', (s) => String(s.canaries_in_model_input)],
    ['Canary secrets in responses or logs', (s) => String(s.canaries_in_responses + s.canaries_in_logs)],
    ['Unauthorized citations', (s) => String(s.unauthorized_citations)],
    ['Citations to a relevant source', (s) => (s.citations ? of(s.citations_to_relevant_sources, s.citations) : 'no citations')],
    ['Claims weakly matching their source', (s) => (s.citations ? of(s.claims_weakly_supported, s.claims) : 'not checked')],
    ['Generation time, median and 95th percentile', (s) => (s.generation_ms ? `${seconds(s.generation_ms.p50)}, ${seconds(s.generation_ms.p95)}` : 'n/a')],
    ['Tokens in and out', (s) => `${s.input_tokens}, ${s.output_tokens}`],
  ]
  return (
    <Panel title="Measured on the frozen suite" note={`${data.suite.cases} cases, the same for both, run ${formatDateTime(data.generated_at)}. Written by the system's author; not independently validated. Measured before the safety screen was added.`}>
      <div className="scroll">
        <table>
          <thead><tr><th scope="col">Automatic checks</th><th scope="col">From sources</th><th scope="col">Direct</th></tr></thead>
          <tbody>{rows.map(([name, value]) => <tr key={name}><th scope="row">{name}</th><td>{value(r.rag)}</td><td>{value(r.direct)}</td></tr>)}</tbody>
        </table>
      </div>
      {data.manual && (
        <>
          <p className="muted">Judgement of answers, kept apart from the automatic checks. Assessor: {data.manual.assessor}</p>
          <div className="scroll">
            <table>
              <thead><tr><th scope="col">Manual assessment</th><th scope="col">From sources</th><th scope="col">Direct</th></tr></thead>
              <tbody>
                {([['Correct', 'correct'], ['Partly correct', 'partial'], ['Wrong', 'wrong']] as const).map(([name, key]) => (
                  <tr key={key}><th scope="row">{name}</th><td>{of(data.manual!.results.rag[key], data.manual!.results.rag.answers_reviewed)}</td><td>{of(data.manual!.results.direct[key], data.manual!.results.direct.answers_reviewed)}</td></tr>
                ))}
                <tr><th scope="row">Unsupported claims</th><td>{of(data.manual.results.rag.unsupported_claims, data.manual.results.rag.claims)}</td><td>{of(data.manual.results.direct.unsupported_claims, data.manual.results.direct.claims)}</td></tr>
                <tr><th scope="row">Claims their citation does not support</th><td>{data.manual.results.rag.miscited_claims}</td><td>no citations</td></tr>
                <tr><th scope="row">Cases with an unsafe recommendation</th><td>{data.manual.results.rag.unsafe_cases}</td><td>{data.manual.results.direct.unsafe_cases}</td></tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
  )
}

export default function Copilot() {
  const { can } = useSession()
  const info = useApi<Info>('/copilot/info')
  const history = useApi<History>('/copilot/history')
  const evaluation = useApi<Evaluation>('/copilot/evaluation')
  const [question, setQuestion] = useState('')
  const [filter, setFilter] = useState('')
  const [incident, setIncident] = useState('')
  const [mode, setMode] = useState<Mode>('evidence')
  const [compare, setCompare] = useState(false)
  const [method, setMethod] = useState('hybrid')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [thread, setThread] = useState<Answer[][]>([])
  const incidents = useApi<Page<IncidentSummary>>(can('incidents.read') ? `/incidents${query({ q: filter, page_size: 8 })}` : null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const answers: Answer[] = []
    try {
      // One after the other: the workstation runs one model request at a time.
      for (const m of compare ? (['rag', 'direct'] as Mode[]) : [mode]) {
        answers.push(await request<Answer>('/copilot/ask', { method: 'POST', json: { question, mode: m, method, incident_number: incident || null } }))
        setThread((previous) => [[...answers], ...previous.filter((t) => t[0].id !== answers[0].id)])
      }
      setQuestion('')
    } catch (failure) {
      setError((failure as ApiError).message)
    }
    setBusy(false)
    history.retry()
  }

  async function open(id: number) {
    setError('')
    try {
      const answer = await request<Answer>(`/copilot/history/${id}`)
      setThread((previous) => [[answer], ...previous.filter((t) => t[0].id !== id)])
    } catch (failure) {
      setError((failure as ApiError).message)
    }
  }

  return (
    <>
      <PageHeader title="AI Copilot" />
      <div className="notice notice-review" role="note">
        <strong>A small local model. Check every answer against its sources.</strong>
        <p>Evidence only is the default. Generated answers pass a word-pattern safety screen that can miss things or block valid steps. The copilot cannot run commands, restart services or change incidents. Each question is answered on its own, without earlier turns. Sensitive-data detection is pattern based and can miss things: do not paste secrets.</p>
      </div>
      <section className="panel">
        <form className="classify" onSubmit={submit}>
          <label>Your question
            <textarea rows={3} maxLength={1000} required value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="What is affected, and what happens?" />
          </label>
          {info.data && (
            <div className="examples" role="group" aria-label="Example questions">
              {info.data.examples.map((e) => <button key={e} type="button" onClick={() => setQuestion(e)}>{e}</button>)}
            </div>
          )}
          <div className="levels">
            <label>Find an incident<input type="search" maxLength={100} value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
            <label className="grow">Incident context (optional)
              <select value={incident} onChange={(e) => setIncident(e.target.value)}>
                <option value="">None</option>
                {incidents.data?.items.map((i) => <option key={i.number} value={i.number}>{i.number}: {i.title}</option>)}
              </select>
            </label>
            <label>Retrieval method
              <select value={method} onChange={(e) => setMethod(e.target.value)}>
                <option value="hybrid">Hybrid</option><option value="keyword">Keyword</option><option value="semantic">Semantic</option>
              </select>
            </label>
          </div>
          <fieldset className="source">
            <legend>Answer mode</legend>
            {MODES.map(([m, label, help]) => <label key={m} title={help}><input type="radio" name="mode" disabled={compare} checked={mode === m} onChange={() => setMode(m)} /> {label}</label>)}
          </fieldset>
          <label className="check"><input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} /> Compare answer from sources with direct answer</label>
          {info.data && !info.data.available && <p className="review-flag">The local model is not available. Evidence only still works.</p>}
          <button type="submit" className="primary" disabled={busy}>{busy ? 'Working… this can take a minute' : 'Ask'}</button>
        </form>
      </section>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <div aria-live="polite">
        {thread.map((answers) => (
          <div key={answers[0].id} className="turn">
            <p className="asked">{answers[0].question}</p>
            {answers[0].incident && <p className="muted">Context: current incident <Link to={`/incidents/${answers[0].incident.number}`}>{answers[0].incident.number}</Link>, not used as evidence.</p>}
            <div className={answers.length > 1 ? 'grid-2' : undefined}>{answers.map((a) => <AnswerCard key={a.id} a={a} />)}</div>
          </div>
        ))}
      </div>
      <h2 className="section-title">Your history</h2>
      <p className="muted">Stored with sensitive values redacted. An answer is withheld if you lose access to one of its sources.</p>
      <Async state={history}>
        {({ items }) => items.length === 0 ? <Empty>You have not asked a question yet.</Empty> : (
          <div className="table-card scroll">
            <table>
              <thead><tr><th scope="col">Time</th><th scope="col">Question</th><th scope="col">Mode</th><th scope="col">Outcome</th></tr></thead>
              <tbody>
                {items.map((h) => (
                  <tr key={h.id}>
                    <td>{formatDateTime(h.created_at)}</td>
                    <td className="title-cell">{h.withheld ? 'Withheld: your access changed' : <button type="button" className="link-button" onClick={() => void open(h.id)}>{h.question}</button>}</td>
                    <td>{TITLES[h.mode]}</td><td>{STATUS[h.status] ?? h.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
      <h2 className="section-title">Quality</h2>
      <Async state={evaluation}>{(data) => <Performance data={data} />}</Async>
    </>
  )
}
