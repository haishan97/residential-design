from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path


DATA_PATH = Path(__file__).with_name("data") / "design_knowledge.json"


@lru_cache
def load_knowledge_entries() -> list[dict[str, object]]:
    payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return payload["entries"]


def knowledge_entry(identifier: str) -> dict[str, object]:
    for entry in load_knowledge_entries():
        if entry["id"] == identifier:
            return entry
    raise KeyError(identifier)


def knowledge_value(identifier: str, key: str, default=None):
    return knowledge_entry(identifier).get("values", {}).get(key, default)


def search_knowledge(query: str, *, limit: int = 8) -> list[dict[str, object]]:
    tokens = {
        token.casefold()
        for token in re.findall(r"[A-Za-z0-9_.-]+|[\u4e00-\u9fff]{1,4}", query)
        if token.strip()
    }
    scored: list[tuple[int, dict[str, object]]] = []
    for entry in load_knowledge_entries():
        haystack = " ".join(
            [
                str(entry.get("id", "")),
                str(entry.get("title", "")),
                " ".join(str(tag) for tag in entry.get("tags", [])),
                str(entry.get("guidance", "")),
            ]
        ).casefold()
        score = sum(3 if token in str(entry.get("title", "")).casefold() else 1 for token in tokens if token in haystack)
        if score:
            scored.append((score, entry))
    return [entry for _, entry in sorted(scored, key=lambda item: (-item[0], str(item[1]["id"])))[:limit]]
