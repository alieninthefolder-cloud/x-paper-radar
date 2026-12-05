import difflib
import re
import unicodedata
from dataclasses import dataclass

QUOTE_MATCH_THRESHOLD = 0.92

_LATEX_TOKENS = (
    ("\\leq", "≤"),
    ("\\geq", "≥"),
    ("\\times", "×"),
    ("\\approx", "≈"),
    ("\\cdot", "·"),
    ("\\pm", "±"),
    ("\\sim", "~"),
    ("\\le", "≤"),
    ("\\ge", "≥"),
    ("\\%", "%"),
    ("\\,", " "),
)
_LATEX_WRAPPER = re.compile(r"\\(?:mathrm|text)\{([^{}]*)\}")

_QUOTE_DASH = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u00ab": '"',
        "\u00bb": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\u202f": " ",
        "\u2009": " ",
    }
)


@dataclass(frozen=True)
class QuoteMatch:
    status: str
    reason: str
    ratio: float | None


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value)
    text = _map_latex(text)
    text = text.translate(_QUOTE_DASH)
    text = text.casefold()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _map_latex(text: str) -> str:
    previous = None
    while previous != text:
        previous = text
        text = _LATEX_WRAPPER.sub(r"\1", text)
    for token, replacement in _LATEX_TOKENS:
        text = text.replace(token, replacement)
    return text.replace("$", "")


def best_fuzzy_ratio(quote_norm: str, text_norm: str) -> float:
    if not quote_norm:
        return 0.0
    if quote_norm in text_norm:
        return 1.0
    quote_len = len(quote_norm)
    text_len = len(text_norm)
    if text_len == 0:
        return 0.0
    if quote_len >= text_len:
        return _ratio(quote_norm, text_norm)
    matcher = difflib.SequenceMatcher(None, quote_norm, "", autojunk=False)
    best = 0.0
    last = text_len - quote_len
    for start in range(last + 1):
        window = text_norm[start : start + quote_len]
        matcher.set_seq2(window)
        if matcher.real_quick_ratio() <= best:
            continue
        if matcher.quick_ratio() <= best:
            continue
        ratio = matcher.ratio()
        if ratio > best:
            best = ratio
            if best >= 1.0:
                break
    return best


def match_quote(quote: str, section_text: str) -> QuoteMatch:
    quote_norm = normalize_text(quote)
    if not quote_norm:
        return QuoteMatch(status="FAIL", reason="empty_quote", ratio=None)
    text_norm = normalize_text(section_text)
    if quote_norm in text_norm:
        return QuoteMatch(status="PASS", reason="exact", ratio=1.0)
    ratio = best_fuzzy_ratio(quote_norm, text_norm)
    if ratio >= QUOTE_MATCH_THRESHOLD:
        return QuoteMatch(status="PASS", reason="fuzzy", ratio=ratio)
    return QuoteMatch(status="FAIL", reason="below_threshold", ratio=ratio)


def _ratio(left: str, right: str) -> float:
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio()
