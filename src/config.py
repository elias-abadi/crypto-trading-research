from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "db" / "runs.db"
CACHE_DIR = ROOT / "data" / "cache"
ARTIFACT_DIR = ROOT / "runs" / "artifacts"


def load_config() -> dict:
    with open(ROOT / "config" / "search_space.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)
