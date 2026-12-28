# 08. Implementation Plan

> Roadmap for a portfolio build against a **fictional** client. Each phase ends with a review; the next starts only after approval. No dates are committed.

```mermaid
flowchart LR
    P0["0 Design"] --> P1["1 Foundation and data"]
    P1 --> P2A["2A Access control"]
    P2A --> P2B["2B Classification"]
    P2B --> P2C["2C Retrieval"]
    P2C --> P3["3 RAG copilot"]
    P3 --> P3B["3B Agent workflow and intake"]
    P3B --> P4["4 Approvals and actions"]
    P4 --> P5["5 Evaluation and observability"]
    P5 --> P6["6 Hardening and demo"]
    P6 --> P7["7 AgentOps integration"]
    P7 -.-> P8["8 Real integrations, conditional"]
```

| Phase | Deliverables | Exit criteria | Requirements |
|---|---|---|---|
| 0 Design | These documents | Reviewer approval | All, defined |
| 1 Operations platform and data (**built**) | Database schema and migrations, generator for 3,000 synthetic incidents, read-only API, six screens, request and correlation IDs, start script | App starts with one script; data regenerates from a seed; tests and browser checks pass | FR-01, FR-19, TR-01 to TR-03 |
| 2A Access control (**built**) | Local accounts, Argon2id, JWT and revocable sessions, four roles, team-scoped data, rate limiting, user administration, security audit | Role, cross-team and aggregate tests pass; browser checks pass for each role | FR-13, FR-22, FR-23, NFR-05, NFR-07, TR-11 |
| 2B Classification (**built and approved; not for production**) | Rule-based, TF-IDF and local model classification, frozen 50-case suite, evaluation runner, classification page, prediction telemetry | Measured and reported, including missed targets: Q-01, Q-10, Q-11, M-01 | FR-02, FR-03, FR-24 to FR-26, TR-07, TR-12 |
| 2C Retrieval (**built and approved**) | Knowledge base of fictional documents, keyword, semantic and hybrid search over documents and resolved incidents with permission filtering, frozen 49-case suite, retrieval metrics page | Q-04, Q-05 measured; G-02 passes on synthetic cases | FR-04, FR-05, FR-27 to FR-29, NFR-07 |
| 3 Secure RAG copilot (**complete**, experimental, not for production) | Sensitive-data redaction, permission-filtered RAG with citation validation and abstention, direct and evidence-only modes, private history, frozen 30-case generation suite, run telemetry | RAG and direct answers compared, including failures; canary and access checks reported | FR-07, FR-08, FR-30 to FR-32, NFR-06 |
| 3B Agent workflow and intake (**3B.1 complete**, experimental, not for production) | Manual incident entry, LangGraph graph, triage, log analyst, verifier, read-only MCP servers, streaming, baselines | Q-01 to Q-12 measured against baselines | FR-01 to FR-03, FR-06, FR-07, FR-14, FR-16 |
| 4 Approvals and actions | Policy service, approval UI, executor, simulated writes, audit log | G-01, G-03, G-05 pass; tamper and replay tests pass | FR-09 to FR-11, FR-20, FR-21, NFR-08, NFR-14 |
| 5 Evaluation and observability | Expand toward 250 evaluation cases, CI quality gate, OpenTelemetry, telemetry outbox, feedback capture | All metrics reported; regression gate active | FR-12, FR-17, TR-10, TR-12 |
| 6 Hardening and demo | Load and failure tests, threat model review, FR-15, demo script, updated STAR results | Release gates pass on held-out set | NFR-01 to NFR-04 |
| 7 AgentOps integration | Export to the separate platform, prompt registry client, contract tests | Traces visible in the platform; copilot works with platform offline | BR-06, FR-18 |
| 8 Real integrations | Real authorized adapters (vendor sandbox first), optional Bedrock | Authorization obtained; onboarding checklist complete; paid resources separately approved | Conditional |

**Phase 1 scope change (approved review instruction).** Phase 1 delivered an operations platform. Login and roles, manual incident entry, CI and the evaluation cases moved to Phase 2; Redis to Phase 3 and Docker to Phase 6.

**Phase 2C scope (review instruction).** Phase 2C was limited to retrieval. CI moved to Phase 5, and redaction and manual incident entry to Phase 3. PostgreSQL and pgvector are still not installed, so retrieval runs on SQLite behind a repository interface.

**Condition on Phase 3 (Phase 2C approval).** Redaction and sensitive-data validation had to be addressed before any LLM-generated answer; they were built and tested first.

**Phase 3 scope (review instruction).** Phase 3 delivers the RAG copilot only. LangGraph, MCP, log analysis, streaming and manual incident entry moved to Phase 3B.

**Phase 3B split (review instruction).** 3B.1: manual intake, the LangGraph graph with orchestrator and specialist nodes, typed state, routing, persistence and tests. 3B.2: the rest of the 3B row.

**Phase 2 split (approved review instruction).** Phase 2 is delivered as 2A (authentication and access control), 2B (classification and model evaluation, added by review instruction) and 2C (retrieval). Incident data is still read-only; the only writes are sessions, audit records and user administration.

Full requirement mapping is in [traceability](04-requirements.md#traceability). Authentication, redaction, evaluation and tracing start early on purpose: they are expensive to add later.

## Minimum demonstrable slice

One P2 application error: ingest → triage → find a similar ticket and runbook → analyze logs → cited recommendation → engineer approves a work note → note appears in mock ServiceNow → full trace visible. Reach this as a thin path by the end of Phase 4.

## Risks

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R-01 | Synthetic results mistaken for real performance | Medium | High | Label every result; held-out split |
| R-02 | Workstation (7.7 GB RAM, CPU only) cannot meet latency or quality | High | High | Benchmark first in Phase 1; small models; one model loaded at a time |
| R-03 | Scope too large for a solo portfolio build | High | High | Thin slice first; C-priority items are cuttable |
| R-04 | Multi-agent adds cost without quality | Medium | Medium | Baseline comparison; merge agents if unjustified |
| R-05 | Prompt injection | Medium | High | Architectural separation of writes; adversarial tests |
| R-06 | AgentOps contract drifts | Medium | Medium | Versioned schema and contract tests |
| R-07 | Library and protocol changes (LangGraph, MCP, OpenTelemetry GenAI conventions) | Medium | Medium | Pin versions; isolate behind interfaces |
| R-08 | Engineers over-trust or ignore recommendations | Medium | High | Evidence-first UI; feedback review |
| R-09 | Poor real ticket quality limits retrieval value | High | Medium | Data quality assessment before any pilot |
| R-10 | PostgreSQL, Redis and Docker are not installed, so the target data layer is untested | High | High | Phase 1 uses a SQLite fallback; Phase 2C used SQLite vectors behind an interface; approve a PostgreSQL install before pgvector is built |

## Phase 0 review decisions

| # | Decision |
|---|---|
| 1 | Local Ollama initially, reusing the existing installation; the other project that uses it is not modified or copied |
| 2 | Bedrock is an optional future integration; no paid cloud resources |
| 3 | PostgreSQL, pgvector and Redis |
| 4 | Local accounts, hashed passwords, JWT, RBAC; external SSO later |
| 5 | 3,000 synthetic incidents and 50 evaluation cases, expanding toward 250 |
| 6 | Elapsed resolution time and active handling time are distinct; no savings from elapsed time |
| 7 | Human approval boundaries retained |
| 8 | Separate simulated and real authorized integration modes |
| 9 | Review the workstation without installing anything |
| 10 | AgentOps telemetry contract preserved unchanged |

## Reference workstation

Reviewed 2026-12-24. Nothing was installed.

| Item | Finding |
|---|---|
| OS | Windows 11 Pro |
| CPU | Intel Core i5-1235U, 10 cores, 12 threads |
| RAM | 7.7 GB total; 0.7 GB free at the time of review, with editor and browser open |
| GPU | Intel UHD integrated only; no NVIDIA GPU |
| Disk free | C: 14.2 GB, D: 296.8 GB |
| Python | 3.14.2 (default) and 3.12 |
| Node.js / npm | 26.14.0 / 11.21.3 |
| Git | 2.56.1 |
| Docker | Not installed |
| WSL | Not installed |
| PostgreSQL, Redis clients | Not found on PATH |
| Ollama | 0.40.25, running; `qwen2.5:1.5b` (986 MB), `all-minilm` (45 MB) |

## PostgreSQL feasibility on this workstation

Assessed in Phase 1 without installing anything.

| Point | Finding |
|---|---|
| Availability | `winget` lists PostgreSQL 12 to 18 |
| Fit for Phase 1 data | Feasible: the SQLite database is under 5 MB |
| Resources | Not measured. Free RAM was under 1 GB with editor and browser open, so memory is the main concern |
| Privileges | A standard installer needs administrator approval and adds a Windows service |
| pgvector | The harder part on Windows: its documented route is building with Visual Studio C++ tools (verify before Phase 2) |
| Portability so far | Migration DDL renders for PostgreSQL offline; **no test has run against a PostgreSQL server** |

Once approved: install, add `backend/requirements-postgres.txt`, set `DATABASE_URL`, run migrations and seed, and point the tests at a PostgreSQL database (they currently create SQLite files).

## Open decisions before Phase 2

1. **Approve a PostgreSQL installation**, and how to obtain pgvector.
2. **Confirm that login and roles lead Phase 2**, since permission-filtered retrieval depends on them.
3. **Memory headroom** for running PostgreSQL and a model together.
