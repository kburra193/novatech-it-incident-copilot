# 01. Client Profile

> **All content in this document is a fictional assumption** created for a portfolio engagement.

## Organization (fictional)

| Attribute | Assumed value |
|---|---|
| Company | NovaTech Global |
| Industry | Enterprise technology services |
| Employees | 10,000 |
| Office locations | 15 |
| IT support engineers | 80 |
| Monthly incidents | 12,000 |
| Average incident resolution time (elapsed) | 45 minutes |

## Derived figures (arithmetic on the assumptions)

| Figure | Value | Basis |
|---|---|---|
| Incidents per calendar day | about 400 | 12,000 / 30 |
| Incidents per engineer per month | 150 | 12,000 / 80 |
| Incidents per employee per month | 1.2 | 12,000 / 10,000 |

## Two different time measures

| Measure | Definition | Value |
|---|---|---|
| Elapsed resolution time | Incident opened to incident resolved, including queues, waiting and handoffs | 45 minutes average (fictional) |
| Active handling time | Minutes engineers spend actually working on the incident | **Unknown; must be measured** |

The 45 minutes is elapsed time. It says nothing about engineer effort, so it is **not** used to calculate workload, capacity or financial savings.

## Existing systems (fictional estate)

| System | Assumed use at NovaTech |
|---|---|
| ServiceNow | System of record for incidents, changes and the configuration database (CMDB) |
| Jira | Engineering defects and follow-up work |
| GitHub | Source code, pull requests, deployment history |
| Slack | Incident channels and escalation |
| SharePoint | Runbooks, standard operating procedures, architecture notes |
| Application logs | Per-application logs, assumed centrally searchable for only part of the estate |

## Stakeholders (fictional roles)

| Role | Interest | Involvement |
|---|---|---|
| CIO (executive sponsor) | Cost, resilience, adoption | Funding and go/no-go |
| Head of IT Service Management | SLA attainment, process integrity | Product owner |
| Support engineers (L1, L2, L3) | Faster diagnosis, less searching | Primary users |
| Incident managers | P1/P2 coordination | Approvers |
| Application owners | Safe actions on their services | Runbook and log owners |
| Information Security | Data protection, least privilege | Design approval |
| Privacy and Compliance | Personal data handling, audit | Design approval |
| Platform Engineering | Operability, cost | Hosting and integration |

## Working assumptions

| ID | Assumption |
|---|---|
| A-01 | English-language tickets, runbooks and logs in scope |
| A-02 | Support operates 24×7 for P1/P2 and business hours for P3/P4 |
| A-03 | A single tenant (NovaTech only) |
| A-04 | No external identity provider is used initially: local development accounts; single sign-on is a future enhancement |
| A-05 | Historical tickets have usable resolution notes in only part of cases; quality is uneven |
| A-06 | No real NovaTech data exists. All tickets, runbooks and logs are synthetic |
