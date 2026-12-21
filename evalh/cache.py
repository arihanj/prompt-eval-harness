"""On-disk response cache: one JSON file per call, named by sha256(model + filled-in prompt + call settings).

Live runs read and write `.cache/`. Demo mode reads `demo_cache/` (recorded once from a live
run by scripts/record_demo.py) and never calls the API.
"""
import hashlib
import json
import os
import threading
from pathlib import Path

CACHE_DIR = Path(".cache")
DEMO_DIR = Path("demo_cache")


def cache_key(model: str, prompt: str, input: str = "") -> str:
    return hashlib.sha256("\x1f".join((model, prompt, input)).encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def get(self, key: str) -> dict | None:
        try:
            return json.loads((self.folder / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):  # missing, locked mid-replace (Windows) or half-written: a miss
            return None

    def put(self, key: str, record: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / f"{key}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.replace(tmp, self.folder / f"{key}.json")  # atomic: a crash never leaves a broken entry
        except PermissionError:  # Windows: another thread is replacing the same key right now; its copy wins
            tmp.unlink(missing_ok=True)
