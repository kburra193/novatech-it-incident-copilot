# 05. Enterprise Integrations

> **No real integration exists or is authorized.** NovaTech is fictional. "Future real" below describes what would be needed, not what is available.

## Two modes, one contract

```mermaid
flowchart LR
    AG["Agents"] --> GW["Tool gateway: policy, schema, audit"]
    GW --> MCP["MCP servers"]
    MCP --> IF["Adapter interface"]
    IF --> SIM["Simulated adapter: synthetic data"]
    IF -.-> REAL["Real adapter: future, needs authorization"]
    SIM --> DB[("Mock stores")]
    REAL -.-> VENDOR["Vendor APIs"]
```

| Aspect | Simulated (Phases 1 to 7) | Future real (Phase 8, conditional) |
|---|---|---|
| Data | Synthetic only | Client data under agreement |
| Credentials | None | Least-privilege service identities in a secrets manager |
| Writes | Change mock stores only | Vendor sandbox first, then production by approval |
| Labeling | "SIMULATED" badge in UI; `integration.mode=simulated` in responses and traces | `integration.mode=sandbox` or `production` |
| Failures | Injected latency, errors, rate limits | Real; handled by the same retry policy |

Mode is set by deployment configuration. A model or user prompt cannot change it.

There are two modes: **simulated** and **real authorized** (reported as `sandbox` or `production`). They are kept apart:

- Separate adapter classes, configuration and credentials; the simulated mode holds no vendor credentials.
- Real mode starts only with a recorded authorization and explicit configuration for that system; otherwise it fails at startup.
- No fallback in either direction: a failing real call never returns simulated data.
- No tool in either mode runs system commands or changes infrastructure.

## System by system

| System | Purpose | Read tools | Write tools (approval required) | Simulation | Likely real route |
|---|---|---|---|---|---|
| ServiceNow | Incidents, CMDB | `incident.get`, `incident.search`, `ci.get` | `incident.add_work_note`, `incident.update_fields`, `incident.assign` | Mock tables | Table API, OAuth |
| Jira | Defects | `issue.search`, `issue.get` | `issue.create`, `issue.add_comment` | Mock issues | Jira REST API |
| GitHub | Code and deploy context | `commits.list`, `pulls.list`, `deployments.list` | None | Fixture repository history | GitHub App, read-only |
| Slack | Incident communication | `channel.search` | `message.post` | Mock channels | Slack Web API, bot scopes |
| SharePoint | Runbooks | `documents.search`, `documents.get` | None initially | Markdown files with access lists | Microsoft Graph |
| App logs | Diagnosis | `logs.query`, `logs.signatures` | None | Generated log files | Query API of the client's log platform |

Vendor API names, scopes and limits must be verified against current vendor documentation before Phase 8.

## Ingestion and synchronization

| Source | Approach | Notes |
|---|---|---|
| Resolved tickets | Batch backfill, then incremental by update time | Redact before indexing |
| Runbooks | Change-driven sync; section-level chunking | Carry version, owner, review date and access list |
| Logs | Query on demand for a bounded window | Never bulk-embedded |
| Deletions and permission changes | Propagate to the index | Stale access lists are a data leak risk |

## Tool contract rules

1. Every tool has a typed input and output schema and is declared `read` or `write`.
2. The calling user's identity travels with each request; authorization is checked server-side.
3. Read results are size-limited and marked as untrusted content.
4. Write tools are **not exposed to any model**. Agents emit a proposal; only the executor calls writes, with a valid approval token.
5. Writes carry an idempotency key and, where supported, the expected record version.
6. Timeouts, bounded retries with backoff, and a circuit breaker per system.
7. Third-party MCP servers are not used without security review; versions are pinned.

## Onboarding checklist for any real integration

- [ ] Written authorization from the system owner
- [ ] Data processing and privacy review
- [ ] Least-privilege scopes documented
- [ ] Sandbox testing passed, including permission-denial cases
- [ ] Rate limits and failure behavior verified
- [ ] Credential rotation and revocation tested
- [ ] Kill switch that disables writes per system
