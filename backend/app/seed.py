"""Load synthetic data: python -m app.seed [--reset] [--write-manifest]"""

import argparse
import json

from sqlalchemy import Engine, delete, func, insert, select, text

from app.config import REPO_ROOT, get_settings
from app.db import make_engine
from app.generator import AS_OF, DEFAULT_SEED, GENERATOR_VERSION, generate, manifest
from app.models import Base, DatasetInfo, Incident, UserTeam

# A reload replaces only these. Users, sessions and audit records are preserved.
DATASET_TABLES = (
    "offices", "teams", "employees", "engineers", "categories", "services", "service_dependencies",
    "scenario_families", "sla_policies", "incidents", "incident_events", "dataset_info",
)

MANIFEST_PATH = REPO_ROOT / "data" / "manifest.json"


def load(engine: Engine, dataset: dict, seed: int, reset: bool = False) -> bool:
    """Insert the dataset. Returns False if data already exists and reset is not set."""
    tables = [t for t in Base.metadata.sorted_tables if t.name in DATASET_TABLES]
    with engine.begin() as connection:
        if connection.scalar(select(func.count()).select_from(Incident)):
            if not reset:
                return False
        memberships = []
        if reset:
            # Team scopes point at dataset teams: set them aside and restore them afterwards.
            memberships = [dict(row._mapping) for row in connection.execute(select(UserTeam.__table__))]
            connection.execute(delete(UserTeam))
            connection.execute(Incident.__table__.update().values(duplicate_of_id=None))
            for table in reversed(tables):
                connection.execute(delete(table))
        for table in tables:
            rows = dataset.get(table.name)
            if rows:
                connection.execute(insert(table), rows)
        team_ids = {team["id"] for team in dataset["teams"]}
        if kept := [m for m in memberships if m["team_id"] in team_ids]:
            connection.execute(insert(UserTeam), kept)
        info = manifest(dataset, seed)
        connection.execute(
            insert(DatasetInfo),
            {
                "id": 1, "seed": seed, "generator_version": GENERATOR_VERSION, "as_of": AS_OF,
                "incident_count": len(dataset["incidents"]), "checksum": info["checksum_sha256"],
            },
        )
        if engine.dialect.name == "postgresql":  # explicit ids do not advance sequences
            for table in tables:
                if "id" in table.c and table.name != "dataset_info":
                    connection.execute(
                        text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                             f"(SELECT max(id) FROM {table.name}))")
                    )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Load NovaTech synthetic data")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--reset", action="store_true", help="delete existing rows first")
    parser.add_argument("--write-manifest", action="store_true")
    args = parser.parse_args()

    dataset = generate(args.seed)
    if args.write_manifest:
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(manifest(dataset, args.seed), indent=2) + "\n", encoding="utf-8")
    loaded = load(make_engine(get_settings().database_url), dataset, args.seed, args.reset)
    print(f"Loaded {len(dataset['incidents'])} incidents." if loaded
          else "Data already present; use --reset to reload.")


if __name__ == "__main__":
    main()
