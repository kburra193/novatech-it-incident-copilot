# 08. Implementation Plan

> Roadmap for a portfolio build against a **fictional** client. Each phase ends with a review; the next starts only after approval. No dates are committed.

```mermaid
flowchart LR
    P0["0 Design"] --> P1["1 Foundation and data"]
    P1 --> P2["2 Retrieval"]
    P2 --> P3["3 Agent workflow"]
    P3 --> P4["4 Approvals and actions"]
    P4 --> P5["5 Evaluation and observability"]
    P5 --> P6["6 Hardening and demo"]
    P6 --> P7["7 AgentOps integration"]
    P7 -.-> P8["8 Real integrations, conditional"]
```

| Phase | Deliverables | Exit criteria | Requirements |
|---|---|---|---|
| 0 Design | These documents | Reviewer approval | All, defined |
| 1 Foundation and data | Repository layout, Docker Compose, CI, local accounts with JWT and RBAC, database schema, generator for 3,000 synthetic incidents, first 50 evaluation cases, evaluation runner skeleton, trace IDs | One command starts the stack; data regenerates from a seed; role tests pass | FR-01, FR-13, FR-19, TR-01 to TR-04, TR-08, TR-09, TR-11 |
| 2 Retrieval | Redaction, ingestion, hybrid search for tickets and runbooks with permission filtering | Q-04, Q-05 measured; G-02, G-04 pass | FR-04, FR-05, NFR-06, NFR-07 |
| 3 Agent workflow | LangGraph graph, triage, log analyst, resolution, verifier, read-only MCP servers, streaming UI, baselines | Q-01 to Q-12 measured against baselines | FR-02, FR-03, FR-06 to FR-08, FR-14, FR-16 |
| 4 Approvals and actions | Policy service, approval UI, executor, simulated writes, audit log | G-01, G-03, G-05 pass; tamper and replay tests pass | FR-09 to FR-11, FR-20, FR-21, NFR-08, NFR-14 |
| 5 Evaluation and observability | Expand toward 250 evaluation cases, CI quality gate, OpenTelemetry, telemetry outbox, feedback capture | All metrics reported; regression gate active | FR-12, FR-17, TR-10, TR-12 |
| 6 Hardening and demo | Load and failure tests, threat model review, FR-15, demo script, updated STAR results | Release gates pass on held-out set | NFR-01 to NFR-04 |
| 7 AgentOps integration | Export to the separate platform, prompt registry client, contract tests | Traces visible in the platform; copilot works with platform offline | BR-06, FR-18 |
| 8 Real integrations | Real authorized adapters (vendor sandbox first), optional Bedrock | Authorization obtained; onboarding checklist complete; paid resources separately approved | Conditional |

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
| R-10 | Docker and WSL absent, so PostgreSQL, pgvector and Redis have no agreed way to run locally | High | High | Decide before Phase 1 |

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

## Open decisions before Phase 1

1. **How to run PostgreSQL, pgvector and Redis.** Options: install Docker Desktop with WSL 2 (matches TR-08, but heavy for 7.7 GB); install services natively (pgvector must be built or obtained for Windows, and Redis has no official native Windows build); or use a second machine. Each needs installation, so none has been done.
2. **Python version.** Recommend 3.12 for this project pending a dependency compatibility check on 3.14.
3. **Memory headroom.** Whether closing other applications is acceptable during model runs, or more RAM is possible.
