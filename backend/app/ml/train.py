"""Train the TF-IDF model: python -m app.ml.train"""

from app.config import get_settings
from app.ml import model


def main() -> None:
    pipeline, meta = model.train()
    path = model.save(pipeline, meta, get_settings().model_dir)
    print(f"Saved {path} (version {meta['version']}, {meta['training_texts']} training texts, "
          f"C={meta['C']}, abstains below {meta['abstention_threshold']})")


if __name__ == "__main__":
    main()
