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


def as_int(value: object) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, float):
        return max(0, int(value))
    if isinstance(value, str):
        try:
            return max(0, int(value.strip()))
        except ValueError:
            return 0
    return 0
