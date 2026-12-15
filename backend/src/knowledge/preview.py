"""Store the extracted pages for the corresponding knowledge index."""

import json
from dataclasses import asdict
from pathlib import Path

from src.config import Config
from src.knowledge.scraper import ScrapedPage


def _path(index: str) -> Path:
    return Config.data_path / "crawl-previews" / f"{index}.json"


def save_preview(index: str, pages: list[ScrapedPage]) -> None:
    path = _path(index)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(page) for page in pages], ensure_ascii=False), encoding="utf-8")


def read_preview(index: str) -> list[dict]:
    return json.loads(_path(index).read_text(encoding="utf-8"))


def remove_preview(index: str) -> None:
    _path(index).unlink(missing_ok=True)
