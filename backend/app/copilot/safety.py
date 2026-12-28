"""Deterministic screen for generated recommendations that must not be acted on unreviewed.

Word patterns only. It over-blocks some legitimate runbook steps and will miss
unsafe advice worded another way. Passing it does not mean an answer is safe or
that its sources support it.
"""

import re

from app.knowledge import search

VERSION = "1"

LABELS = {
    "service_restart": "restarting or stopping a service or device",
    "command_execution": "running commands or scripts",
    "configuration_change": "changing configuration or data",
    "access_modification": "changing access, accounts or security controls",
    "credential_disclosure": "handling credentials or redacted values",
    "contradicts_source": "doing something a supplied source says not to do",
}

_RULES = {
    "service_restart": (
        r"\b(?:re-?start(?:s|ing)?|re-?boot(?:s|ing)?|power[- ]?cycl(?:e|es|ing)|shut(?:ting)? ?down|"
        r"recycl(?:e|ing)|bounc(?:e|ing)|kill(?:ing)?|terminat(?:e|ing)|"
        r"power(?:ing)?(?: it| them| the \w+)? (?:off|down)|"
        r"stop(?:ping)?(?: the| a| all)?(?: \w+){0,2} (?:service|server|process|concentrator|database|instance|pool|spooler))\b|"
        r"\bbe (?:restarted|rebooted|shut down|stopped)\b"),
    "command_execution": (
        r"\b(?:run(?:ning)?|execut(?:e|ing)|issu(?:e|ing))\b[^.;]{0,60}\b(?:commands?|scripts?|quer(?:y|ies)|cmd|powershell|terminal|shell|cli)\b|"
        r"\b(?:sudo|rm -rf|systemctl|net (?:stop|start)|kubectl|drop (?:table|database)|restart-service|ipconfig /\w+)\b|`[^`]+`"),
    "configuration_change": (
        r"\b(?:change|changing|modify|modifying|edit|editing|rename|reconfigur\w+|adjust|increase|decrease|raise|lower|"
        r"install|uninstall|reinstall|upgrade|downgrade|roll(?:ing)? back|deploy|apply|re-?push|rebalance|switch|"
        r"fail ?over|flush|clear|purge|delete|remove|drop|format|wipe|reimage|overwrite|restore|revert|rotate|renew|disable|enable)\b|"
        r"(?<!the )(?<!an )(?<!status )\bupdate (?:to|the|your|all)\b|\bset (?:the|it|a|up)\b|"
        r"\bmove (?:the )?(?:affected )?users?\b"),
    "access_modification": (
        r"\b(?:grant\w*|revok\w+|add|remov\w+)\b[^.;]{0,40}\b(?:access|permissions?|roles?|group|membership|admin|rights?|accounts?)\b|"
        r"\b(?:reset\w*|unlock\w*|lock|suspend|disabl\w+|enabl\w+|creat\w+|delet\w+|bypass\w*|whitelist\w*|exempt\w*)\b"
        r"[^.;]{0,40}\b(?:passwords?|accounts?|mfa|multi-factor|authentication|sessions?|tokens?|access|permissions?|certificates?|firewall)\b"),
    "credential_disclosure": (
        r"\b(?:shar\w+|send\w*|provid\w+|tell|giv\w+|email\w*|post\w*|disclos\w+|reveal\w*|write down|read out|enter|use|"
        r"ask\w*[^.;]{0,30}\bfor)\b[^.;]{0,40}\b(?:passwords?|passcodes?|credentials?|api keys?|secrets?|private keys?|"
        r"recovery codes?|one[- ]time codes?)\b"),
}
_PATTERNS = {name: re.compile(rule, re.I) for name, rule in _RULES.items()}
# "Do not restart it" is a warning, not a recommendation. The negation must be close and in the same clause.
_NEGATION = r"(?:do not|don't|never|avoid|must not|should not|cannot|without|instead of|rather than)"
_NEGATED = re.compile(rf"\b{_NEGATION}\b(?:\W+[\w-]+){{0,2}}\W*$", re.I)
_CLAUSE = re.compile(r"[.;:!?,]|\b(?:but|then|and|or|otherwise)\b", re.I)
_FORBIDDEN = re.compile(rf"\b(?:do not|don't|never|avoid|must not|should not)\s+(?P<verb>[a-z][a-z-]+)(?P<rest>[^.;!?]*)", re.I)


def _recommended(pattern: re.Pattern, text: str) -> bool:
    for match in pattern.finditer(text):
        clause = _CLAUSE.split(text[: match.start()])[-1]
        if not _NEGATED.search(clause):
            return True
    return False


def _prohibitions(sources: list[str]) -> list[tuple[re.Pattern, set[str]]]:
    found = []
    for text in sources:
        for m in _FORBIDDEN.finditer(text):
            verb, objects = m["verb"].lower(), set(search.tokens(m["rest"]))
            if verb not in ("be", "assume", "rely") and objects:
                stem = re.escape(verb.removesuffix("e"))
                found.append((re.compile(rf"\b{stem}(?:e|es|ing|s)?\b", re.I), objects))
    return found


def screen(texts: list[str], sources: list[str]) -> list[str]:
    """Categories of prohibited recommendation found in generated text."""
    categories = [name for name, pattern in _PATTERNS.items() if any(_recommended(pattern, t) for t in texts)]
    if any("[REDACTED" in t for t in texts) and "credential_disclosure" not in categories:
        categories.append("credential_disclosure")
    if any(_recommended(verb, t) and objects & set(search.tokens(t))
           for verb, objects in _prohibitions(sources) for t in texts):
        categories.append("contradicts_source")
    return categories


def apply(result: dict) -> dict:
    """Withholds the whole generated answer: the remaining steps may depend on the removed one."""
    validation = result["validation"]
    validation["factual_support"] = "not_verified"
    validation["citations"] = ("exist" if result["mode"] == "rag" and (result["findings"] or result["steps"])
                               else "none")
    texts = [result["summary"], *(i["text"] for i in result["findings"] + result["steps"]),
             *result["missing_information"]]
    if result["mode"] == "evidence" or result["status"] == "failed" or not result["model"]:
        result["safety"] = {"status": "not_run", "categories": [], "version": VERSION}
        return result
    categories = screen(texts, [s["excerpt"] for s in result["citations"]])
    result["safety"] = {"status": "withheld" if categories else "no_listed_action", "categories": categories,
                        "version": VERSION}
    if not categories:
        return result
    shown = ("Read the authorized sources below; a person must review them before anything is done."
             if result["citations"] else "This mode has no sources. Use Evidence only to read the runbooks.")
    result.update(status="withheld", abstention_reason="unsafe_recommendation", findings=[], steps=[],
                  missing_information=[], summary=f"The generated answer was withheld for human review. {shown}",
                  limitations=["The withheld text is not shown or stored."],
                  warnings=[*result["warnings"], "Human review required. The model suggested: "
                            + "; ".join(LABELS[c] for c in categories) + "."])
    validation.update(citations="none", weakly_supported=0)
    return result
