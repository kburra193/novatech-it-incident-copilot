"""Real check against the local Ollama model: python -m app.ml.check_llm [--cases N]

Uses validation-split texts only, never the test split or the frozen suite, so it
is safe to use while developing the prompt. Calls are sequential.
"""

import argparse

from app.config import get_settings
from app.ml import data, engine, llm


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the local model on validation cases")
    parser.add_argument("--cases", type=int, default=6)
    args = parser.parse_args()
    settings = get_settings()
    version = llm.model_version(settings)
    if version is None:
        raise SystemExit(f"Ollama or the model {settings.llm_model} is not available.")
    validation = data.samples()["validation"]
    picked = validation.groupby("label").head(max(1, args.cases // len(data.CATEGORY_KEYS))).head(args.cases)
    print(f"Model {settings.llm_model} {version}, prompt {llm.PROMPT_VERSION}")
    for masked in (False, True):
        for row in picked.itertuples():
            text = data.mask_services(row.text) if masked else row.text
            r = engine.run("llm", text, settings=settings, llm_version=version)
            print(f"{'hidden ' if masked else 'written'} expected={row.label:12} got={str(r['category']):12} "
                  f"{r['outcome']:10} {r['latency_ms'] / 1000:6.1f}s tokens={r['usage']} {r['error'] or ''}", flush=True)


if __name__ == "__main__":
    main()
