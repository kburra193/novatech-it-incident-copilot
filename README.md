# NovaTech Enterprise IT Incident Resolution Copilot

> **Fictional engagement.** NovaTech Global, its people, systems, volumes and targets are **invented assumptions** for a consulting portfolio project. No real client, data or production system is involved.

An AI copilot that helps IT support engineers classify incidents, investigate historical tickets, retrieve runbooks, analyze application logs and recommend resolutions. **No business action is performed without human approval.**

## Status

| Item | State |
|---|---|
| Current phase | **Phase 2A: authentication and role-based access, complete and approved.** Phase 2B has not started |
| Database | **SQLite development fallback.** PostgreSQL is the target and has **not** been tested |
| Integrations | None. All data is synthetic and the app is simulated |
| AI, RAG, MCP, ML, approval workflow | Not built |
| Authentication | **Local development only.** Local accounts with server-side roles; listens on 127.0.0.1. **No TLS, SSO, MFA or independent security review.** Do not expose it |

## Read before using any figure

- **PostgreSQL migration SQL was generated but has not been executed on a live PostgreSQL server.** Everything runs on the SQLite development fallback.
- **SLA results are synthetic.** They are properties of the generator, not real business outcomes.
- **The dataset is 3,000 fictional incidents over 180 days.**
- **Access control is for local development.** It has had automated tests, not an independent security review or penetration test.
- **No accessibility or load testing has been completed.**

## Implemented and planned

| Implemented (Phases 1 and 2A) | Planned, not built |
|---|---|
| Executive dashboard, incident explorer and details, service catalog, SLA dashboard, support teams | Triage, similar-incident search, runbook retrieval, log analysis, recommendations |
| 3,000 reproducible synthetic incidents with SLA clocks and history | Human approval workflow and any business write action |
| Sign-in, four roles, team-scoped data, user administration, security audit | External SSO, multi-factor sign-in, self-service password change |
| Request and correlation IDs, JSON logs | OpenTelemetry, AgentOps export, CI, Docker, Redis, pgvector, manual incident entry |

## Roles

Every rule is enforced by the API; the menus only follow it.

| Role | Sees | Team limit |
|---|---|---|
| Administrator | User management, security audit, service catalog without incident figures. **No incident data** | Not applicable |
| Incident Manager | All incident screens, requester identity, engineer workload | All teams |
| IT Engineer | All incident screens, requester identity, engineer workload | Assigned teams only |
| Viewer | All incident screens; no requester identity, no engineer workload | Assigned teams only |

A user with no assigned team sees no incident data. Totals, charts and SLA figures are calculated only from the incidents the user may see.

## Start it

Needs Windows, Python 3.12 and Node.js (tested with 26).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

Open <http://127.0.0.1:5174>. The first run creates `.venv`, installs dependencies, migrates the database, loads data, writes a random signing secret to `.env` and creates four users: `admin`, `manager`, `engineer` and `viewer`. `Ctrl+C` stops both servers.

**Signing in.** There are no default passwords. Random ones are written to `data/generated/dev-credentials.json` (ignored by Git, plain text, local development only). To choose your own, set `DEV_PASSWORD_<USERNAME>` in the environment before the users are first created. Users, roles and teams are defined in [data/dev-users.json](data/dev-users.json).

| Task | Command (from the repository root) |
|---|---|
| API only | `cd backend; ..\.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8001` |
| Web only | `npm --prefix frontend run dev` |
| Reload data (keeps users and audit) | `cd backend; ..\.venv\Scripts\python -m app.seed --reset` |
| Reset development passwords | `cd backend; ..\.venv\Scripts\python -m app.seed_users --reset-passwords` |
| Backend tests | `cd backend; ..\.venv\Scripts\python -m pytest` |
| Production build | `npm --prefix frontend run build` |
| Browser checks (isolated; needs Google Chrome) | `node scripts\browser-check.mjs` |
| API reference | <http://127.0.0.1:8001/docs> (the page loads its viewer from a public CDN) |

Settings are optional; see [.env.example](.env.example).

## How it fits together

React and TypeScript call a FastAPI service through a local proxy. FastAPI uses SQLAlchemy; Alembic owns the schema. Every dashboard figure is calculated from database rows at request time. See the [implemented architecture](docs/07-architecture.md#implemented-so-far).

```text
backend/    app (API, models, SLA rules, generator), alembic, tests
frontend/   React app
data/       manifest.json, dev-users.json (tracked); generated/ (ignored)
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
| Backend tests (pytest, SQLite) | 118 passed |
| TypeScript check and production build | Passed |
| Browser checks (headless Chrome, all four roles, isolated database and profile) | 40 passed, in two consecutive runs |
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
| Quality | Agent evaluation framework (to be selected in Phase 2B) |

## Relationship to other projects

This project is separate from *MedNova Healthcare AI Copilot* and shares no code or data with it. It will later integrate with a separate **Enterprise AgentOps Platform** through the versioned contract in [document 10](docs/10-agentops-integration-design.md).

## Design principles

1. **Human authority.** The model proposes; a person approves; deterministic code executes.
2. **Evidence or abstain.** Recommendations cite their sources, or the copilot says it does not know.
3. **Untrusted content.** Tickets, logs, chats and documents are data, never instructions.
4. **Simulated is labeled.** Mock integrations are visibly marked in the UI, API and traces.
5. **Evaluate before claiming.** No number is reported as a result until it has been measured.
