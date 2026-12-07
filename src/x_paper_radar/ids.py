import math
import re
from decimal import Decimal

ARXIV_ID_RE = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")
# Pre-2007 ids such as hep-th/9901001 or math.GT/0309136v2. Recognised only
# so find can say "unsupported" instead of "no arXiv id"; nothing reads them.
OLD_ARXIV_ID_RE = re.compile(r"^[a-z]+(?:-[a-z]+)*(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?$")


def is_valid_arxiv_id(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return ARXIV_ID_RE.fullmatch(value.strip()) is not None


def is_old_style_arxiv_id(value: object) -> bool:
    return isinstance(value, str) and OLD_ARXIV_ID_RE.fullmatch(value.strip()) is not None


def canonical_arxiv_id(value: str) -> str:
    return value.strip()


def base_arxiv_id(value: str) -> str:
    return re.sub(r"v\d+$", "", canonical_arxiv_id(value))


# Digits grouped in threes ("1,234,567") or plain, an optional fraction, an
# optional K/M/B. ASCII digits only.
_COUNT = re.compile(r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)([kmb]?)", re.IGNORECASE | re.ASCII)
_COUNT_SCALE = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
# No like count has more than 12 digits; longer is a mistake or an attack.
MAX_COUNT = 10**12
_MAX_COUNT_TEXT = 24


def parse_count(value: object) -> int | None:
    """A like or repost count as X shows it: 410, "1,234", "1.2K", "3M".

    None for negative, non-finite, over-long, mis-grouped or unreadable values,
    and for a K/M fraction that is not a whole number ("2.5555K"). find and
    xcheck both read counts through this function.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if 0 <= value <= MAX_COUNT else None
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and 0 <= value <= MAX_COUNT else None
    if not isinstance(value, str) or len(value.strip()) > _MAX_COUNT_TEXT:
        return None
    match = _COUNT.fullmatch(value.strip())
    if match is None:
        return None
    exact = Decimal(match.group(1).replace(",", "")) * _COUNT_SCALE[match.group(2).casefold()]
    if exact != exact.to_integral_value() or exact > MAX_COUNT:
        return None
    return int(exact)


def as_int(value: object) -> int:
    count = parse_count(value)
    return 0 if count is None else count
