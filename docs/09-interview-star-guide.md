# 09. Interview STAR Guide

> Always say early: **"This is a portfolio project with a fictional client and synthetic data."**

STAR = **S**ituation, **T**ask, **A**ction, **R**esult. Phases 0 to 2C are built: a design, an operations platform on synthetic data, access control, ticket classification compared three ways, and permission-aware retrieval. Phase 3 adds a RAG copilot. Phase 3B.1 adds manual intake and a LangGraph workflow with one model-calling node. There is no approval workflow or action execution. Describe the rest as design.

## Core story (current)

**Situation.** "I set up a fictional consulting engagement: NovaTech Global, 10,000 employees, 80 support engineers, 12,000 incidents a month with a 45-minute average elapsed resolution time, and knowledge spread across ServiceNow, Jira, GitHub, Slack, SharePoint and logs."

**Task.** "As solution architect, I had to design a copilot that speeds up diagnosis without letting AI take unapproved business actions."

**Action.** "I wrote discovery questions with explicit assumptions, traced requirements to evaluation metrics, designed a deterministic LangGraph workflow with specialized agents, kept write credentials outside the model, defined a synthetic data and evaluation plan, and specified a telemetry contract for a future AgentOps platform."

**Result.** "A reviewable design with release gates and a phased roadmap, plus a working operations console over 3,000 synthetic incidents with tested SLA calculations and role-based, team-scoped access, and a measured comparison of three ticket classifiers. No business value has been measured."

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

## Classification story (Phase 2B)

**Situation.** "Tickets need a category before they can be routed, and it was tempting to assume an LLM was the answer."

**Task.** "Compare rules, classical ML and a small local LLM fairly, on an 8 GB laptop with no paid services."

**Action.** "I split by ticket template to stop near-duplicates leaking, froze a 50-case suite by hash before writing rules or prompts, used only arrival-time text, and measured abstention, injection and latency as well as accuracy."

**Result.** "Rules scored 0.94 macro F1, the local model 0.80 and TF-IDF 0.56, against a 0.85 target. I do not claim rules win: I wrote both the rules and the test tickets. The useful findings were that my synthetic data made category a service-name lookup (TF-IDF fell to 5% accuracy with names hidden), and that the model followed 4 of 6 injected instructions and asked for help on only 1 of 10 vague tickets. So none is approved for production: it stays a suggestion that a person checks, with no write path."

| Question | Key points |
|---|---|
| Why did TF-IDF have validation macro F1 1.0 and then do badly? | Services appear in every split, so the lookup generalised; new phrasings and unnamed services did not |
| How did you stop leakage? | Grouped by template, fitted on training only, tuned on validation, suite hashed |
| What does your 90% TF-IDF figure mean? | It is conditional on answering (19 of 21). End to end it is 19 of 40 |
| How biased is this? | One author saw the templates, then wrote rules, tickets and labels. I report it rather than call the rules the winner |
| Why not report the model's confidence? | A self-reported number is not a calibrated probability |
| What next with a real client? | Real labelled tickets, two independent labellers, then decide whether any model beats a service lookup |

## Retrieval story (Phase 2C)

**Situation.** "Engineers need runbooks and past fixes, but some documents are restricted and incident history is team-scoped. A search box is an easy place to leak."

**Task.** "Build keyword, semantic and hybrid retrieval where permissions apply before ranking, and measure all three on the same frozen questions, without installing new infrastructure."

**Action.** "I put access conditions in the database query, computed keyword statistics only over permitted text so scores cannot reveal hidden content, chunked to fit a 256-token embedding model and rejected truncation, froze 49 cases before writing retrieval code, and counted unauthorized results with a separately written access rule."

**Result.** "Hybrid Recall@5 was 0.96 against 0.93 semantic and 0.87 keyword, with 0 unauthorized and 0 superseded results. But keyword won on exact wording, semantic won on paraphrases, and one of four off-topic questions still returned a document. I wrote both documents and questions, so these numbers show the pipeline works, not real-world quality."

| Question | Key points |
|---|---|
| Why filter before ranking, not after? | Post-filtering leaks through counts, ranks and corpus statistics, and can return fewer than K results |
| Why not show the similarity as confidence? | It orders results; it is not the probability that a runbook is right |
| Why hybrid? | Error codes and names need exact matching; descriptions in other words need meaning |
| Why no vector database? | 64 chunks and a few hundred incident wordings; an interface leaves room for pgvector |
| What about prompt injection? | Nothing reads retrieved text except a person today. It becomes a live risk when answers are generated |
| What did you find in your own work? | Semantic latency was about 900 ms because the HTTP client reloaded TLS certificates on every call; sharing them brought p50 to 68 ms |

## RAG copilot story (Phase 3)

**Situation.** "Engineers wanted answers, not just documents, on a CPU-only laptop with a 1.5B model, without leaking secrets or restricted content."

**Task.** "Add generation only after redaction, ground it in permitted current sources, and measure it against the same model without sources."

**Action.** "I redacted at every boundary, reused permission-filtered retrieval, limited citations to supplied labels through the output schema, abstained without calling the model when evidence was weak, froze 30 cases before writing prompts, and read all 60 answers."

**Result.** "Grounded answers were correct in 10 of 30 against 2 of 30 direct, with no canary or unauthorized leak observed. But 13 were wrong, 25 of 68 claims were unsupported and 3 cases recommended something unsafe, including a restart the cited runbook forbids. I would not ship it: a citation is not proof."

| Question | Key points |
|---|---|
| Why keep a failing result? | It decides the next step: a larger model, a support check per claim, or evidence-only mode |
| What did you get wrong? | The direct baseline prompt never said when to answer, so it refused everything. I kept that run, fixed only that prompt and reran both |
| How do you stop unsafe advice? | Not by prompting alone. No tools or write path. A word-pattern screen withholds risky answers for a human, at the cost of blocking many valid ones, and it is not a proof of safety. Evidence only is the default |

## Workflow story (Phase 3B.1)

**Action.** "I put a LangGraph graph around the existing retrieval, classification and safety code. The orchestrator is a plain routing function, so every path is testable. Only one node calls a model."

**Result.** "Tests cover each route, model and node failures, team scope and redaction. I have not measured whether the workflow helps an engineer, and I would not call rule nodes intelligent agents."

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

"I designed an incident resolution copilot for a fictional technology company. It triages incidents, finds similar tickets and runbooks, analyzes logs and recommends a cited fix. The key design choice is that the model can only propose: a person approves the exact payload and deterministic code executes it. I defined how I would prove it works, including zero-tolerance safety gates and a comparison against a simpler baseline. Today it has the design, an operations console with role-based access, a measured classification comparison and permission-aware retrieval. A RAG copilot is built and measured, and is not good enough to trust unchecked. Agents are not built."

## Do not claim

- That NovaTech is a real client, or that real users or data were involved.
- That the access control is production-grade or independently tested.
- That any classifier is production-ready or that the rules score is a blind result.
- That retrieval scores reflect real runbooks, or that the copilot's answers are reliable.
- Time or cost savings. No savings figure exists; see [02](02-business-problem.md#value-measurement).
- Real ServiceNow, Jira, GitHub, Slack or SharePoint integration while adapters are simulated.
- Any metric that has not been run.

## Preparation checklist
- [ ] Draw the trust-boundary diagram from memory
- [ ] Explain the priority matrix with one example
- [ ] Name three limitations without being asked
- [ ] Describe one decision you would reverse, and what evidence would cause it (add after building)
