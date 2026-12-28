# 10. AgentOps Integration Design

> The **Enterprise AgentOps Platform is a separate, future project**. This is a proposed contract; it has not been agreed or implemented. Example values are **fictional**.

## Goals and boundaries

The platform provides monitoring, evaluation, token and cost analytics, execution tracing and prompt version management. The copilot must:

- work fully when the platform is absent or down;
- never depend on it for authorization or approval (those stay local);
- keep its own audit log, since telemetry may be sampled or dropped and is **not** an audit record.

```mermaid
flowchart LR
    APP["Copilot services"] --> OT["OpenTelemetry collector"]
    APP --> OB[("Outbox table")]
    OT -- "OTLP: traces, metrics" --> AO["AgentOps Platform"]
    OB -- "JSON events over HTTPS" --> AO
    AO -- "Prompt versions, pull" --> APP
```

## Transport

| Data | Channel | Delivery |
|---|---|---|
| Spans, metrics | OTLP | Best effort, batched |
| Business events (approvals, feedback, evaluations) | HTTPS JSON from outbox | At least once; deduplicate on `event_id` |
| Prompt registry | HTTPS pull, cached | Local fallback |

Service-to-service authentication; the collector endpoint is configuration.

## Implemented in Phase 1

Only the groundwork exists. There is no OpenTelemetry export, trace, run record, outbox or platform connection.

| Item | Behaviour |
|---|---|
| `X-Request-ID` | Accepted if safe (8 to 128 characters), otherwise generated; returned on every response and in error bodies |
| `X-Correlation-ID` | Same rules; defaults to the request ID. The web app sends one per browser tab |
| JSON logs | `service.name`, `service.version`, `deployment.environment.name`, `novatech.contract.version`, request fields and duration |
| Log-only attributes | `novatech.request.id`, `novatech.correlation.id`: additive, and not yet part of the trace schema |
| Privacy | Query strings and bodies are not logged |

## Added in Phase 2A

| Item | Behaviour |
|---|---|
| `novatech.user.id_hash`, `novatech.user.role` | On request logs for signed-in users. The hash is keyed with the local signing secret, so it changes if the secret does |
| `event.name`, `event.outcome`, `event.reason` | Log attributes for security events: additive, and not part of the trace schema |
| Audit records | Kept in the local database with usernames. They are **not** exported; telemetry is not the audit record |

## Added in Phase 2B

One log event per prediction, named `classification.prediction`, plus a stored history record. There is still no export, trace or span.

| Field | Note |
|---|---|
| `novatech.run.id`, `novatech.workflow.name`, `.version` | Run is one classification request |
| `novatech.model.name`, `novatech.model.version` | Additive. Rules version, training fingerprint or Ollama digest |
| `duration_ms`, `event.outcome` (`classified`, `abstained`, `failed`), `error.type` | Per approach |
| `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model` | Language model only |
| `novatech.prompt.id`, `novatech.prompt.version` | Language model only; the hash is in the evaluation results |
| `gen_ai.usage.input_tokens`, `.output_tokens` | Only when Ollama reports them |
| `novatech.user.id_hash`, `novatech.user.role`, request and correlation IDs | As before |

Ticket text and model explanations are neither logged nor stored.

## Added in Phase 2C

One log event per retrieval method and search, named `retrieval.search`. There is still no export, trace or span.

| Field | Note |
|---|---|
| `novatech.retrieval.method`, `.index_version`, `.top_k`, `.result_count` | Method is `keyword`, `semantic` or `hybrid` |
| `novatech.retrieval.result_ids` | **Internal documents only.** Team and restricted document IDs and incident numbers are withheld and counted in `.withheld_id_count` |
| `novatech.embedding.model` | Semantic and hybrid |
| `duration_ms`, `event.outcome` (`ok`, `empty`, `degraded`, `failed`), `error.type` | Per method |
| `novatech.user.id_hash`, `novatech.user.role`, request and correlation IDs | As before |

Query text and retrieved content are neither logged nor stored. Request logs replace incident numbers and document keys in `url.path` with `{incident}` and `{document}`. Sensitive incident or document identifiers must not be exposed through AgentOps telemetry (approved Phase 2C decision). Withholding IDs narrows the trace contract's `result_ids`; a platform must not assume the list is complete.

## Added in Phase 3

One log event per copilot question, named `copilot.run`. There is still no export, trace or span.

| Field | Note |
|---|---|
| `novatech.run.id`, `novatech.workflow.name`, `.version` | Run is one question |
| `novatech.copilot.mode` | `rag`, `direct` or `evidence` |
| `novatech.retrieval.method`, `.index_version`, `.duration_ms` | Not set for direct answers |
| `gen_ai.operation.name`, `.provider.name`, `.request.model`, `novatech.prompt.id`, `.version`, `novatech.generation.duration_ms` | Only when a model was called |
| `gen_ai.usage.input_tokens`, `.output_tokens` | Only when Ollama reports them |
| `novatech.citation.count` | Count only; no source identifiers |
| `novatech.validation.outcome`, `novatech.abstention.reason`, `novatech.redaction.count` | Codes and counts |
| `event.outcome`, `error.type`, `duration_ms` | Response status and failure code |
| `novatech.user.id_hash`, `novatech.user.role`, request and correlation IDs | As before |

Prompts, questions, responses, evidence text, credentials and source identifiers are never in the event. The log formatter also redacts every free-text value.

The safety screen adds `novatech.safety.outcome` (`withheld`, `no_listed_action`, `not_run`) and `novatech.safety.categories` (category codes only, never the withheld text).

## Trace model

```mermaid
flowchart TB
    R["run: incident.investigation"] --> A1["agent: triage"]
    R --> A2["agent: knowledge"]
    R --> A3["agent: resolution"]
    R --> AP["approval.wait"]
    R --> EX["action.execute"]
    A1 --> M1["model call"]
    A2 --> RT["retrieval"]
    A2 --> TL["tool call"]
    A3 --> M2["model call"]
```

Approval waits can be long. The pre-approval and post-approval segments are separate traces joined by `run_id` and span links.

## Standard attributes

Where OpenTelemetry GenAI semantic conventions exist, use them (`gen_ai.*`). They were still evolving when this was written, so pin a version and verify names at implementation. Project attributes use the `novatech.` prefix.

| Scope | Attribute | Required |
|---|---|---|
| All spans | `novatech.contract.version` | Yes |
| All spans | `service.name`, `service.version`, `deployment.environment.name` | Yes |
| All spans | `novatech.run.id` | Yes |
| Run | `novatech.incident.id`, `novatech.workflow.name`, `novatech.workflow.version` | Yes |
| Run | `novatech.run.status`: `completed`, `partial`, `abstained`, `awaiting_approval`, `failed` | Yes |
| Run | `novatech.user.id_hash`, `novatech.user.role` | Yes |
| Agent | `novatech.agent.name`, `novatech.agent.version` | Yes |
| Model | `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` | Yes |
| Model | `gen_ai.provider.name`, `novatech.prompt.id`, `novatech.prompt.version` | Yes |
| Retrieval | `novatech.retrieval.index_version`, `.top_k`, `.result_ids` | Yes |
| Tool | `gen_ai.tool.name`, `novatech.tool.access` (`read`, `write`), `novatech.integration.mode` | Yes |
| Approval, action | `novatech.action.id`, `.tier`, `.payload_sha256`, `novatech.approval.decision` | Yes |
| Errors | `error.type` | On failure |

## Execution trace envelope (summary record per run segment)

```json
{
  "schema": "novatech.trace-summary",
  "schema_version": "1.0.0",
  "event_id": "01J-EXAMPLE-0001",
  "occurred_at": "2026-01-15T10:32:41Z",
  "environment": "local",
  "run_id": "run-example-001",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "incident_id": "INC-SIM-000123",
  "workflow": { "name": "incident_investigation", "version": "0.1.0" },
  "status": "awaiting_approval",
  "integration_mode": "simulated",
  "duration_ms": 42150,
  "usage": {
    "input_tokens": 9120,
    "output_tokens": 1430,
    "model_calls": 5,
    "tool_calls": 7
  },
  "cost": { "amount": 0.0, "currency": "USD", "basis": "local_no_charge", "price_table_version": "none" },
  "steps": [
    {
      "span_id": "00f067aa0ba902b7",
      "kind": "agent",
      "name": "triage",
      "status": "ok",
      "duration_ms": 3100,
      "model": "example-local-model",
      "prompt": { "id": "triage.classify", "version": "3", "sha256": "example" }
    }
  ],
  "outcome": { "abstained": false, "priority": "P2", "citations": 4, "actions_proposed": 1 }
}
```

Local models have zero usage charge but not zero cost; infrastructure cost is outside this record.

## Business events

Common envelope: `schema`, `schema_version`, `event_id`, `event_type`, `occurred_at`, `environment`, `run_id`, `trace_id`, `data`.

| `event_type` | Key `data` fields |
|---|---|
| `run.finished` | status, duration, usage, cost |
| `approval.decided` | action_id, tier, decision, approver_role, edited, latency_ms |
| `action.executed` | action_id, system, mode, result, idempotency_key |
| `feedback.submitted` | verdict, reason_code, edited |
| `evaluation.completed` | case_id, dataset_version, metric, score, threshold, passed, evaluator_type, evaluator_version |

## Prompt version contract

```json
{
  "prompt_id": "triage.classify",
  "version": "3",
  "sha256": "example",
  "template": "...",
  "variables": ["incident_summary", "service_catalog"],
  "model_constraints": { "min_context_tokens": 8000 },
  "status": "approved",
  "approved_by_role": "knowledge_curator"
}
```

- Prompts start in this repository; the registry becomes an optional source in Phase 7.
- Only `approved` versions run outside development. Published versions are immutable.
- A remote prompt must match its hash and pass the evaluation gate before use. A registry cannot grant new tools or permissions.

## Privacy

| Data | Default |
|---|---|
| Prompt and completion text | **Not exported** |
| Retrieved document and log content | Not exported; IDs only |
| User identity | Keyed hash and role |
| Opt-in content capture | Synthetic environments only until privacy review; redacted; short retention |

## Versioning and testing

- Semantic versioning: additive fields are minor; removals or meaning changes are major.
- Consumers ignore unknown fields.
- From Phase 5, JSON Schemas are committed and contract-tested in CI against a local stub receiver.

## Open questions for the platform project
1. Which OpenTelemetry convention version will it accept?
2. Who owns the price table used for cost?
3. Does evaluation run in the copilot, the platform, or both?
4. Retention and tenancy rules?

Phase 3B.1 adds a `workflow.run` event: run id, workflow version, node path, failed node names, duration, abstention reason, safety outcome, citation count and, when a model ran, the generation fields above. It carries no ticket text, document or incident identifiers.
