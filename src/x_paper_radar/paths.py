import json
import os
from datetime import date
from pathlib import Path

from x_paper_radar.ids import is_valid_arxiv_id


def project_root() -> Path:
    override = os.environ.get("RADAR_ROOT")
    if override:
        return Path(override)
    return Path.cwd()


def runs_dir(day: str | None = None) -> Path:
    folder = day or date.today().isoformat()
    return project_root() / "runs" / folder


def paper_dir(arxiv_id: str) -> Path:
    if not is_valid_arxiv_id(arxiv_id):
        raise ValueError(f"invalid arxiv id: {arxiv_id!r}")
    return project_root() / "papers" / arxiv_id.strip()


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def stored_candidates(document: dict) -> list:
    """The candidate list draft and xcheck read: "chosen", else "items"."""
    if "chosen" in document and isinstance(document.get("chosen"), list):
        return document["chosen"]
    items = document.get("items")
    if isinstance(items, list):
        return items
    return []
