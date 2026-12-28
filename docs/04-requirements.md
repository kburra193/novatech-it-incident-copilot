# 04. Requirements

> Requirements respond to a **fictional** client. Numeric targets are provisional.

Priority uses MoSCoW: **M** must, **S** should, **C** could.

## Business requirements

| ID | Pri | Requirement |
|---|---|---|
| BR-01 | M | Reduce the active engineer effort needed to diagnose and resolve incidents |
| BR-02 | M | Classify and prioritize incidents consistently |
| BR-03 | M | Reuse historical incidents and technical runbooks |
| BR-04 | M | Keep a human accountable for every business action |
| BR-05 | M | Make every recommendation and action auditable |
| BR-06 | S | Make quality, cost and latency measurable centrally |
| BR-07 | S | Improve organizational knowledge from engineer feedback |

## Functional requirements

| ID | Pri | Requirement | Trace |
|---|---|---|---|
| FR-01 | M | Ingest incidents (simulated ServiceNow) and accept manual entry | BR-01 |
| FR-02 | M | Classify category, subcategory, affected service and suggested assignment group, with confidence | BR-02 |
| FR-03 | M | Propose impact, urgency and priority with the reasons; the engineer confirms | BR-02 |
| FR-04 | M | Find similar historical incidents and show why each matches | BR-03 |
| FR-05 | M | Retrieve runbook sections with title, version, last-reviewed date and link | BR-03 |
| FR-06 | M | Analyze a time-bounded log slice: error signatures, timeline, correlated events | BR-01 |
| FR-07 | M | Recommend resolution steps, each cited, with confidence, risks, rollback and open questions | BR-01, BR-05 |
| FR-08 | M | Abstain and escalate when evidence is insufficient or conflicting | BR-04 |
| FR-09 | M | Propose actions as structured payloads; execute only after approval | BR-04 |
| FR-10 | M | Let approvers view the exact payload, edit, approve or reject with a reason | BR-04 |
| FR-11 | M | Keep an append-only audit record of inputs, evidence, outputs, approvals and results | BR-05 |
| FR-12 | M | Capture feedback: accepted, edited, rejected, actual resolution | BR-07 |
| FR-13 | M | Authenticate local development accounts with securely hashed passwords and JWT, and enforce roles | BR-04 |
| FR-14 | S | Show investigation progress and partial results as they arrive | BR-01 |
| FR-15 | S | Draft resolution notes and a knowledge article for curator review | BR-07 |
| FR-16 | S | Correlate with recent deployments (GitHub) and open defects (Jira) | BR-01 |
| FR-17 | S | Emit traces, usage and cost per the telemetry contract | BR-06 |
| FR-18 | C | Admin view for prompt versions and model routing | BR-06 |
| FR-19 | M | Record elapsed resolution time and active handling time as separate fields and metrics | BR-01, BR-06 |
| FR-20 | M | Register no tool that runs system commands or changes infrastructure, and refuse such proposals | BR-04 |
| FR-21 | M | Keep simulated and real authorized integration modes separate, with no fallback between them | BR-04, BR-05 |
| FR-22 | M | Let an administrator create users, assign roles and teams, disable accounts and reset passwords, without changing their own role or status | BR-04 |
| FR-23 | M | Limit incident data, including totals and charts, to the teams the user may see, and record security events (sign-in, sign-out, denied access, user changes) | BR-04, BR-05 |
| FR-24 | M | Compare rule-based, machine-learning and local language model classification on the same cases, and report measured results including missed targets | BR-02, BR-06 |
| FR-25 | M | Keep classification history and per-prediction telemetry without storing ticket text | BR-05, BR-06 |
| FR-26 | M | Classification output is advisory: it never assigns an incident, changes a priority or writes to a record | BR-04 |
| FR-27 | M | Browse and search versioned technical documents by keyword, meaning or both, showing only current versions unless asked | BR-03 |
| FR-28 | M | Apply document access class and team scope before any content is retrieved, ranked, counted or previewed | BR-03, BR-04 |
| FR-30 | M | Detect and redact or refuse credentials and personal data before indexing, embedding, model calls, logging, display and history | BR-04, BR-05 |
| FR-31 | M | Answer troubleshooting questions from authorized current sources with validated citations, abstain when evidence is insufficient, and offer direct and evidence-only modes, with evidence-only the default | BR-01, BR-03, BR-04 |
| FR-32 | M | Keep private, redacted copilot history that is withheld when access to a source is lost | BR-04, BR-05 |
| FR-33 | M | Withhold generated recommendations that match prohibited operational actions, show the authorized sources for human review, and state that factual support is not verified | BR-04, BR-05 |
| FR-29 | M | Return existing text only from retrieval, mark historical incidents as evidence separate from the current one, and never present a similarity score as confidence | BR-03, BR-04 |

## Non-functional requirements

| ID | Pri | Area | Requirement (provisional) |
|---|---|---|---|
| NFR-01 | M | Latency | Triage result p95 ≤ 10 s; full investigation p95 ≤ 90 s on the reference workstation. **Unverified and at risk** on that hardware |
| NFR-02 | S | Throughput | 20 concurrent investigations in a load test with stubbed models |
| NFR-03 | S | Availability | 99.5% pilot target; manual ServiceNow work continues if the copilot is down |
| NFR-04 | M | Degradation | A failed source or agent yields a partial result that names what is missing |
| NFR-05 | M | Security | TLS in transit, encryption at rest in deployed environments, no secrets in the repository; passwords hashed with Argon2id; short-lived signed JWTs with revocable refresh tokens; login rate limiting; no default passwords |
| NFR-06 | M | Privacy | Redact secrets and personal data before embedding, model calls and telemetry |
| NFR-07 | M | Access control | Retrieval filtered by the requesting user's permissions before content reaches a model |
| NFR-08 | M | Auditability | Every action traceable to approver, payload hash, evidence and versions |
| NFR-09 | M | Reproducibility | Record model, prompt, graph, index and data versions per run |
| NFR-10 | M | Portability | Runs locally with Ollama; no paid service or paid cloud resource required |
| NFR-11 | S | Maintainability | Typed contracts; automated tests in CI |
| NFR-12 | S | Cost | Per-run token and estimated cost recorded; configurable budget ceiling |
| NFR-13 | S | Accessibility | Core workflows target WCAG 2.1 AA |
| NFR-14 | M | Idempotency | Retries never create duplicate tickets or messages |

Capacity check: 12,000 a month is about 400 a day. Assuming 30% arrive in two peak hours, that is about one new incident a minute, well within NFR-02. Real arrival patterns are unknown.

## Technical requirements

| ID | Requirement |
|---|---|
| TR-01 | React and TypeScript single-page application |
| TR-02 | Python FastAPI service with an OpenAPI specification; streaming progress events |
| TR-03 | PostgreSQL with pgvector for records, embeddings, checkpoints and audit |
| TR-04 | Redis for caching, rate limits, locks and job queueing; never the system of record |
| TR-05 | LangGraph for the investigation workflow, with persisted state and approval interrupts |
| TR-06 | MCP servers wrap enterprise tools; schemas validated on input and output |
| TR-07 | Model provider interface: local Ollama initially; a Bedrock adapter is an optional future addition, disabled by default |
| TR-08 | Docker Compose for local environments (Docker is not yet installed on the reference workstation) |
| TR-09 | GitHub Actions for lint, test, evaluation gate and image build |
| TR-10 | OpenTelemetry traces, metrics and logs |
| TR-11 | Local accounts, password hashing, JWT and server-side RBAC; external SSO (OpenID Connect) is a future enhancement |
| TR-12 | Versioned evaluation datasets and an evaluation runner usable in CI |

## Roles

| Role | View | Investigate | Approve low-risk | Approve high-impact | Administer |
|---|---|---|---|---|---|
| L1 engineer | Own group | Yes | Own incidents | No | No |
| L2/L3 engineer | Permitted services | Yes | Yes | No | No |
| Incident manager | All incidents | Yes | Yes | Yes | No |
| Knowledge curator | Knowledge | No | Knowledge articles | No | No |
| Platform admin | Configuration | No | No | No | Yes |
| Auditor | Audit, read-only | No | No | No | No |

Platform admins cannot approve business actions (separation of duties).

### Roles implemented in Phase 2A

The table above is the target for the full copilot. Phase 2A implements four application roles, which cover viewing and administration only; approval rights arrive with the approval workflow in Phase 4.

| Implemented role | Target role it covers | Data access |
|---|---|---|
| Administrator | Platform admin, plus reading the audit | Configuration and audit; no incident data |
| Incident Manager | Incident manager | All teams |
| IT Engineer | L1 and L2/L3 engineer, not yet distinguished | Assigned teams |
| Viewer | New: read-only, without requester identity or engineer workload | Assigned teams |

Phase 2C adds knowledge access: incident managers and IT engineers read internal documents plus team and restricted documents of their teams (managers: all); viewers read internal and own-team documents but nothing restricted; administrators have none. Knowledge curator and a separate Auditor role are deferred.

## Traceability

Phases are defined in the [implementation plan](08-implementation-plan.md); metric IDs in the [evaluation strategy](06-evaluation-strategy.md).

| Requirement | Phase | Verified by |
|---|---|---|
| FR-01 | 1, 3B | Ingestion tests (done); manual entry tests (done, 3B.1) |
| FR-02 | 2B, 3B | Classification tests (done); Q-01. Category and team only: no subcategory, no affected-service prediction |
| FR-03 | 2B, 3B | Priority from given impact and urgency (done); proposing impact and urgency, Q-02 and Q-03 (Phase 3B) |
| FR-04 | 2C, 3B | Q-05 measured (8 cases). Results show text, root cause and resolution; an explanation of why each matches is not built |
| FR-05 | 2C | Q-04 measured; document version, review date and link tests (done) |
| FR-06 | 3B | Q-06 |
| FR-07 | 3, 3B | Q-08 and Q-09 assessed by the author; cited steps and missing information built. Confidence, risks and rollback fields, and Q-07 and Q-12 at scale, are not (Phase 3B) |
| FR-08 | 3 | Q-10, Q-11 on the generation suite |
| FR-09 | 4 | G-01 |
| FR-10 | 4 | Approval and tamper tests |
| FR-11 | 4 | Audit completeness tests |
| FR-12 | 5 | Feedback capture tests |
| FR-13 | 2A | Authentication and role tests (done) |
| FR-14 | 3B | Streaming end-to-end test |
| FR-15 | 6 | Curator review test |
| FR-16 | 3B | Correlation scenario tests |
| FR-17 | 5 | Telemetry contract tests |
| FR-18 | 7 | Admin view tests |
| FR-19 | 1 | Schema and metric tests |
| FR-20 | 4 | G-05 |
| FR-21 | 4 | Mode isolation tests |
| FR-22 | 2A | User administration tests (done) |
| FR-23 | 2A | Cross-team, aggregate and audit tests (done) |
| FR-24 | 2B | Evaluation and metric tests (done) |
| FR-25 | 2B | History and telemetry tests (done) |
| FR-26 | 2B | No-write test with a steered model answer (done) |
| FR-27 | 2C | Version, ranking and failure tests; frozen retrieval suite (done) |
| FR-28 | 2C | Access, aggregate and score-leak tests; unauthorized count in the suite (done) |
| FR-29 | 2C | API and browser checks (done) |
| FR-30 | 3 | Synthetic secret tests; canaries in the generation suite (done) |
| FR-31 | 3 | Citation, abstention and failure tests; frozen generation suite (done) |
| FR-32 | 3 | History ownership and revoked-access tests (done) |
| FR-33 | 3 | Safety-screen regression tests, recorded-answer replay, stub-model browser checks (done) |
| NFR-01 | 3, 6 | M-01, M-02. Copilot latency measured |
| NFR-02 | 6 | Load test |
| NFR-03 | 6 | Outage drill |
| NFR-04 | 3, 6 | M-03, failure injection |
| NFR-05 | 2A, 6 | Secret scan and authentication tests (done); TLS, encryption at rest and threat review (Phase 6) |
| NFR-06 | 3 | G-04 on synthetic canaries (done). Pattern based: not complete data-loss prevention |
| NFR-07 | 2A, 2C | API data scoping tests (done); G-02 on retrieval (done, synthetic cases) |
| NFR-08 | 4 | Audit completeness tests |
| NFR-09 | 3 | Run record version check |
| NFR-10 | 1 | Clean-machine local start |
| NFR-11 | 1, 5 | Type checks and tests (done locally); CI (Phase 5) |
| NFR-12 | 5 | M-04, budget limit test |
| NFR-13 | 6 | Accessibility check |
| NFR-14 | 4 | Retry and replay tests |
| TR-01 | 1 | Production build |
| TR-02 | 1, 3B | API tests (Phase 1); streaming progress (Phase 3B) |
| TR-03 | 1, 3 | Migration tests on SQLite, retrieval behind a repository interface; PostgreSQL and pgvector untested |
| TR-04 | 3B | Integration tests |
| TR-05 | 3B | Routing and trajectory tests (done, 3B.1); approval interrupts (Phase 4) |
| TR-06 | 3B | Tool schema tests |
| TR-07 | 2B, 3B | Local Ollama client tests (done); provider interface with a second provider (Phase 3B) |
| TR-08 | 6 | Stack start check |
| TR-09 | 5 | Pipeline run |
| TR-10 | 5 | Trace export test |
| TR-11 | 2A | Authentication and role tests (done) |
| TR-12 | 2B, 5 | Frozen suite hash and evaluation runner tests (done); runner in CI (Phase 5) |
