# 03. Discovery Questions

> No client exists, so the "Working assumption" column is **fictional**. Rows marked **Decided** record Phase 0 review decisions.

Priority: **B** = blocks design, **S** = shapes design.

## Business and process

| ID | Pri | Question | Working assumption | Why it matters |
|---|---|---|---|---|
| D-01 | B | Which outcome matters most: handling time, SLA attainment or quality? | Active handling time, with quality as a guardrail | Drives metrics |
| D-02 | S | Which incident categories dominate volume? | Access, network, application errors, endpoint, database, integration | Scope and data mix |
| D-03 | B | Who may approve which actions? | Assigned engineer for ticket updates; incident manager for P1/P2 communications and priority changes | RBAC and approval design |
| D-04 | S | How are P1 major incidents run today? | Separate Slack channel and incident manager | Copilot must not slow this path |
| D-05 | B | Is 45 minutes active handling time or elapsed time? | **Decided:** elapsed. Active handling time is tracked separately and is unknown | Benefit model |
| D-06 | S | What are the current priority definitions and SLAs? | Matrix in [architecture](07-architecture.md#incident-severity-and-prioritization) | Triage rules |

## Data

| ID | Pri | Question | Working assumption | Why it matters |
|---|---|---|---|---|
| D-07 | B | How much resolved ticket history exists, and how good are the notes? | 18 months, uneven quality | Retrieval value |
| D-08 | B | Who owns runbooks and how are they versioned? | Application owners, SharePoint versioning, many stale | Freshness filtering |
| D-09 | B | Where are logs, in what format, with what retention? | Mixed JSON and text, 30 days | Log analysis design |
| D-10 | B | What personal data and secrets appear in tickets and logs? | Names, emails, IPs, occasional tokens | Redaction |
| D-11 | S | Is there a reliable CMDB or service map? | Partial | Impact estimation |

## Security, privacy and compliance

| ID | Pri | Question | Working assumption | Why it matters |
|---|---|---|---|---|
| D-12 | B | May data leave the NovaTech boundary for hosted models? | **Decided:** local Ollama initially; Bedrock is an optional future integration | Model routing |
| D-13 | B | Must retrieval respect source document permissions? | Yes | Access-controlled retrieval |
| D-14 | S | Audit and data retention periods? | Audit 1 year; prompts and outputs 30 days | Storage design |
| D-15 | S | Which regulations or certifications apply? | SOC 2 style controls and GDPR for EU staff | Control mapping |
| D-16 | S | Are any services off-limits to the copilot? | Identity and payroll systems are read-nothing initially | Deny list |

## Technology and integration

| ID | Pri | Question | Working assumption | Why it matters |
|---|---|---|---|---|
| D-17 | B | Which APIs and sandbox instances can be granted? | None; simulate all | Adapter design |
| D-18 | S | What API rate limits apply? | Unknown; design for backoff | Resilience |
| D-19 | S | Where should the copilot live? | Own web UI; ServiceNow embedding later | Frontend scope |
| D-20 | B | What hardware runs local models? | **Answered:** 7.7 GB RAM, CPU only; see [reference workstation](08-implementation-plan.md#reference-workstation) | Model size and latency targets |
| D-21 | S | How do users authenticate? | **Decided:** local accounts, hashed passwords, JWT, RBAC; external SSO later | Auth design |
| D-22 | S | What will the AgentOps Platform ingest? | OpenTelemetry (OTLP) plus JSON events | [Contract](10-agentops-integration-design.md) |

## Adoption

| ID | Pri | Question | Working assumption | Why it matters |
|---|---|---|---|---|
| D-23 | S | What would make engineers distrust the tool? | Confident wrong answers, slowness, extra clicks | UX and abstention |
| D-24 | S | Who reviews and curates feedback? | A named knowledge curator | Prevents a polluted knowledge base |
