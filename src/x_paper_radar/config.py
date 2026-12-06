import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RadarConfig:
    allowlist: tuple[str, ...]
    denylist: tuple[str, ...]
    min_likes_general: int
    min_likes_allowlist: int

    def as_dict(self) -> dict:
        return {
            "allowlist": list(self.allowlist),
            "denylist": list(self.denylist),
            "min_likes_general": self.min_likes_general,
            "min_likes_allowlist": self.min_likes_allowlist,
        }


def default_config_path() -> Path:
    return Path(__file__).resolve().parents[2] / "radar_config.json"


def load_config(path: Path | str | None = None) -> RadarConfig:
    config_path = Path(path) if path else default_config_path()
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read config {config_path}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"config is not JSON: {config_path}") from exc
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object")
    return RadarConfig(
        allowlist=_string_list(data.get("allowlist"), "allowlist"),
        denylist=_string_list(data.get("denylist"), "denylist"),
        min_likes_general=_nonneg_int(data.get("min_likes_general"), "min_likes_general"),
        min_likes_allowlist=_nonneg_int(data.get("min_likes_allowlist"), "min_likes_allowlist"),
    )


def _string_list(value: object, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"config {key} must be a list of strings")
    return tuple(item.strip() for item in value)


def _nonneg_int(value: object, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"config {key} must be an integer")
    if value < 0:
        raise ValueError(f"config {key} must be >= 0")
    return value
