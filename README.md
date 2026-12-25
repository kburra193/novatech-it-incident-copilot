# NovaTech Enterprise IT Incident Resolution Copilot

> **Fictional engagement.** NovaTech Global, its people, systems, volumes and targets are **invented assumptions** for a consulting portfolio project. No real client, data or production system is involved.

An AI copilot that helps IT support engineers classify incidents, investigate historical tickets, retrieve runbooks, analyze application logs and recommend resolutions. **No business action is performed without human approval.**

## Status

| Item | State |
|---|---|
| Current phase | **Phase 1: IT operations platform, built and awaiting review** |
| Database | **SQLite development fallback.** PostgreSQL is the target and has **not** been tested |
| Integrations | None. All data is synthetic and the app is simulated |
| AI, RAG, MCP, ML | Not built |
| Authentication | Not built. The API is **read-only** and listens on 127.0.0.1 only. Do not expose it |

## Read before using any figure

- **PostgreSQL migration SQL was generated but has not been executed on a live PostgreSQL server.** Everything runs on the SQLite development fallback.
- **SLA results are synthetic.** They are properties of the generator, not real business outcomes.
- **The dataset is 3,000 fictional incidents over 180 days.**
- **Authentication and RBAC are not implemented.**
- **No accessibility or load testing has been completed.**

## Implemented and planned

| Implemented (Phase 1) | Planned, not built |
|---|---|
| Executive dashboard, incident explorer and details, service catalog, SLA dashboard, support teams | Triage, similar-incident search, runbook retrieval, log analysis, recommendations |
| 3,000 reproducible synthetic incidents with SLA clocks and history | Human approval workflow and any write action |
| Read API with filtering, sorting, pagination, health and readiness | Login, roles, manual incident entry |
| Request and correlation IDs, JSON logs | OpenTelemetry, AgentOps export, CI, Docker, Redis, pgvector |

## Start it

Needs Windows, Python 3.12 and Node.js (tested with 26).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

Open <http://127.0.0.1:5174>. The first run creates `.venv`, installs dependencies, migrates the database and loads data. `Ctrl+C` stops both servers.

| Task | Command (from the repository root) |
|---|---|
| API only | `cd backend; ..\.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8001` |
| Web only | `npm --prefix frontend run dev` |
| Reload data | `cd backend; ..\.venv\Scripts\python -m app.seed --reset` |
| Backend tests | `cd backend; ..\.venv\Scripts\python -m pytest` |
| Production build | `npm --prefix frontend run build` |
| Browser checks (app running) | `node scripts\browser-check.mjs` |
| API reference | <http://127.0.0.1:8001/docs> (the page loads its viewer from a public CDN) |

Settings are optional; see [.env.example](.env.example).

## How it fits together

React and TypeScript call a FastAPI service through a local proxy. FastAPI uses SQLAlchemy; Alembic owns the schema. Every dashboard figure is calculated from database rows at request time. See the [implemented architecture](docs/07-architecture.md#implemented-so-far).

```text
backend/    app (API, models, SLA rules, generator), alembic, tests
frontend/   React app
data/       manifest.json (tracked); generated/ (ignored)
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

Run on the reference workstation on 24 December 2026.

| Check | Result |
|---|---|
| Backend tests (pytest, SQLite) | 61 passed |
| TypeScript check and production build | Passed |
| Browser checks (headless Edge) | 23 passed |
| PostgreSQL | **Not tested.** Migration SQL was generated offline and never executed on a live server |

## Limitations

- SQLite is a temporary fallback. PostgreSQL behavior, including concurrency, is unverified.
- No authentication. Anyone with access to this machine can read the data.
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
| Quality | Agent evaluation framework (selected in Phase 1) |

## Relationship to other projects

This project is separate from *MedNova Healthcare AI Copilot* and shares no code or data with it. It will later integrate with a separate **Enterprise AgentOps Platform** through the versioned contract in [document 10](docs/10-agentops-integration-design.md).

## Design principles

1. **Human authority.** The model proposes; a person approves; deterministic code executes.
2. **Evidence or abstain.** Recommendations cite their sources, or the copilot says it does not know.
3. **Untrusted content.** Tickets, logs, chats and documents are data, never instructions.
4. **Simulated is labeled.** Mock integrations are visibly marked in the UI, API and traces.
5. **Evaluate before claiming.** No number is reported as a result until it has been measured.
