# 09. Interview STAR Guide

> Always say early: **"This is a portfolio project with a fictional client and synthetic data."**

STAR = **S**ituation, **T**ask, **A**ction, **R**esult. Phases 0, 1 and 2A are complete: a design, an operations platform on synthetic data, and access control. There is no AI yet. Describe the rest as design.

## Core story (current)

**Situation.** "I set up a fictional consulting engagement: NovaTech Global, 10,000 employees, 80 support engineers, 12,000 incidents a month with a 45-minute average elapsed resolution time, and knowledge spread across ServiceNow, Jira, GitHub, Slack, SharePoint and logs."

**Task.** "As solution architect, I had to design a copilot that speeds up diagnosis without letting AI take unapproved business actions."

**Action.** "I wrote discovery questions with explicit assumptions, traced requirements to evaluation metrics, designed a deterministic LangGraph workflow with specialized agents, kept write credentials outside the model, defined a synthetic data and evaluation plan, and specified a telemetry contract for a future AgentOps platform."

**Result.** "A reviewable design with release gates and a phased roadmap, plus a working operations console over 3,000 synthetic incidents with tested SLA calculations and role-based, team-scoped access. No AI capability has been built or measured yet."

## Access control story (Phase 2A)

**Situation.** "The console showed every incident to anyone who could reach it, and later AI features would have inherited that."

**Task.** "Add sign-in and roles before building any AI, so retrieval can filter by permission from its first day."

**Action.** "I used Argon2id, short-lived access tokens held in memory and rotating refresh cookies, and re-read role and teams from the database on each request. I put team scope inside the queries rather than filtering results, so aggregates cannot leak, and tested that by deleting every other team's data and comparing responses."

**Result.** "118 backend tests and 40 browser checks across four roles pass locally on SQLite. It is local-only and not production-ready: no TLS, SSO or MFA, and no independent security review or penetration test."

| Question | Key points |
|---|---|
| Why not put the role in the token? | A role change or disabled account would stay valid until expiry. A database read per request is cheap at this scale |
| Why not localStorage? | Any injected script could copy a long-lived token. Memory plus an HttpOnly cookie limits that, though a script could still act while the page is open |
| How can totals leak data? | A global count or chart reveals other teams' volumes even if rows are hidden |
| Why can the administrator not see incidents? | Separation of duties: configuring access is not the same as needing the data |
| What would production need? | SSO with multi-factor sign-in, TLS, a shared rate limit store, protected audit storage, review and testing |

## Test isolation story (Phase 2A)

**Situation.** "A browser check failed on a cookie assertion. The new, empty test profile held Microsoft cookies, including a sign-in cookie: Edge had signed it in from the Windows account."

**Task.** "Make sure automated tests never touch a personal account or the demo data."

**Action.** "I moved the checks to a new Chrome profile with sync and sign-in off and all outside network blocked, gave each run its own database and random passwords, and made the run fail if a foreign cookie or signed-in account appears. I also deleted the leftover test profiles and documented what I could not verify."

**Result.** "40 checks pass repeatably without touching the demo database. The lesson: a new browser profile is not automatically an isolated one, so assert isolation instead of assuming it."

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

"I designed an incident resolution copilot for a fictional technology company. It triages incidents, finds similar tickets and runbooks, analyzes logs and recommends a cited fix. The key design choice is that the model can only propose: a person approves the exact payload and deterministic code executes it. I defined how I would prove it works, including zero-tolerance safety gates and a comparison against a simpler baseline. Today it has the design, an operations console on synthetic data and role-based access; the AI is not built yet."

## Do not claim

- That NovaTech is a real client, or that real users or data were involved.
- That the access control is production-grade or independently tested.
- Time or cost savings. No savings figure exists; see [02](02-business-problem.md#value-measurement).
- Real ServiceNow, Jira, GitHub, Slack or SharePoint integration while adapters are simulated.
- Any metric that has not been run.

## Preparation checklist
- [ ] Draw the trust-boundary diagram from memory
- [ ] Explain the priority matrix with one example
- [ ] Name three limitations without being asked
- [ ] Describe one decision you would reverse, and what evidence would cause it (add after building)
