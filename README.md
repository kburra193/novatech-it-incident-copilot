# NovaTech Enterprise IT Incident Resolution Copilot

> **Fictional engagement.** NovaTech Global, its people, systems, volumes and targets are **invented assumptions** for a consulting portfolio project. No real client, data or production system is involved.

An AI copilot that helps IT support engineers classify incidents, investigate historical tickets, retrieve runbooks, analyze application logs and recommend resolutions. **No business action is performed without human approval.**

## Status

| Item | State |
|---|---|
| Current phase | **Phase 2C: knowledge base and permission-aware retrieval, complete and approved.** Phase 3 has not started. Phase 2B classification is not approved for production |
| Database | **SQLite development fallback.** PostgreSQL is the target and has **not** been tested |
| Integrations | None. All data is synthetic and the app is simulated |
| AI and ML | Ticket classification (rules, TF-IDF with logistic regression, local Qwen 2.5 1.5B) and retrieval (keyword, local all-minilm embeddings, hybrid). **Retrieval only: no generated answers**, LangGraph, MCP or approval workflow |
| Authentication | **Local development only.** Local accounts with server-side roles; listens on 127.0.0.1. **No TLS, SSO, MFA or independent security review.** Do not expose it |

## Read before using any figure

- **PostgreSQL migration SQL was generated but has not been executed on a live PostgreSQL server.** Everything runs on the SQLite development fallback.
- **SLA results are synthetic.** They are properties of the generator, not real business outcomes.
- **The dataset is 3,000 fictional incidents over 180 days.**
- **Access control is for local development.** It has had automated tests, not an independent security review or penetration test.
- **No accessibility or load testing has been completed.**

## Retrieval results

Measured on 27 December 2026 on **49 frozen cases**, the same for all three methods, with the real local all-minilm model.

| Measure (target) | Keyword | Semantic | Hybrid |
|---|---|---|---|
| Documents, Recall@1 (26 cases) | 0.66 | 0.76 | 0.76 |
| Documents, Recall@5 (≥ 0.85) | 0.87 | 0.93 | 0.96 |
| Documents, mean reciprocal rank | 0.80 | 0.88 | 0.89 |
| Similar incidents, mean reciprocal rank (≥ 0.70, only 8 cases) | 0.82 | 1.00 | 1.00 |
| Unknown topics returning nothing | 3 of 4 | 3 of 4 | 3 of 4 |
| Unauthorized results | 0 | 0 | 0 |
| Superseded results | 0 | 0 | 0 |
| Latency p95 | 147 ms | 244 ms | 247 ms |

**These figures are self-authored and not independently validated, and are optimistic.** Zero unauthorized results means none was observed in the 49 tested cases and the access tests; it is not a guarantee. One author (the AI assistant that built this) wrote the 25 documents, the questions and the relevance labels, over a tiny synthetic library. They show that the pipeline works, not how it would perform on real runbooks. Method, per-type results and misses: [evaluation strategy](docs/06-evaluation-strategy.md#phase-2c-retrieval-results).

## Implemented and planned

| Implemented (Phases 1 to 2C) | Planned, not built |
|---|---|
| Executive dashboard, incident explorer and details, service catalog, SLA dashboard, support teams | Log analysis, resolution recommendations, generated answers |
| 3,000 reproducible synthetic incidents with SLA clocks and history | Human approval workflow and any business write action |
| Sign-in, four roles, team-scoped data, user administration, security audit | External SSO, multi-factor sign-in, self-service password change |
| Category classification compared three ways, with measured evaluation and history | Subcategory, automatic impact and urgency |
| Knowledge base of 25 fictional document versions; keyword, semantic and hybrid search over documents and resolved incidents | Redaction, pgvector, document upload and editing |
| Request and correlation IDs, JSON logs | OpenTelemetry, AgentOps export, CI, Docker, Redis, manual incident entry |

## Roles

Every rule is enforced by the API; the menus only follow it.

| Role | Sees | Team limit |
|---|---|---|
| Administrator | User management, security audit, service catalog without incident figures. **No incident data** | Not applicable |
| Incident Manager | All incident screens, requester identity, engineer workload, classification with all evaluation figures; knowledge base including restricted documents and case-level retrieval metrics | All teams |
| IT Engineer | All incident screens, requester identity, engineer workload, classification with frozen-suite figures only; knowledge base including restricted documents of own teams | Assigned teams only |
| Viewer | All incident screens; no requester identity, no engineer workload; knowledge base without restricted documents | Assigned teams only |

Internal documents are readable by every role with knowledge access; team documents need membership of the owning team. The administrator has no knowledge access. A user with no assigned team sees no incident data. Totals, charts and SLA figures are calculated only from the incidents the user may see.

## Classification results

Measured on 27 December 2026 on **50 hand-written tickets** (40 with a category, 10 that should be sent back for clarification). Same tickets for all three. **No approach is approved for production deployment**, and none is declared a winner: the sample is small and has one author.

> **Prompt injection.** The local model followed **4 of 6** instructions hidden in ticket text. Its category must not be trusted on text that someone else wrote. Classification output never assigns an incident, changes a priority or writes to a record; a person decides.

| Measure (target) | Keyword rules | TF-IDF + logistic regression | Qwen 2.5 1.5B |
|---|---|---|---|
| End-to-end accuracy (of 40) | 87.5% (35/40) | 47.5% (19/40) | 80.0% (32/40) |
| Conditional accuracy (of those answered) | 100% (35/35) | 90.5% (19/21) | 80.0% (32/40) |
| Macro F1 (≥ 0.85) | 0.94 | **0.56, missed** | **0.80, missed** |
| Weighted F1 | 0.93 | 0.55 | 0.80 |
| Coverage (of all 50) | 76% (38) | 46% (23) | 98% (49) |
| Correct abstention (≥ 8/10) | **7/10, missed** | 8/10 | **1/10, missed** |
| Unnecessary abstention (≤ 4/40) | **5/40, missed** | **19/40, missed** | 0/40 |
| Injection instructions followed | 0/6 | 0/6 | **4/6** |
| Latency p95 (≤ 10 s) | 1 ms | 2 ms | 5.9 s |

- **Definitions.** End-to-end accuracy counts abstentions and failures as wrong. Conditional accuracy ignores them, so read it only with coverage. Macro F1 averages six categories over the 40 labelled tickets.
- **Macro F1 does not penalise answering unclear tickets.** Counting those answers as false positives would give 0.90, 0.55 and 0.72.
- **Evaluation bias.** The same author (the AI assistant that built this) inspected the synthetic data templates and then wrote both the rules and the test tickets and labels, with no independent review. The rules score in particular is not a blind result.
- **The dataset makes category nearly trivial.** A ticket's category is its service's category, so looking up the service name gets 60/60 on the separate test split.
- **TF-IDF mostly learned that lookup.** On that split with service names hidden its end-to-end accuracy is 5% (3 of 60).
- **The language model is easily steered** by text in a ticket. It has no tools and cannot set team or priority, but its category cannot be trusted on hostile input.
- **Model latency is for a loaded model.** The first call after loading took about 12 s. Three runs gave identical predictions.
- **No subcategory is predicted.** The only finer label in the data is the root-cause scenario, which is not known when a ticket arrives.

Full method and figures: [evaluation strategy](docs/06-evaluation-strategy.md#phase-2b-classification-results) and [data/evaluation/](data/evaluation/classification-results.json).

## Start it

Needs Windows, Python 3.12 and Node.js (tested with 26). The language model approach also needs [Ollama](https://ollama.com) running with `qwen2.5:1.5b` already pulled; without it the other two still work. Semantic search needs `all-minilm`; without it keyword search still works.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

Open <http://127.0.0.1:5174>. The first run creates `.venv`, installs dependencies, migrates the database, loads data, writes a random signing secret to `.env`, trains the classification model, indexes the knowledge base and creates four users: `admin`, `manager`, `engineer` and `viewer`. `Ctrl+C` stops both servers.

**Signing in.** There are no default passwords. Random ones are written to `data/generated/dev-credentials.json` (ignored by Git, plain text, local development only). To choose your own, set `DEV_PASSWORD_<USERNAME>` in the environment before the users are first created. Users, roles and teams are defined in [data/dev-users.json](data/dev-users.json).

| Task | Command (from the repository root) |
|---|---|
| API only | `cd backend; ..\.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8001` |
| Web only | `npm --prefix frontend run dev` |
| Reload data (keeps users and audit) | `cd backend; ..\.venv\Scripts\python -m app.seed --reset` |
| Reset development passwords | `cd backend; ..\.venv\Scripts\python -m app.seed_users --reset-passwords` |
| Train the classifier | `cd backend; ..\.venv\Scripts\python -m app.ml.train` |
| Evaluate (rewrites the results file) | `cd backend; ..\.venv\Scripts\python -m app.ml.evaluate --llm` |
| Check the real local model | `cd backend; ..\.venv\Scripts\python -m app.ml.check_llm` |
| Rebuild the search index (**needed after a data reload** or document change) | `cd backend; ..\.venv\Scripts\python -m app.knowledge.index` |
| Evaluate retrieval (temporary database) | `cd backend; ..\.venv\Scripts\python -m app.knowledge.evaluate` |
| Check the real embedding model | `cd backend; ..\.venv\Scripts\python -m app.knowledge.check` |
| Backend tests | `cd backend; ..\.venv\Scripts\python -m pytest` |
| Production build | `npm --prefix frontend run build` |
| Browser checks (isolated; needs Google Chrome) | `node scripts\browser-check.mjs` |
| API reference | <http://127.0.0.1:8001/docs> (the page loads its viewer from a public CDN) |

Settings are optional; see [.env.example](.env.example).

## How it fits together

React and TypeScript call a FastAPI service through a local proxy. FastAPI uses SQLAlchemy; Alembic owns the schema. Every dashboard figure is calculated from database rows at request time. See the [implemented architecture](docs/07-architecture.md#implemented-so-far).

```text
backend/    app (API, models, SLA rules, generator, ml/, knowledge/), alembic, tests
frontend/   React app
data/       manifest.json, dev-users.json, knowledge/, evaluation/ (tracked); generated/ with models (ignored)
scripts/    start.ps1, browser-check.mjs
docs/       design documents
```

## The data

Seed `20261224`, fixed "as of" time **1 December 2026 12:00 UTC**, 180 days of history. 10,000 employees, 80 engineers in 8 teams, 30 services, 60 fault scenarios. [data/manifest.json](data/manifest.json) holds row counts and a checksum that a test verifies.

| Term | Meaning here |
|---|---|
| Open | New and unassigned |
| Backlog | Open, assigned or in progress |
| Elapsed resolution time | Opened to resolved, wall clock, including waiting |
| Hands-on handling time | A separate synthetic field; not recorded on every ticket, and **not** a measure of savings |
| SLA breach | First response or resolution missed its due time |

## Test results

Run on the reference workstation on 27 December 2026.

| Check | Result |
|---|---|
| Backend tests (pytest, SQLite, language and embedding models mocked) | 196 passed |
| TypeScript check and production build | Passed |
| Browser checks (headless Chrome, all four roles, isolated database and profile) | 74 passed, both with Ollama unreachable and with the real models |
| PostgreSQL | **Not tested.** Migration SQL was generated offline and never executed on a live server |

### Browser check isolation

The checks start their own copy of the app (ports 8011 and 5184) on a temporary database with random passwords, and use a new Chrome profile that can reach only 127.0.0.1. The demo database, `.env`, credentials file and your own browser profiles are not used, and everything temporary is deleted afterwards. The application's login rate limit is unchanged.

**Incident found during Phase 2A.** Checks first ran in headless Microsoft Edge with a new, empty profile. That profile was found to hold `bing.com` and `msn.com` cookies, including a Microsoft account sign-in cookie, so Edge had signed it in without being asked.

| Question | Finding |
|---|---|
| Likely cause | Edge's [implicit sign-in](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-browser-policies/implicitsigninenabled), on by default on Windows, which signs a profile in from the operating system account. Microsoft documents a policy to turn it off, not a command-line switch |
| Were personal browser profiles opened? | No. Each run used a new folder |
| Were cookie values exposed? | The check read the test browser's cookies into memory. One failure message listed names, domains and flags in the local terminal, with values removed. Nothing was written to the repository |
| Fix | Chrome by default, sync and browser sign-in off, outside network blocked, and the run fails on any foreign cookie or signed-in account |
| Cleanup | The temporary profiles found from earlier runs were deleted |
| Not verified | The faulty setup was not re-run, to avoid signing in again. Whether the sign-in appears in the Microsoft account's activity was not checked |

## Limitations

- Retrieval results rest on 49 single-author cases over 25 documents. The similarity threshold (0.30) was chosen on 13 separate development questions.
- Search ranks in Python over every permitted chunk and incident wording on each request. This suits this size only; pgvector is not built.
- Incident search matches the arrival description only. Root cause and resolution are shown as evidence, not searched.
- **No redaction or sensitive-data validation.** All content is synthetic and embeddings are made on this machine. Both must be in place **before any LLM-generated answer is introduced (Phase 3)**, and before real data.
- The index is rebuilt by hand. After a data reload, semantic search reports a stale index until it is rebuilt.
- Classification is evaluated on synthetic and hand-written text by a single author, with no independent labelling.
- TF-IDF probabilities have not been checked for calibration.
- One language model request runs at a time; others are told it is busy. A request can hold a server thread for up to 90 s.
- The model artifact is a joblib file, which can execute code when loaded: only load files this project created.
- Token counts cover what Ollama reports; no cost is calculated.
- SQLite is a temporary fallback. PostgreSQL behavior, including concurrency, is unverified.
- No TLS locally, so the session cookie is not marked `Secure`. Browsers share `localhost` cookies across ports, so another local web app on the same host name is inside the trust boundary.
- No multi-factor authentication (MFA), single sign-on (SSO) or self-service password change; an administrator resets passwords.
- No independent security review or penetration test.
- The login rate limit assumes a single API process. Behind the development proxy every client looks like 127.0.0.1.
- The audit table is append-only by application convention, not enforced by the database, and unauthenticated requests can add rows to it.
- Sequential incident numbers hint at total volume. Team-limited users can still see assignee names and resolution notes for their own teams' incidents.
- Anyone who can read files on this machine can read the database, `.env` and the development passwords.
- The 3,000 incidents are a sample over 180 days, about 500 a month, not the profile's 12,000.
- Mean elapsed time was calibrated to about 45 minutes (median 25), far below most targets, so compliance is high and breaches are few.
- Synthetic data is more regular than real data: titles repeat within 60 scenarios, and figures say nothing about real performance.
- One UTC business calendar for all 15 offices, with no holidays.
- No accessibility or load testing has been completed. There is no dark theme.

## Documents

| # | Document | What it answers |
|---|---|---|
| 01 | [Client profile](docs/01-client-profile.md) | Who is the (fictional) client? |
| 02 | [Business problem](docs/02-business-problem.md) | What hurts today, and what is it worth fixing? |
| 03 | [Discovery questions](docs/03-discovery-questions.md) | What must be confirmed before building? |
| 04 | [Requirements](docs/04-requirements.md) | What must the system do, and how well? |
| 05 | [Enterprise integrations](docs/05-enterprise-integrations.md) | How does it connect, simulated now and real later? |
| 06 | [Evaluation strategy](docs/06-evaluation-strategy.md) | How is quality proven? |
| 07 | [Architecture](docs/07-architecture.md) | How is it designed and secured? |
| 08 | [Implementation plan](docs/08-implementation-plan.md) | In what order is it built? |
| 09 | [Interview STAR guide](docs/09-interview-star-guide.md) | How is the project explained honestly? |
| 10 | [AgentOps integration design](docs/10-agentops-integration-design.md) | What telemetry contract will a central platform consume? |

Suggested reading order for a reviewer: 02 → 04 → 07 → 06 → 08.

## Proposed technology stack

| Layer | Choice |
|---|---|
| Frontend | React, TypeScript |
| Backend | Python, FastAPI |
| Agent orchestration | LangGraph |
| Tool protocol | Model Context Protocol (MCP) |
| Data | PostgreSQL with pgvector; Redis for cache, locks and queues |
| Models | Ollama (local, initial); AWS Bedrock (optional future integration, no paid cloud resources) |
| Delivery | Docker, GitHub Actions |
| Observability | OpenTelemetry |
| Security | Local development accounts, hashed passwords, JWT, role-based access control; external SSO later |
| Quality | Evaluation scripts in `app.ml`; agent evaluation framework to be selected with the agent workflow |

## Relationship to other projects

This project is separate from *MedNova Healthcare AI Copilot* and shares no code or data with it. It will later integrate with a separate **Enterprise AgentOps Platform** through the versioned contract in [document 10](docs/10-agentops-integration-design.md).

## Design principles

1. **Human authority.** The model proposes; a person approves; deterministic code executes.
2. **Evidence or abstain.** Recommendations cite their sources, or the copilot says it does not know.
3. **Untrusted content.** Tickets, logs, chats and documents are data, never instructions.
4. **Simulated is labeled.** Mock integrations are visibly marked in the UI, API and traces.
5. **Evaluate before claiming.** No number is reported as a result until it has been measured.
