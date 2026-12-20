"""On-disk response cache: one JSON file per call, named by sha256(model + prompt + input).

Live runs read and write `.cache/`. Demo mode reads `demo_cache/` (recorded once from a live
run by scripts/record_demo.py) and never calls the API.
"""
import hashlib
import json
from pathlib import Path

CACHE_DIR = Path(".cache")
DEMO_DIR = Path("demo_cache")


def cache_key(model: str, prompt: str, input: str = "") -> str:
    return hashlib.sha256("\x1f".join((model, prompt, input)).encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def get(self, key: str) -> dict | None:
        path = self.folder / f"{key}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def put(self, key: str, record: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{key}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
