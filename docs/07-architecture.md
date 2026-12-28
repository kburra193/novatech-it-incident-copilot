# 07. Architecture

> Proposed design for a **fictional** client. The diagrams show the **target** system; see [implemented so far](#implemented-so-far) for what exists. Current-state and future-state business flows are in [02](02-business-problem.md).

## Implemented so far

Phases 1 to 3B.1. A LangGraph workflow exists; MCP and business write paths do not. Incident data is read-only; the only writes are sessions, audit records, user administration, classification and copilot history, reported incidents and workflow runs, and the search index build.

```mermaid
flowchart LR
    B["Browser: React app on 5174"] -- "/api proxy" --> API["FastAPI on 8001"]
    API --> AUTHN["Token and session check"]
    AUTHN --> AUTHZ["Permission and team scope"]
    AUTHZ --> ORM["SQLAlchemy"]
    ORM --> DB[("SQLite fallback; PostgreSQL is the target")]
    GEN["Seeded generator"] --> DB
    ALEM["Alembic migrations"] --> DB
    API --> AUD[("Audit events")]
    API --> LOG["JSON logs with request and correlation IDs"]
```

### Sign-in and sessions

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as Database
    B->>A: Sign in with username and password
    A->>D: Check rate limit, verify Argon2id hash, create session
    A-->>B: Access token in body, refresh token in HttpOnly cookie
    B->>A: Request with bearer token
    A->>D: Re-read session, user, role and teams
    A-->>B: Data limited to permissions and teams
    B->>A: Refresh when the access token expires
    A->>D: Rotate the refresh token, each usable once
    A-->>B: New access token and cookie
```

| Item | Implementation |
|---|---|
| Passwords | Argon2id (argon2-cffi); 12 to 128 characters, not containing the username |
| Access token | JWT, HS256, 10 minutes; held only in browser memory; carries user and session IDs, **no role** |
| Refresh token | Random and opaque; only its SHA-256 hash is stored; rotated on every use; reuse revokes the session |
| Cookie | `HttpOnly`, `SameSite=Strict`, path `/api/v1/auth`, removed when the browser closes; not `Secure` on local HTTP |
| Session limits | 30 minutes idle, 8 hours absolute |
| Revocation | Logout, disabling, role or team change and password reset end sessions immediately |
| Cross-site requests | Sign-in, refresh and logout require a custom header; no CORS is allowed |
| Guessing | 5 failures per account or 20 per client address in 15 minutes; one message for every failure |
| Signing key | `JWT_SECRET` from the environment, at least 32 characters; the API will not start without it |

### Authorization

- Each data route declares the permission it needs; a test fails if a route outside sign-in and health answers without a token.
- Team scope is a database condition inside every query, so totals, charts, filters and SLA figures cannot include other teams. A test deletes all other teams' incidents and confirms the engineer's responses do not change.
- An incident outside the user's scope returns the same response as one that does not exist.
- The service catalog is visible to all roles, but incident figures are withheld outside the user's scope.

### Audit records

Stored in `audit_events` with time, actor, outcome, reason, target, request ID and correlation ID: sign-in success and failure, logout, refused refresh, denied access, and user creation, change and password reset. Passwords and tokens are never passed to the audit code. Administrators read it in the app.

### Classification

```mermaid
flowchart LR
    T["Ticket text"] --> R["Keyword rules"]
    T --> M["TF-IDF and logistic regression"]
    T --> L["Qwen 2.5 1.5B in local Ollama"]
    R --> C["Category or abstain"]
    M --> C
    L --> V["Schema check"] --> C
    C --> TEAM["Team from service ownership"]
    IU["Recorded or entered impact and urgency"] --> P["Priority matrix"]
    TEAM --> H["Suggestion for a person"]
    P --> H
    H --> REC[("History and telemetry, no ticket text")]
```

| Item | Implementation |
|---|---|
| Model input | Ticket text only; for an existing incident, its description |
| Team | Owner of the named service, else the only team owning the category, else none |
| Priority | Impact and urgency matrix only; never from wording or from a model |
| Abstention | Fewer than 3 words; rules: no match or a tie; TF-IDF: probability below 0.25 or no known words; model: "unclear" |
| Language model | Fixed category list in a JSON schema, validated; temperature 0; 90 s budget; one retry for bad output or a lost connection, none after a timeout; one call at a time |
| Untrusted text | Delimited, delimiters stripped, no tools, loopback address enforced |
| Training | `python -m app.ml.train`; artifact under `data/generated/models`, not in Git |
| Access | `classification.use` for incident managers and IT engineers. An incident outside the user's teams is "not found"; history is the user's own; dataset-wide figures need all-team access |

**Approved boundaries (Phase 2B review).**
- No classification result, from the model or otherwise, may trigger assignment, a priority change or any other write. Using one for automation needs a new review and the Phase 4 approval workflow.
- Incident managers and IT engineers classify incidents they may see; viewers and administrators cannot.
- Subcategory prediction is deferred until suitable training labels exist.
- No approach is approved for production. The model's susceptibility to prompt injection (4 of 6 test cases) is open.

Differences from the target design: there is no redaction yet, because ticket text goes only to a model on this machine; and no rule-set priority floor.

### Knowledge base and retrieval

```mermaid
flowchart LR
    F["Markdown runbooks"] --> IX["Index build, run by hand"]
    INC[("Resolved incidents")] --> IX
    IX --> EMB["all-minilm in local Ollama"]
    IX --> DB[("Documents, chunks, vectors")]
    Q["Query or a visible incident"] --> PERM["Permission and team conditions in SQL"]
    DB --> PERM
    PERM --> KW["BM25"]
    PERM --> SEM["Cosine similarity"]
    KW --> RRF["Reciprocal rank fusion"]
    SEM --> RRF
    RRF --> OUT["Ranked existing text"]
```

| Item | Implementation |
|---|---|
| Access classes | `internal`: any user with `knowledge.read`. `team`: the owning team, or all-team users. `restricted`: as team, plus `knowledge.read_restricted` (not viewers). Administrators have neither |
| Where enforced | In the database query that loads candidates. Ranking, counts and corpus statistics never see other rows; a test removes all restricted content and confirms a viewer's scores do not change |
| Withheld documents | Same "not found" answer as a missing one; the attempt is audited |
| Versions | Only current, effective versions are searched unless superseded ones are requested, and those are labelled |
| Chunking | By heading, at most 90 words, prefixed with title and heading |
| Vector storage | float32 blobs in SQLite, compared in Python. `Repository` is the interface a pgvector implementation would fill |
| Historical incidents | Resolved or closed, within team scope, one result per distinct description, counted within that scope. The current incident is excluded and shown separately |
| Failure | Without embeddings, semantic search reports why and hybrid returns keyword results marked as degraded |
| Index version | Hash of chunk texts, chunker version and model digest; recorded on every search event |
| Evaluation figures | Case-level detail only for all-team users who can read restricted documents |
| Untrusted text | Stored and displayed as plain text. No model reads retrieved content, and nothing in it is executed |
| Caching | No result cache |

Restricted documents are stored unencrypted in the local database and repository, like all other data here. Sensitive-data redaction was added in Phase 3 (below); it does not encrypt or remove source records. Request logs mask incident numbers and document keys, and retrieval events carry internal document IDs only. Audit records keep them, and are never exported.

### Sensitive-data protection

One service (`app.redaction`) detects private keys, credential-bearing connection strings, access tokens, API keys, passwords, email addresses and phone numbers by pattern.

| Boundary | Behaviour |
|---|---|
| Indexing and embedding | Document and incident text is redacted before chunking; vectors of text no longer indexed are deleted. Source documents and incidents are kept unchanged |
| User questions and classification text | A private key is refused; other matches are replaced before retrieval or any model |
| Prompt construction | Evidence is redacted again |
| Generated answers | Redacted before display and before storage |
| Logs and telemetry | Every free-text value is redacted by the log formatter |
| Copilot history | Stores the redacted question and answer only |

An authorized user reading a source document or incident sees the original. **This is heuristic detection, not data-loss prevention:** secrets without a recognisable shape, names, addresses, encoded or split values and unusual formats are missed, and ordinary text can occasionally be redacted by mistake.

### AI Copilot

```mermaid
flowchart TB
    Q["Question and optional visible incident"] --> RD["Redact or refuse"]
    RD --> VG{"Specific enough?"}
    VG -- No --> CL["Ask for detail"]
    VG -- Yes --> RT["Permission-filtered hybrid retrieval"]
    RT --> GATE["Access and current-version check, relevance threshold, bounded context"]
    GATE -- "Nothing relevant" --> AB["Abstain"]
    GATE --> LLM["Qwen 2.5 1.5B, fixed JSON schema"]
    LLM --> VAL["Citation check, redaction, safety screen"]
    VAL --> OUT["Answer for a person"]
    OUT --> H[("Redacted history and content-free telemetry")]
```

| Item | Implementation |
|---|---|
| Modes | Evidence only (default, no model); answer from sources; direct answer (no retrieval, for comparison) |
| Evidence | At most 3 current documents and 2 resolved incidents, 900 words. Documents need similarity of at least 0.35 and incidents 0.55, or clear word overlap when embeddings are unavailable |
| Runbooks and history | Labelled differently; the prompt states that a past incident is not proof of cause |
| Citations | The schema only allows labels of supplied evidence; statements without one are removed. Word overlap below half is marked weak. Neither proves support |
| Untrusted content | Quoted as data, block markers stripped, sentences addressed to a model removed by pattern, no tools |
| Actions | None. There is no tool or write path |
| Safety screen | Word patterns over every generated field, after generation and again when older history is reopened. A match on a restart, command, configuration or access change, credential handling, redaction placeholder or source prohibition withholds the whole answer: later steps may depend on the removed one. Authorized sources stay visible |
| What is checked | That citations point to supplied sources. **Not** that a source supports the statement; the response says `factual_support: not_verified` |
| Limits | One model request at a time, 4,096-token context, 900 output tokens, 180 s timeout, no retry |
| Conversation | Each question is answered on its own; earlier turns are not sent to the model |
| Access | `copilot.use`: incident managers and IT engineers. History is private, and an entry is withheld if any of its sources is no longer visible |

### Not provided

Authentication is for local development only. There is **no TLS, no SSO, no MFA and no independent security review**. These are required before any deployment.

## Current-state systems

```mermaid
flowchart TB
    E["Support engineer"] --> SN["ServiceNow"]
    E --> JR["Jira"]
    E --> GH["GitHub"]
    E --> SL["Slack"]
    E --> SP["SharePoint"]
    E --> LG["Application logs"]
```

The engineer is the integration layer: each system is searched by hand.

## Future-state containers

```mermaid
flowchart TB
    subgraph Client
        UI["React web app"]
    end
    SSO["External SSO, future"]
    subgraph Platform["Copilot platform"]
        API["FastAPI: local accounts, JWT, RBAC"]
        ORCH["LangGraph workflow workers"]
        POL["Policy and approval service"]
        EXE["Action executor, no LLM"]
        GW["Tool gateway"]
        RED["Redaction"]
        PG[("PostgreSQL and pgvector")]
        RD[("Redis")]
    end
    subgraph Models
        OL["Ollama, local"]
        BR["AWS Bedrock, optional future"]
    end
    subgraph Tools["MCP servers"]
        ADP["ServiceNow, Jira, GitHub, Slack, SharePoint, Logs"]
    end
    OTEL["OpenTelemetry collector"]
    AO["AgentOps Platform, future"]

    API -.-> SSO
    UI --> API
    API --> ORCH
    API --> POL
    ORCH --> GW
    ORCH --> RED
    RED --> OL
    RED -.-> BR
    ORCH --> PG
    API --> RD
    POL --> PG
    POL --> EXE
    EXE --> GW
    GW --> ADP
    API --> OTEL
    ORCH --> OTEL
    EXE --> OTEL
    OTEL -.-> AO
```

## Investigation workflow as built (Phase 3B.1)

```mermaid
flowchart TB
    O{"Orchestrator (code)"}
    O <--> I["Intake check"]
    O <--> T["Triage: rules and ML"]
    O <--> K["Runbook search"]
    O <--> H["Past incidents"]
    O <--> R["Recommendation: local model, optional"]
    O <--> V["Verifier (code)"]
    O --> C["Ask for detail"]
    O --> E["Escalate"]
    O --> D["Hand to engineer"]
```

| Topic | Implementation |
|---|---|
| Graph | [LangGraph `StateGraph`](../backend/app/workflow/graph.py) with a typed state; routing is a pure function, at most 25 steps |
| Routing | Too vague: ask for detail. No readable runbook: escalate without calling the model. Model only when requested. Withheld, abstained or unreadable sources: escalate |
| Intake | Text is redacted before saving; private keys are refused. Team comes only from a service the reporter chose |
| Permissions | `workflow.use` (incident manager, IT engineer). Own team's tickets and your own. Retrieval filters before ranking. A stored run is withheld from a reader who cannot see one of its sources |
| Persistence | State and node trace saved to the application database after every node. LangGraph's checkpointer is **not** used, so an interrupted run cannot resume; approval interrupts in Phase 4 need it |
| Failures | A failed node or model gives a partial result naming what is missing. A failed intake or verifier escalates |
| External tracing | LangSmith tracing is forced off in code |
| Not built (3B.2) | MCP servers, log analyst, change correlator, streaming, priority rules from security or outage signals, verifier retry, baseline comparison |

The table below is the target design, most of which is not built.

## Multi-agent responsibilities

The **orchestrator** is a deterministic LangGraph state graph, not a free-form LLM supervisor. Routing, limits and approvals are code.

| Component | Type | Responsibility | Tools | Must not |
|---|---|---|---|---|
| Intake | Code | Validate, redact, apply hard priority rules | Incident read | Call a model on unredacted data |
| Triage agent | LLM | Category, service, impact and urgency signals | CMDB read | Lower a rule-set priority |
| Historical investigator | LLM and retrieval | Similar incidents and what fixed them | Ticket search | Treat past fixes as verified |
| Knowledge agent | LLM and retrieval | Relevant runbook sections | Permission-filtered search | Cite text it did not retrieve |
| Log analyst | Code and LLM | Signatures, timeline, anomalies | Bounded log query | Query unrelated services |
| Change correlator | LLM | Recent deployments and defects | GitHub and Jira read | Assert causation from timing alone |
| Resolution agent | LLM | Synthesize cited recommendation and action proposals | None | Execute anything |
| Verifier | Code and LLM | Check citations, contradictions, unsafe steps | None | Rewrite evidence |
| Action executor | Code | Run approved payloads | Write tools | Accept model-generated calls |

## Investigation workflow

```mermaid
flowchart TB
    S["Incident"] --> I["Intake and redaction"]
    I --> T["Triage"]
    T --> H["History"]
    T --> K["Knowledge"]
    T --> L["Logs"]
    T --> C["Changes"]
    H --> R["Resolution"]
    K --> R
    L --> R
    C --> R
    R --> V{"Verifier passes?"}
    V -- "No, one retry" --> R
    V -- "Still no" --> ESC["Abstain and escalate"]
    V -- "Yes" --> REV["Engineer review"]
    REV --> P{"Action proposed?"}
    P -- "No" --> END["Record feedback"]
    P -- "Yes" --> AP["Interrupt: await approval"]
    AP -- "Rejected or expired" --> END
    AP -- "Approved" --> X["Execute and verify result"]
    X --> END
```

Run limits: maximum steps, tool calls, tokens and wall-clock time. Exceeding a limit ends in a partial result, not a loop. P1 incidents show triage and matching runbooks first and never wait for the full investigation.

## Incident severity and prioritization

Priority comes from **impact** and **urgency**. This document uses "priority" (P1 to P4) for that result; severity is not tracked separately.

| Impact | Definition (fictional) |
|---|---|
| High | Business-critical service down, many sites, more than 500 users, or suspected security or data loss |
| Medium | One site or department, 25 to 500 users, or major degradation |
| Low | Fewer than 25 users, workaround exists |

| Urgency | Definition |
|---|---|
| High | Work is blocked now, or damage is growing |
| Medium | Work is impaired; workaround is costly |
| Low | Can wait without material harm |

| Impact \ Urgency | High | Medium | Low |
|---|---|---|---|
| **High** | P1 | P2 | P3 |
| **Medium** | P2 | P3 | P4 |
| **Low** | P3 | P4 | P4 |

| Priority | Response target | Resolution target |
|---|---|---|
| P1 | 15 min | 4 h |
| P2 | 30 min | 8 h |
| P3 | 4 business hours | 3 business days |
| P4 | 1 business day | 5 business days |

Implemented SLA clock: P1 and P2 run 24x7. P3 and P4 count business time, Monday to Friday 09:00 to 17:00 UTC with no holidays, so a business day is 8 hours. Completing exactly at the due time counts as met. Compliance is met / (met + breached); running clocks are excluded.

Rules:
1. Deterministic triggers (security indicator, tier-1 service outage) set a **priority floor**.
2. The model extracts signals and suggests; the matrix computes the priority.
3. The engineer confirms. Lowering a P1 or P2 needs an incident manager.
4. Low confidence on impact or urgency takes the higher value and flags it.

## Security and approval boundaries

```mermaid
flowchart LR
    subgraph U["Untrusted"]
        TX["Ticket, log, chat, document text"]
    end
    subgraph M["Model zone: no write credentials"]
        AG["Agents propose"]
    end
    subgraph TR["Trusted zone: deterministic code"]
        PL["Policy check"]
        AP["Human approval"]
        EX["Executor with credentials"]
    end
    TX --> AG --> PL --> AP --> EX
```

### Action tiers

| Tier | Examples | Control |
|---|---|---|
| 0 Read | Search, retrieve, query logs | RBAC; audited |
| 1 Draft | Draft note, message, article | No external effect |
| 2 Low-risk write | Work note, assignment, Jira comment or issue, resolve or close P3/P4 | One authorized approver |
| 3 High-impact write | Priority change, incident channel post, resolve or close P1/P2 | Incident manager approval |
| 4 Prohibited | Restart services, run commands, change code, infrastructure or access rights | Not implemented; recommendation text only |

### Approval rules
- Approval binds to a hash of the exact payload, target record and version. Any edit needs a new approval.
- Approvals are single-use and expire (30 minutes, provisional).
- The executor re-checks the approver's role and the target's state at execution time.
- No auto-approval, bulk approval or approval by timeout.
- Approval happens in the authenticated app, not by replying in chat.
- Agents never perform unauthorized writes, run system commands or change infrastructure. No such tool exists.

### Authentication (initial)
- Local development accounts; passwords stored only as Argon2id hashes; no default or committed passwords.
- Short-lived signed JWT access tokens; rotating, revocable refresh tokens; signing key supplied by environment.
- Roles are checked server-side and re-read from the database on every request (built), and will be re-checked at approval and execution time.
- External single sign-on is a future enhancement behind the same authorization layer.

### Threats and controls

| Threat | Control |
|---|---|
| Prompt injection in tickets, logs or documents | Treat as data; no write tools in model zone; schema validation; allow-lists; adversarial tests |
| Retrieval leaks restricted content | Filter by permission before ranking results reach a model; permission-aware cache keys |
| Secrets or personal data exposure | Redaction at ingestion and before model and telemetry calls |
| Data egress to hosted models | Bedrock off by default; per-data-class routing; no silent fallback from local to hosted |
| Payload tampering or replay | Hash binding, single use, idempotency key |
| Poisoned knowledge from feedback | Curator approval before indexing |
| Over-trust by engineers | Show evidence, confidence and gaps; monitor approval behavior |
| Audit alteration | Append-only storage with restricted roles |
| Stolen token or password guessing | Short token life, revocation, rate limiting, TLS when deployed |
| Runaway cost or loops | Run budgets and rate limits |

## Data model (logical)

`incident`, `investigation_run`, `evidence_item`, `recommendation`, `action_proposal`, `approval`, `execution_result`, `feedback`, `document_chunk` (with access list and embedding), `audit_event`, `telemetry_outbox`.

## Local models

| Purpose | Installed model | Note |
|---|---|---|
| Generation | `qwen2.5:1.5b` | Tool-capable, 1.5B parameters; structured-output reliability must be tested |
| Embedding | `all-minilm` | 384 dimensions; default context 256 tokens, so chunks must fit that or the setting be tested and raised |

The embedding model and dimension are recorded with each index version so the model can be changed by re-indexing. The Ollama installation is shared with another project: this project may use it, but does not remove or change existing models.

## Key decisions

| Decision | Choice | Alternative considered | Reason |
|---|---|---|---|
| Orchestration | Explicit graph | LLM supervisor | Predictable, testable, auditable |
| Vector store | pgvector (target); SQLite blobs now | Dedicated vector database | One store is enough at this scale |
| Retrieval | Hybrid keyword and vector | Vector only | Error codes need exact matching |
| Writes | Outside the model loop | Agent calls write tools | Injection cannot reach credentials |
| Models | Local Ollama first | Hosted first | Privacy, cost, reproducibility |
| Authentication | Local accounts and JWT | External SSO now | No external dependency at portfolio stage |

## Limitations
- Synthetic data will be cleaner and more consistent than real enterprise data.
- The reference workstation limits models to a small size, so reasoning quality and latency targets may be missed; Bedrock is a possible future comparison.
- Log analysis covers bounded windows, not full observability correlation.
- A verifier that uses an LLM can share the generator's blind spots.
- MCP standardizes tool access; it does not by itself provide authorization.
