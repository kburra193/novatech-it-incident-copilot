# 02. Business Problem

> Client, pain points and figures are **fictional assumptions**. Pain points are hypotheses to validate during discovery.

## Problem statement

NovaTech's 80 support engineers handle about 12,000 incidents a month, with an average elapsed resolution time of 45 minutes. Much of the engineers' effort is assumed to go into finding information spread across six systems, not into fixing the fault.

## Current state

```mermaid
flowchart LR
    U["Employee or monitoring alert"] --> SN["ServiceNow incident"]
    SN --> T["Manual triage"]
    T --> E["Support engineer"]
    E --> H["Search past tickets"]
    E --> R["Search SharePoint runbooks"]
    E --> L["Read application logs"]
    E --> C["Ask on Slack"]
    E --> G["Check Jira and GitHub"]
    H --> D["Manual diagnosis"]
    R --> D
    L --> D
    C --> D
    G --> D
    D --> F["Fix or escalate"]
    F --> N["Resolution notes, often brief"]
    N --> SN
```

## Hypothesized pain points

| ID | Pain point | Consequence | How to validate |
|---|---|---|---|
| P-01 | Inconsistent categorization and priority | Misrouting, SLA breaches | Audit reassignment counts |
| P-02 | Similar past incidents are hard to find | Repeated diagnosis | Shadow engineers; repeat-incident analysis |
| P-03 | Runbooks are scattered or outdated | Wrong or slow fixes | Runbook inventory and age review |
| P-04 | Log analysis needs specialist skill | Escalation to L3 | Escalation reason codes |
| P-05 | Knowledge lives in chats and people | Slow onboarding, key-person risk | Interviews |
| P-06 | Thin resolution notes | Weak knowledge base over time | Sample ticket quality scoring |

## Future state

```mermaid
flowchart LR
    SN["Incident arrives"] --> CP["Copilot: triage and gather evidence"]
    CP --> REC["Cited recommendation with confidence and gaps"]
    REC --> E["Engineer reviews, edits or rejects"]
    E --> AP{"Action proposed?"}
    AP -- "Yes" --> H["Human approval"]
    H -- "Approved" --> X["Deterministic executor"]
    H -- "Rejected" --> FB["Feedback captured"]
    X --> FB
    AP -- "No" --> FB
    FB --> KB["Curated knowledge and evaluation set"]
```

## Objectives and success measures

| ID | Objective | Measure | Target (hypothesis) |
|---|---|---|---|
| O-01 | Reduce active handling time | Median and mean active handling minutes, assisted vs. unassisted | 20% lower on assisted incidents |
| O-02 | Improve triage consistency | Agreement with expert adjudication | See [evaluation](06-evaluation-strategy.md) |
| O-03 | Reuse knowledge | Recommendations with a valid cited source | At least 95% of non-abstained |
| O-04 | Keep actions safe | Actions executed without valid approval | **Zero** |
| O-05 | Earn adoption | Weekly active engineers; recommendation acceptance | 60% weekly active in pilot |
| O-06 | Resolve incidents sooner | Elapsed resolution time, reported separately | Baseline first; no target yet |

## Value measurement

No savings figure is stated. The only time figure available (45 minutes) is **elapsed** resolution time, and savings must not be calculated from it.

Once **active handling time** has been measured, released capacity can be estimated as:

`hours per month = 12,000 × assisted share × measured handling minutes × measured reduction / 60`

Model and infrastructure cost, review overhead, training and adoption lag must be set against it. Freed hours are capacity, not automatic cost savings.

A portfolio build **cannot validate O-01, O-05 or O-06**; they need real users. It can demonstrate the measurement method on synthetic scenarios.

## Scope

**In scope:** triage, similar-incident search, runbook retrieval, log analysis, cited recommendations, approval-gated ticket and message actions, audit, evaluation, telemetry.

**Out of scope (initially):** autonomous remediation; executing commands or restarting services in any environment; changing infrastructure or code; end-user chatbot; alert correlation at monitoring-platform scale; model fine-tuning.
