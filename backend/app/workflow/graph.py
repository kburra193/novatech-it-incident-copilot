"""The investigation workflow: a LangGraph state graph with a deterministic orchestrator.

Routing is code, never a model's choice. Specialist nodes report back to the
orchestrator, which decides what runs next. No node can write to an incident,
run a command or call a tool that changes anything.
"""

import logging
import os
import time
from typing import TypedDict

from sqlalchemy import select

from app import redaction
from app.copilot import evidence, pipeline
from app.knowledge import search
from app.knowledge.repository import SqlRepository
from app.ml import engine
from app.models import Incident

# LangGraph's dependencies can send run contents to a hosted tracing service. Never allow it.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"

from langgraph.graph import END, START, StateGraph  # noqa: E402

VERSION = "1.0.0"
MIN_TOKENS = 3
STEP_LIMIT = 25
SPECIALISTS = ("intake", "triage", "knowledge", "history", "resolution", "verifier")
ENDINGS = ("clarify", "escalate", "review")
logger = logging.getLogger("novatech")


class State(TypedDict, total=False):
    ticket: dict  # already redacted
    generate: bool  # ask the model for a recommendation; off by default
    done: list[str]
    next: str
    triage: dict
    knowledge: dict
    history: dict
    resolution: dict | None  # only ever screened output
    verification: dict
    missing: list[str]
    errors: list[dict]
    outcome: str
    reason: str | None


def _text(ticket: dict) -> str:
    return f"{ticket['title']}. {ticket['description']}"


def route(state: State) -> str:
    """The orchestrator's whole decision, from what is already known."""
    done = state.get("done", [])
    if "intake" not in done:
        return "intake"
    if state.get("outcome") == "needs_clarification":
        return "clarify"
    for step in ("triage", "knowledge", "history"):
        if step not in done:
            return step
    if not state.get("knowledge", {}).get("sources"):
        return "escalate"  # a past incident alone does not support a recommendation
    if state["generate"] and "resolution" not in done:
        return "resolution"
    if "verifier" not in done:
        return "verifier"
    return "escalate" if state.get("outcome") == "escalated" else "review"


def build(repository: SqlRepository, settings, *, bundle=None, transport=None):
    """A graph bound to one user's permissions. The repository filters before anything is ranked."""

    def intake(state: State) -> dict:
        ticket = state["ticket"]
        if not ticket["service"] and len(set(search.tokens(_text(ticket)))) < MIN_TOKENS:
            return {"outcome": "needs_clarification", "reason": "ticket_too_vague",
                    "missing": ["Which service or device is affected", "What happens, including any error message"]}
        return {}

    def triage(state: State) -> dict:
        ticket = state["ticket"]
        text = _text(ticket)
        results = [engine.run(a, text, settings=settings, bundle=bundle, transport=transport)
                   for a in ("rules", "ml")]
        categories = {r["category"] for r in results if r["category"]}
        category = categories.pop() if len(categories) == 1 else None
        team, team_reason = engine.recommend_team(text, category)
        priority, priority_reason = engine.suggest_priority(ticket["impact"], ticket["urgency"])
        missing = [] if priority else ["Verified impact and urgency, to set a priority"]
        return {
            "triage": {
                "category": category, "suggested_team": team, "team_reason": team_reason,
                "priority": priority, "priority_reason": priority_reason,
                "approaches": [{k: r[k] for k in ("approach", "category", "outcome", "error")} for r in results],
                "note": "Suggestions only. Nothing was assigned or changed.",
            },
            "missing": [*state.get("missing", []), *missing],
        }

    def _gather(state: State, corpus: str, max_words: int) -> dict:
        return evidence.gather(repository, settings, _text(state["ticket"]), "hybrid", corpora=(corpus,),
                               max_words=max_words, transport=transport)

    def knowledge(state: State) -> dict:
        found = _gather(state, "documents", evidence.MAX_CONTEXT_WORDS)
        missing = [] if found["sources"] else ["A current runbook that covers this problem"]
        return {"knowledge": found, "missing": [*state.get("missing", []), *missing]}

    def history(state: State) -> dict:
        used = sum(len(s["excerpt"].split()) for s in state.get("knowledge", {}).get("sources", []))
        return {"history": _gather(state, "incidents", evidence.MAX_CONTEXT_WORDS - used)}

    def resolution(state: State) -> dict:
        parts = [state.get(name, {}) for name in ("knowledge", "history")]
        sources = [s for p in parts for s in p.get("sources", [])]
        found = {
            "sources": [{**s, "label": f"S{i}"} for i, s in enumerate(sources, 1)],
            "inspector": [r for p in parts for r in p.get("inspector", [])],
            "notes": list(dict.fromkeys(n for p in parts for n in p.get("notes", []))),
            "instructions_removed": sum(p.get("instructions_removed", 0) for p in parts),
            "retrieval_ms": round(sum(p.get("retrieval_ms", 0) for p in parts), 1),
        }
        # pipeline.run screens the output, so unsafe text never enters the state.
        result = pipeline.run(repository, settings, _text(state["ticket"]), mode="rag", method="hybrid",
                              found=found, transport=transport)
        missing = list(state.get("missing", []))
        if result["status"] == "failed":
            missing.append(f"A generated recommendation. {result['summary']}")
        return {"resolution": result, "missing": missing}

    def verifier(state: State) -> dict:
        answer = state.get("resolution")
        sources = answer["citations"] if answer else [
            s for name in ("knowledge", "history") for s in state.get(name, {}).get("sources", [])]
        documents = [s["id"] for s in sources if s["kind"] == "document"]
        incidents = {s["id"] for s in sources if s["kind"] == "incident"}
        visible = set(repository.db.scalars(
            select(Incident.number).where(Incident.number.in_(incidents), repository.principal.incidents())))
        readable = visible == incidents and all(evidence._passages(repository, k) for k in documents)
        check = {
            "sources_still_readable": readable,
            "citations": answer["validation"].get("citations", "none") if answer else "none",
            "safety": answer["safety"]["status"] if answer else "not_run",
            "factual_support": "not_verified",
        }
        reason = None
        if not readable:
            reason = "sources_not_readable"
        elif answer and answer["status"] == "withheld":
            reason = "unsafe_recommendation"
        elif answer and answer["status"] in ("insufficient_evidence", "needs_clarification"):
            reason = answer["abstention_reason"]
        update: dict = {"verification": check}
        if reason:
            update.update(outcome="escalated", reason=reason)
        if not readable:
            update.update(resolution=None, knowledge={}, history={})
        return update

    def clarify(state: State) -> dict:
        return {"outcome": "needs_clarification"}

    def escalate(state: State) -> dict:
        return {"outcome": "escalated", "reason": state.get("reason") or "no_runbook_evidence"}

    def review(state: State) -> dict:
        return {"outcome": "awaiting_review"}

    def specialist(name: str, work):
        def node(state: State) -> dict:
            try:
                update = work(state)
            except Exception:  # one failed node gives a partial result that names what is missing
                logger.error("workflow node failed", exc_info=True)
                update = {"errors": [*state.get("errors", []), {"node": name, "code": "node_failed"}],
                          "missing": [*state.get("missing", []), f"The {name} step, which failed"]}
                if name in ("intake", "verifier"):  # without these nothing may be trusted
                    update.update(outcome="escalated", reason=f"{name}_failed", resolution=None)
            return {**update, "done": [*state.get("done", []), name]}
        return node

    def orchestrator(state: State) -> dict:
        if state.get("reason") == "intake_failed":
            return {"next": "escalate"}
        return {"next": route(state)}

    graph = StateGraph(State)
    graph.add_node("orchestrator", orchestrator)
    for name, work in zip(SPECIALISTS, (intake, triage, knowledge, history, resolution, verifier)):
        graph.add_node(name, specialist(name, work))
        graph.add_edge(name, "orchestrator")
    for name, work in zip(ENDINGS, (clarify, escalate, review)):
        graph.add_node(name, work)
        graph.add_edge(name, END)
    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges("orchestrator", lambda state: state["next"], [*SPECIALISTS, *ENDINGS])
    return graph.compile()


def run(compiled, ticket: dict, generate: bool, save) -> tuple[State, list[dict]]:
    """Calls `save(state, trace)` after every node, so a partial run is kept."""
    ticket = {**ticket, "title": redaction.clean(ticket["title"]),
              "description": redaction.clean(ticket["description"])}
    state: State = {"ticket": ticket, "generate": generate, "done": [], "missing": [], "errors": []}
    trace: list[dict] = []
    started = time.perf_counter()
    for step in compiled.stream(state, {"recursion_limit": STEP_LIMIT}, stream_mode="updates"):
        for node, update in step.items():
            state.update(update or {})
            now = time.perf_counter()
            entry = {"node": node, "duration_ms": round((now - started) * 1000, 1)}
            if node == "orchestrator":
                entry["routed_to"] = state["next"]
            started = now
            trace.append(entry)
            save(state, trace)
    return state, trace
