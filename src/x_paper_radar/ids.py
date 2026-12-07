import math
import re

ARXIV_ID_RE = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")


def is_valid_arxiv_id(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return ARXIV_ID_RE.fullmatch(value.strip()) is not None


def canonical_arxiv_id(value: str) -> str:
    return value.strip()


def base_arxiv_id(value: str) -> str:
    return re.sub(r"v\d+$", "", canonical_arxiv_id(value))


_COUNT = re.compile(r"^(\d+(?:\.\d+)?)([kmb]?)$", re.IGNORECASE)
_COUNT_SCALE = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def parse_count(value: object) -> int | None:
    """A like or repost count as X shows it: 410, "1,234", "1.2K", "3M".

    None for negative, non-finite or unreadable values. find and xcheck both
    read counts through this function.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value >= 0 else None
    if not isinstance(value, str):
        return None
    match = _COUNT.match(value.strip().replace(",", ""))
    if match is None:
        return None
    return int(float(match.group(1)) * _COUNT_SCALE[match.group(2).casefold()])


def as_int(value: object) -> int:
    count = parse_count(value)
    return 0 if count is None else count
