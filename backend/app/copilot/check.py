"""Real integration check: python -m app.copilot.check

Runs development questions, separate from the frozen suite, through the pipeline
with the installed models. Used to choose evidence thresholds and try the prompt.
"""

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import permissions
from app.authz import Principal
from app.config import get_settings
from app.copilot import pipeline
from app.db import make_engine
from app.knowledge.repository import SqlRepository
from app.models import Role

QUESTIONS = [
    "Office Wi-Fi is weak and keeps dropping in one area. What should I check?",
    "A partner file did not arrive overnight. How do I investigate?",
    "Users are stuck in a sign-in redirect loop. What now?",
    "How do I claim travel expenses?",
    "Best football team this season?",
]


def main() -> None:
    settings = get_settings()
    with sessionmaker(make_engine(settings.database_url))() as db:
        role = db.scalar(select(Role).where(Role.key == "incident_manager"))
        principal = Principal(user=SimpleNamespace(id=0), session_id="", role=role.key,
                              permissions=frozenset(p.key for p in role.permissions), team_ids=frozenset())
        assert principal.can(permissions.COPILOT)
        for question in QUESTIONS:
            r = pipeline.run(SqlRepository(db, principal), settings, question, mode="rag", method="hybrid")
            print(f"\n{question}\n  {r['status']} {r['abstention_reason'] or ''} retrieval {r['retrieval_ms']} ms, "
                  f"generation {r['generation_ms']} ms, {r['usage']}")
            print("  evidence:", [(i["id"], i["similarity"], i["included"]) for i in r["inspector"][:4]])
            print("  summary:", r["summary"])
            for item in r["findings"] + r["steps"]:
                print("   -", item["citations"], "(weak)" if item.get("weak_support") else "", item["text"])


if __name__ == "__main__":
    main()
