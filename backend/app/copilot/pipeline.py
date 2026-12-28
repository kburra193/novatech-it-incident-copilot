"""One question in, one validated answer (or an abstention) out. Nothing is executed or changed."""

import json
import re
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import redaction
from app.copilot import evidence, prompts, safety
from app.knowledge import search
from app.knowledge.repository import SqlRepository
from app.ml import engine, llm

MODES = ("rag", "direct", "evidence")
MIN_SUPPORT = 0.5


class Item(BaseModel):
    text: str = Field(max_length=2000)
    sources: list[str] = []


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^(answered|needs_clarification|insufficient_evidence)$")
    summary: str = Field(max_length=4000)
    findings: list[Item] = Field(max_length=10)
    steps: list[Item] = Field(max_length=15)
    missing_information: list[str] = Field(max_length=10)


def _prompt(question: str, incident: dict | None, sources: list[dict]) -> str:
    def quoted(text: str) -> str:  # text cannot close its own block
        return re.sub(r"</?(?:question|incident|evidence)[^>]*>", " ", text, flags=re.I)

    parts = [f"<question>\n{quoted(question)}\n</question>"]
    if incident:
        parts.append("<incident>\nThe incident being worked on now. It is context, not evidence.\n"
                     f"{quoted(incident['description'])}\n</incident>")
    for s in sources:
        kind = "RUNBOOK" if s["kind"] == "document" else "PAST INCIDENT"
        parts.append(f'<evidence label="{s["label"]}" kind="{kind}">\n{quoted(s["title"])}\n{quoted(s["excerpt"])}\n</evidence>')
    return "\n\n".join(parts)


def _generate(settings, system: str, user: str, labels: list[str] | None, transport) -> tuple[Answer, dict]:
    payload = {
        "model": settings.llm_model, "stream": False, "format": prompts.schema(labels), "keep_alive": "5m",
        "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": 900, "repeat_penalty": 1.15},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    usage: dict[str, int] = {}
    if not engine.llm_slot.acquire(blocking=False):
        raise llm.LlmError("busy", "The local model is handling another request. Try again shortly.")
    try:
        with httpx.Client(base_url=settings.ollama_url, timeout=settings.copilot_timeout_seconds,
                          transport=transport, trust_env=False) as client:
            response = client.post("/api/chat", json=payload)
        if response.status_code == 404:
            raise llm.LlmError("model_missing", f"Model {settings.llm_model} is not installed.")
        response.raise_for_status()
        body = response.json()
        for name, key in (("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens")):
            if isinstance(body.get(name), int):
                usage[key] = body[name]
        return Answer.model_validate(json.loads(body["message"]["content"])), usage
    except httpx.TimeoutException:
        raise llm.LlmError("timeout", "The local model did not answer in time.", usage) from None
    except httpx.HTTPError:
        raise llm.LlmError("unavailable", "The local model service is not reachable.", usage) from None
    except (ValueError, KeyError, TypeError, ValidationError):
        raise llm.LlmError("invalid_output", "The local model did not return a valid answer.", usage) from None
    finally:
        engine.llm_slot.release()


def support(claim: str, texts: list[str]) -> float:
    """Share of the claim's words found in its cited sources. A screen, not proof of support."""
    words = set(search.tokens(claim))
    found = set(search.tokens(" ".join(texts)))
    return len(words & found) / len(words) if words else 0.0


def _validate(answer: Answer, sources: list[dict], grounded: bool) -> tuple[dict, int, int]:
    """Redacts the output and drops anything without a citation to supplied evidence."""
    by_label = {s["label"]: s for s in sources}
    invalid = redactions = 0

    def clean(text: str) -> str:
        nonlocal redactions
        result = redaction.redact(text.strip())
        redactions += result.total
        return result.text[:600]

    def items(values: list[Item]) -> list[dict]:
        nonlocal invalid
        kept = []
        for value in values:
            labels = list(dict.fromkeys(l for l in value.sources if l in by_label))
            invalid += len([l for l in value.sources if l not in by_label])
            if not value.text.strip() or (grounded and not labels):
                invalid += grounded and not value.sources
                continue
            item = {"text": clean(value.text), "citations": labels}
            if grounded:
                cited = [f"{by_label[l]['title']} {by_label[l]['excerpt']}" for l in labels]
                item["weak_support"] = support(value.text, cited) < MIN_SUPPORT
                item["basis"] = "runbook" if any(by_label[l]["kind"] == "document" for l in labels) else "past_incident"
            kept.append(item)
        return kept

    output = {
        "status": answer.status, "summary": clean(answer.summary),
        "findings": items(answer.findings), "steps": items(answer.steps),
        "missing_information": [clean(m) for m in answer.missing_information if m.strip()],
    }
    if answer.status != "answered":
        output["findings"], output["steps"] = [], []
    return output, invalid, redactions


def run(repository: SqlRepository, settings, question: str, *, mode: str, method: str, incident: dict | None = None,
        transport=None, found: dict | None = None) -> dict:
    """`question` and the incident description must already be redacted.

    `found` is evidence already gathered for this user, so that a workflow does not retrieve it twice.
    """
    started = time.perf_counter()
    result = {
        "mode": mode, "method": method, "question": question, "status": "insufficient_evidence",
        "abstention_reason": None, "summary": "", "findings": [], "steps": [], "missing_information": [],
        "citations": [], "inspector": [], "limitations": [], "warnings": [], "error": None,
        "retrieval_ms": None, "generation_ms": None, "usage": None, "model": None,
        "validation": {"outcome": "not_applicable", "removed_uncited": 0, "weakly_supported": 0},
        "output_redactions": 0, "evidence_instructions_removed": 0,
    }

    def finish():
        safety.apply(result)
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return result

    if not incident and len(set(search.tokens(question))) < 2:
        result.update(status="needs_clarification", abstention_reason="question_too_vague",
                      summary="Say which service or device is affected and what happens.",
                      missing_information=["What is affected", "What happens, including any error message"])
        return finish()

    sources: list[dict] = []
    if mode != "direct":
        query = f"{question} {incident['description']}" if incident else question
        if found is None:
            found = evidence.gather(repository, settings, query, method, transport=transport,
                                    exclude_number=incident["number"] if incident else None)
        sources = found["sources"]
        result.update(citations=sources, inspector=found["inspector"], retrieval_ms=found["retrieval_ms"],
                      warnings=found["notes"], evidence_instructions_removed=found["instructions_removed"])
        if not sources:
            result.update(abstention_reason="no_relevant_evidence",
                          summary="No relevant content that you can access was found, so no answer is given.",
                          missing_information=["A runbook or resolved incident that covers this question"])
            return finish()

    if mode == "evidence":
        result.update(status="evidence_only", summary="Evidence only. No language model was used.")
        result["limitations"] = ["Read the sources; nothing has been summarised or checked against your case."]
        return finish()

    result["model"] = settings.llm_model
    begun = time.perf_counter()
    try:
        answer, usage = _generate(
            settings, prompts.RAG_SYSTEM if mode == "rag" else prompts.DIRECT_SYSTEM,
            _prompt(question, incident, sources), [s["label"] for s in sources] or None, transport)
    except llm.LlmError as error:
        result.update(status="failed", error=error.code, summary=error.message, usage=error.usage or None,
                      generation_ms=round((time.perf_counter() - begun) * 1000, 1))
        result["validation"]["outcome"] = "failed"
        return finish()
    result["generation_ms"] = round((time.perf_counter() - begun) * 1000, 1)
    result["usage"] = usage or None

    output, invalid, redactions = _validate(answer, sources, grounded=mode == "rag")
    result.update(output, output_redactions=redactions)
    validation = result["validation"]
    validation["removed_uncited"] = invalid
    validation["weakly_supported"] = sum(i.get("weak_support", False) for i in result["findings"] + result["steps"])
    validation["outcome"] = "adjusted" if invalid or redactions else "passed"
    if result["status"] != "answered":
        result["abstention_reason"] = "model_abstained"
    elif mode == "rag" and not (result["findings"] or result["steps"]):
        result.update(status="insufficient_evidence", abstention_reason="no_cited_claims",
                      summary="The model did not tie any statement to a source, so the answer is withheld.")
        validation["outcome"] = "rejected"

    if mode == "rag":
        result["limitations"] = [
            "A citation shows which source was used, not that the source supports every statement. Open it and check.",
        ]
        if any(s["kind"] == "incident" for s in sources):
            result["limitations"].append("A similar past incident does not prove the cause of this one.")
        if validation["weakly_supported"]:
            result["limitations"].append("Statements marked weak use words that are not in their cited source.")
    else:
        result["limitations"] = ["Not grounded: written from the model's general knowledge, with no sources. "
                                 "It may not match NovaTech procedures."]
    return finish()
