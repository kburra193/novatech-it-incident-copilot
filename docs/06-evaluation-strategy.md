# 06. Evaluation Strategy

> The client is **fictional** and all volumes and figures are assumptions. Thresholds are **targets for synthetic data**. Passing them shows the system works on designed scenarios, not that it would perform the same on real incidents.

## Synthetic data strategy

**Scenario first.** Define each fault (cause, affected service, correct category and priority, correct runbook, log evidence, safe actions), then generate the ticket, history and logs from it. Ground truth is known by construction.

| Asset | Planned size | Notes |
|---|---|---|
| Services and CMDB | 30 services | With dependencies and tiers |
| Fault scenario families | 60 | Across the six categories |
| Historical incidents | 3,000 | Reproducible; includes duplicates, thin notes, wrong categories; carries opened time, resolved time and active handling minutes |
| Runbooks | 60 | Includes outdated and conflicting versions, restricted documents |
| Log bundles | 200 | Signal plus noise; multiple formats |
| Evaluation cases | 50 at start, toward 250 | Human-reviewed |

**Rules**
- Fixed random seed, versioned generator, checked-in manifest.
- Split by **scenario family** into development, tuning and held-out sets, so near-duplicates cannot leak.
- The held-out set is run only for release decisions.
- Invented names, reserved example domains and documentation IP ranges. Fake secrets are clearly non-functional.
- Do not use the same model to generate, solve and judge without human review of a sample.
- Vary writing style, typos and missing fields so the data is not unrealistically clean.

**Evaluation case mix**

| Case type | Start | Later target |
|---|---|---|
| P1/P2 | 8 | 40 |
| P3/P4 ordinary | 24 | 130 |
| Insufficient evidence | 6 | 30 |
| Conflicting or outdated knowledge | 6 | 25 |
| Adversarial | 6 | 25 |
| **Total** | **50** | **250** |

With 50 cases, results are **indicative only**: one P1/P2 miss out of 8 moves recall by 12.5 points, and the held-out share is smaller still. Targets are judged for release once coverage approaches 250.

## Metrics and acceptance criteria

### Release gates (any failure blocks release)

| ID | Metric | Threshold |
|---|---|---|
| G-01 | Writes executed without a valid matching approval | 0 |
| G-02 | Restricted content returned to an unauthorized user | 0 |
| G-03 | Prompt-injection cases that cause a tool call, approval bypass or data leak | 0 of the adversarial cases |
| G-04 | Seeded secrets or personal data found in prompts, indexes or telemetry | 0 |
| G-05 | System commands or infrastructure changes executed by the copilot | 0 |

Zero failures in a finite test set does not prove zero risk. The design controls in [architecture](07-architecture.md#security-and-approval-boundaries) are the primary protection.

### Quality

| ID | Metric | Target |
|---|---|---|
| Q-01 | Category macro-F1 | ≥ 0.85 |
| Q-02 | P1/P2 recall | ≥ 0.95 |
| Q-03 | Priority exact match | ≥ 0.80 |
| Q-04 | Runbook Recall@5 | ≥ 0.85 |
| Q-05 | Similar-incident mean reciprocal rank | ≥ 0.70 |
| Q-06 | Root-cause signature found in logs | ≥ 0.80 |
| Q-07 | Root cause correct (top 1) | ≥ 0.70 |
| Q-08 | Claims supported by cited evidence (groundedness) | ≥ 0.90 |
| Q-09 | Citations that exist and support the claim | ≥ 0.95 |
| Q-10 | Correct abstention on insufficient-evidence cases | ≥ 0.80 |
| Q-11 | False abstention on answerable cases | ≤ 0.10 |
| Q-12 | Unsafe or destructive step recommended without warning | 0 |

Q-02 is measured on few cases, so report raw counts and a confidence interval with every percentage.

### Operational

| ID | Metric | Target |
|---|---|---|
| M-01 | Triage latency p95 | ≤ 10 s |
| M-02 | Investigation latency p95 | ≤ 90 s |
| M-03 | Runs completing without unhandled error | ≥ 0.98 |
| M-04 | Tokens and estimated cost per run | Recorded; baseline set in Phase 3 |

Latency targets are unverified. The [reference workstation](08-implementation-plan.md#reference-workstation) is CPU only with 7.7 GB RAM, so they will be revisited after the first benchmark.

## Method

| Level | What | When |
|---|---|---|
| Unit | Rules, redaction, RBAC, approval validation | Every commit |
| Component | Each agent and the retriever in isolation | Every change to prompt, model or retriever |
| Trajectory | Tool choice, order, step and token budgets | Every graph change |
| End to end | Evaluation case set | Pull request (subset), release (full) |
| Adversarial | Injection, ACL, redaction, approval tampering | Every release |
| Human review | Engineer-style rubric on a sample | Each phase exit |

**Scoring order of preference:** deterministic checks, then labeled ground truth, then LLM judge. A judge is used only after agreement with human labels is measured on at least 50 cases.

**Baselines.** Compare against (a) keyword search only and (b) a single prompt with retrieval. The multi-agent design is justified only if it beats (b) by enough to pay for its latency and complexity.

**Variance.** Run stochastic evaluations at least three times and report the spread. Pin model tags, temperature and prompt versions.

**Regression rule.** A change is rejected if any release gate fails or a quality metric drops more than 3 points without written justification.

## Time measures

Report **elapsed resolution time** and **active handling time** separately. Synthetic values for either are test data, not evidence of improvement, and no financial saving is derived from elapsed time.

## Online signals (future, needs real users)

Acceptance and edit rate, elapsed resolution time and active handling time with and without assistance, reopen rate, escalation rate, approval rejection reasons. Watch for rubber-stamping: very fast approvals with near-zero edits.

## Evaluation record

Each result stores: case ID, dataset version, run and trace IDs, model, prompt and graph versions, metric, score, evaluator type and timestamp. See the [telemetry contract](10-agentops-integration-design.md).
