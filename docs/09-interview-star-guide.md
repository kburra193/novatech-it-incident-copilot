# 09. Interview STAR Guide

> Always say early: **"This is a portfolio project with a fictional client and synthetic data."**

STAR = **S**ituation, **T**ask, **A**ction, **R**esult. Phases 0 and 1 are complete: a design, and an operations platform on synthetic data with no AI yet. Describe the rest as design.

## Core story (current, Phase 0)

**Situation.** "I set up a fictional consulting engagement: NovaTech Global, 10,000 employees, 80 support engineers, 12,000 incidents a month with a 45-minute average elapsed resolution time, and knowledge spread across ServiceNow, Jira, GitHub, Slack, SharePoint and logs."

**Task.** "As solution architect, I had to design a copilot that speeds up diagnosis without letting AI take unapproved business actions."

**Action.** "I wrote discovery questions with explicit assumptions, traced requirements to evaluation metrics, designed a deterministic LangGraph workflow with specialized agents, kept write credentials outside the model, defined a synthetic data and evaluation plan, and specified a telemetry contract for a future AgentOps platform."

**Result.** "A reviewable design with release gates and a phased roadmap, plus a working operations console over 3,000 synthetic incidents with tested SLA calculations. No AI capability has been built or measured yet."

## Result template (fill in only with measured values)

"On `[n]` held-out synthetic cases, P1/P2 recall was `[x of y]`, runbook Recall@5 `[x]`, groundedness `[x]`, with `[0]` unapproved actions across `[n]` adversarial cases. Compared with a single-prompt baseline, the agent workflow `[improved or did not improve]` `[metric]` by `[x]` at `[x]` s extra latency."

## Deep-dive stories (design rationale today)

| Question | Key points |
|---|---|
| Why multi-agent? | Separate tools, permissions and tests per task. It must beat a single-prompt baseline, or agents get merged |
| How do you stop prompt injection? | It cannot be fully prevented in the model. Limit the blast radius: no write tools in the model zone, hash-bound approvals, schema checks |
| How do you handle hallucination? | Citations, verifier, abstention, measured groundedness |
| Why not full automation? | Cost of a wrong action is high and trust is unproven; autonomy could expand per action type with evidence |
| Why local models? | Privacy, cost and reproducibility; trade-off is quality and latency |
| How do you prioritize incidents? | Impact and urgency matrix with rule floors; the model supplies signals only |
| How would you prove value? | Compare assisted and unassisted active handling time, and separately elapsed time, with real users; synthetic tests cannot show this |
| What would you do differently with a real client? | Discovery and data quality assessment first, narrow pilot on one category |

## Sixty-second version

"I designed an incident resolution copilot for a fictional technology company. It triages incidents, finds similar tickets and runbooks, analyzes logs and recommends a cited fix. The key design choice is that the model can only propose: a person approves the exact payload and deterministic code executes it. I defined how I would prove it works, including zero-tolerance safety gates and a comparison against a simpler baseline. It is currently at design stage."

## Do not claim

- That NovaTech is a real client, or that real users or data were involved.
- Time or cost savings. No savings figure exists; see [02](02-business-problem.md#value-measurement).
- Real ServiceNow, Jira, GitHub, Slack or SharePoint integration while adapters are simulated.
- Any metric that has not been run.

## Preparation checklist
- [ ] Draw the trust-boundary diagram from memory
- [ ] Explain the priority matrix with one example
- [ ] Name three limitations without being asked
- [ ] Describe one decision you would reverse, and what evidence would cause it (add after building)
