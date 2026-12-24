# NovaTech Enterprise IT Incident Resolution Copilot

> **Fictional engagement.** NovaTech Global, its people, systems, volumes and targets are **invented assumptions** for a consulting portfolio project. No real client, data or production system is involved.

An AI copilot that helps IT support engineers classify incidents, investigate historical tickets, retrieve runbooks, analyze application logs and recommend resolutions. **No business action is performed without human approval.**

## Status

| Item | State |
|---|---|
| Current phase | **Phase 0: discovery and design, approved.** Phase 1 not started |
| Application code | Not started |
| Integrations | None built. The first implementation will use **simulated** integrations only |
| Measured results | None. Every metric in these documents is a **target**, not an achievement |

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
