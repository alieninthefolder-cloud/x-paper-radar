"""Compare saved X rows with the live post, read without login.

Readers, tried in order:
- api.fxtwitter.com/status/<id>: full text, likes, handle, date.
- cdn.syndication.twimg.com/tweet-result?id=<id>&token=x: X's embed CDN.
  The endpoint returns {} without a token parameter and accepts any value,
  so `x` is a placeholder, not a credential. Long posts come back cut at
  about 276 characters, so a quote missing from that text is "unknown".
"""

import email.utils
import hashlib
import html
import http.client
import json
import os
import re
import sys
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from x_paper_radar.fetch_cmd import Fetcher
from x_paper_radar.ids import canonical_arxiv_id, is_valid_arxiv_id, parse_count
from x_paper_radar.normalize import QUOTE_MATCH_THRESHOLD, best_fuzzy_ratio, normalize_text
from x_paper_radar.paths import paper_dir, read_json, runs_dir, stored_candidates, write_json

# Likes only grow, apart from unlikes and deleted accounts. Grok also
# reports "1.2K" style counts, and rounding to one decimal of K can overstate
# a count by up to 4.3% (1150 shown as 1.2K). So a claimed count passes when
# the live count is at least the claim minus 5% (and minus at least 2 for
# small counts). There is no upper bound, because growth after find is normal
# and an undercount never lets a weak post through the like floor.
LIKES_DROP_FRACTION = 0.05
LIKES_DROP_MIN = 2
# Dates: a claim with a zone (ISO offset, Z, RFC 2822 GMT/+0900) must name the
# post's exact UTC day. A claim without a zone may be a local date, so it
# passes within one day of the post's UTC day.
DATE_SLACK_DAYS = 1
# The trace prompt does not fix a date format, so also read written dates.
DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# A comma between digits followed by exactly three digits is a thousands
# separator: "1,000" and "1000" compare equal, "1,7" stays as written.
THOUSANDS_COMMA = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
# X shows every link as a t.co short link, so only those are left out of the
# quote comparison. Any other URL in a quote must be in the post.
LINK = re.compile(r"(?:https?://)?\bt\.co/\S+", re.IGNORECASE)
# A number as one token, with its sign: "-1.7", "100", "11.7". A sign after a
# digit or letter is a range or a hyphen, not part of the number.
NUMBER_TOKEN = re.compile(r"(?:(?<![\w.])[-+])?\d+(?:\.\d+)*")

STATUS_URL = re.compile(
    r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/(\d+)(?=$|[/?#])",
    re.IGNORECASE,
)

X_HANDLE = re.compile(r"^@?[A-Za-z0-9_]{1,15}$")

Getter = Callable[[str], tuple[int, str]]


@dataclass(frozen=True)
class XPost:
    handle: str
    day: date
    likes: int
    text: str
    text_complete: bool
    source: str
    status_id: str = ""


def status_parts(url: object) -> tuple[str, str] | None:
    """(handle, status id); handle is "" for x.com/i/status/ID links."""
    match = STATUS_URL.match(str(url or "").strip())
    if match is None:
        return None
    handle = "" if match.group(1).casefold() == "i" else match.group(1)
    return handle, match.group(2)


def fxtwitter_url(status_id: str) -> str:
    return f"https://api.fxtwitter.com/status/{status_id}"


def syndication_url(status_id: str) -> str:
    return f"https://cdn.syndication.twimg.com/tweet-result?id={status_id}&lang=en&token=x"


def parse_fxtwitter(data: object) -> XPost | None:
    tweet = data.get("tweet") if isinstance(data, dict) else None
    if not isinstance(tweet, dict):
        return None
    author = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    stamp = tweet.get("created_timestamp")
    if not isinstance(stamp, int) or not isinstance(tweet.get("likes"), int):
        return None
    return XPost(
        handle=str(author.get("screen_name") or ""),
        day=datetime.fromtimestamp(stamp, timezone.utc).date(),
        likes=tweet["likes"],
        text=str(tweet.get("text") or ""),
        text_complete=True,
        source="fxtwitter",
        status_id=str(tweet.get("id") or ""),
    )


def parse_syndication(data: object) -> XPost | None:
    if not isinstance(data, dict) or not isinstance(data.get("favorite_count"), int):
        return None
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    try:
        day = datetime.fromisoformat(str(data.get("created_at")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return XPost(
        handle=str(user.get("screen_name") or ""),
        day=day.astimezone(timezone.utc).date(),
        likes=data["favorite_count"],
        text=html.unescape(str(data.get("text") or "")),
        text_complete="note_tweet" not in data,
        source="syndication",
        status_id=str(data.get("id_str") or ""),
    )


READERS = ((fxtwitter_url, parse_fxtwitter), (syndication_url, parse_syndication))


def read_post(status_id: str, get: Getter) -> tuple[XPost | None, str]:
    reasons: list[str] = []
    for url_of, parse in READERS:
        url = url_of(status_id)
        try:
            status, body = get(url)
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            reasons.append(f"{url}: {exc}")
            continue
        try:
            post = parse(json.loads(body)) if status == 200 else None
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError) as exc:
            # A malformed reply fails this reader only; JSONDecodeError is a ValueError.
            reasons.append(f"{url}: unreadable reply ({type(exc).__name__}: {exc})")
            continue
        if post is not None and not post.status_id:
            reasons.append(f"{url}: reply has no post id")
            continue
        if post is not None and post.status_id != status_id:
            reasons.append(f"{url}: reply is for post {post.status_id}, not {status_id}")
            continue
        if post is not None:
            return post, ""
        reasons.append(f"{url}: HTTP {status}, no post in the body")
    return None, "; ".join(reasons)


def compare(claim: dict, post: XPost | None, read_error: str = "") -> dict:
    """claim: {handles: [str], date: str, likes: int|None, quote: str}."""
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if post is None:
        return {"status": "unavailable", "reason": read_error, "source": "", "checked_at": checked_at, "fields": {}}
    fields = {
        "handle": _handle_field(claim.get("handles") or [], post.handle),
        "date": _date_field(claim.get("date"), post.day),
        "likes": _likes_field(claim.get("likes"), post.likes),
        "quote": _quote_field(claim.get("quote"), post),
    }
    results = [field["ok"] for field in fields.values()]
    if False in results:
        status = "fail"
        reason = "mismatch: " + ", ".join(name for name, field in fields.items() if field["ok"] is False)
    elif fields["quote"]["ok"] is None:
        status = "unavailable"
        reason = "quote not in the truncated text this reader returned"
    elif None in results:
        status = "unavailable"
        reason = "nothing to compare: " + ", ".join(name for name, field in fields.items() if field["ok"] is None)
    elif fields["quote"]["ok"] == "near":
        # Close but not exact: a reordered or edited quote. Not verified.
        status = "near"
        reason = f"quote is not an exact substring (ratio {fields['quote']['ratio']})"
    else:
        status = "pass"
        reason = ""
    return {"status": status, "reason": reason, "source": post.source, "checked_at": checked_at, "fields": fields}


def _handle_field(claimed: list, actual: str) -> dict:
    # Only real names count: None, "" and non-strings are left out, so a
    # missing value never turns into the name "None".
    names = sorted({name.strip().lstrip("@") for name in claimed if isinstance(name, str) and name.strip().lstrip("@")})
    if not names:
        return {"claimed": [], "actual": actual, "ok": None}
    ok = all(name.casefold() == actual.casefold() for name in names)
    return {"claimed": names, "actual": actual, "ok": ok}


def _date_field(claimed: object, actual: date) -> dict:
    text = str(claimed or "").strip()
    if not text:
        return {"claimed": "", "actual": actual.isoformat(), "ok": "n/a"}
    parsed = parse_claimed_date(text)
    if parsed is None:
        return {"claimed": text, "claimed_day": None, "actual": actual.isoformat(), "ok": False}
    day, zoned = parsed
    slack = 0 if zoned else DATE_SLACK_DAYS
    ok = abs((day - actual).days) <= slack
    return {"claimed": text, "claimed_day": day.isoformat(), "zoned": zoned, "actual": actual.isoformat(), "ok": ok}


# RFC 2822 date-time with a known zone. "-0000" (unknown zone) and zone names
# outside this list do not match, so the date fails instead of passing as local.
RFC_2822 = re.compile(
    r"(?:[A-Za-z]{3}, )?\d{1,2} [A-Za-z]{3} \d{4} \d{2}:\d{2}(?::\d{2})? "
    r"(?:[+-](?!0000$)\d{4}|UTC|UT|GMT|[ECMP][SD]T)",
    re.ASCII,
)


def parse_claimed_date(text: str) -> tuple[date, bool] | None:
    """(day, zoned): the UTC day when the string carries a zone, else its own day.

    The whole string must parse: ISO 8601, RFC 2822 with a known zone (the X
    API's "Fri, 04 Dec 2026 19:21:03 GMT"), or a written date such as
    "Dec 5, 2026". Trailing text, unknown zones and out-of-range conversions
    return None.
    """
    try:
        return _day_and_zone(datetime.fromisoformat(text))
    except ValueError:
        pass
    except OverflowError:
        return None
    if RFC_2822.fullmatch(text):
        try:
            return _day_and_zone(email.utils.parsedate_to_datetime(text))
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date(), False
        except ValueError:
            continue
    return None


def _day_and_zone(moment: datetime) -> tuple[date, bool]:
    if moment.tzinfo is None:
        return moment.date(), False
    return moment.astimezone(timezone.utc).date(), True


def _likes_field(claimed: object, actual: int) -> dict:
    if claimed is None or claimed == "":
        return {"claimed": None, "actual": actual, "ok": "n/a"}
    count = parse_count(claimed)
    if count is None:
        return {"claimed": claimed, "actual": actual, "ok": None}
    floor = min(count * (1 - LIKES_DROP_FRACTION), count - LIKES_DROP_MIN)
    return {"claimed": count, "actual": actual, "floor": floor, "ok": actual >= floor}


def comparable_text(value: str) -> str:
    """Normalized text for quote comparison: no links, no thousands commas."""
    text = LINK.sub(" ", value)
    text = normalize_text(text)
    return THOUSANDS_COMMA.sub("", text)


def _cuts_a_number(text: str, start: int, end: int) -> bool:
    """True when text[start:end] begins or ends inside a number token."""
    for token in NUMBER_TOKEN.finditer(text):
        if token.start() >= end:
            break
        if token.end() > start and (start > token.start() or end < token.end()):
            return True
    return False


def _exact_quote(quote: str, text: str) -> str:
    """"exact" for a clean occurrence, "boundary" when every one cuts a number, else ""."""
    found = False
    start = text.find(quote)
    while start != -1:
        found = True
        if not _cuts_a_number(text, start, start + len(quote)):
            return "exact"
        start = text.find(quote, start + 1)
    return "boundary" if found else ""


def _quote_field(claimed: object, post: XPost) -> dict:
    quote = comparable_text(str(claimed or ""))
    if not quote:
        return {"ratio": 0.0, "match": "none", "ok": False}
    text = comparable_text(post.text)
    exact = _exact_quote(quote, text)
    if exact == "exact":
        return {"ratio": 1.0, "match": "exact", "ok": True}
    if exact == "boundary":
        # Same characters, but "10" out of "100%" or "1.7" out of "-1.7".
        return {"ratio": 1.0, "match": "boundary", "ok": "near"}
    ratio = round(best_fuzzy_ratio(quote, text), 4)
    # Fuzzy matching forgives "1.7" -> "1.8", so a close match with a number
    # missing from the post is a failure, not "near".
    numbers_present = set(NUMBER.findall(quote)) <= set(NUMBER.findall(text))
    if ratio >= QUOTE_MATCH_THRESHOLD and numbers_present:
        return {"ratio": ratio, "match": "near", "ok": "near"}
    return {"ratio": ratio, "match": "none", "ok": False if post.text_complete else None}


def candidate_claim(item: dict) -> dict:
    parts = status_parts(item.get("post_url"))
    handles = [item.get("author_handle"), parts[0] if parts else ""]
    return {
        "handles": handles,
        "date": item.get("posted_at"),
        "likes": item.get("likes"),
        "quote": item.get("post_claim"),
    }


def trace_claim(row: dict) -> dict:
    parts = status_parts(row.get("url"))
    source = str(row.get("source") or "").strip()
    # Only "@name" names an account. A source without "@" is a display name.
    handle = source if source.startswith("@") and X_HANDLE.match(source) else ""
    return {"handles": [parts[0] if parts else "", handle], "date": row.get("date"), "likes": None, "quote": row.get("phrase"), "source": source}


def claim_fingerprint(url: object, claim: dict) -> str:
    """sha256 of what xcheck compared: url, source, handles, date and quote."""
    handles = sorted({name.strip().lstrip("@").casefold() for name in claim.get("handles") or [] if isinstance(name, str) and name.strip().lstrip("@")})
    payload = {
        "url": str(url or "").strip(),
        "source": str(claim.get("source") or "").strip(),
        "handles": handles,
        "date": str(claim.get("date") or "").strip(),
        "quote": str(claim.get("quote") or ""),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def trace_row_verified(row: dict) -> bool:
    """A trace row is verified only while it still matches the claim xcheck passed."""
    result = row.get("xcheck")
    if not isinstance(result, dict) or result.get("status") != "pass":
        return False
    return result.get("fingerprint") == claim_fingerprint(row.get("url"), trace_claim(row))


def check_rows(rows: list[dict], url_key: str, to_claim: Callable[[dict], dict], get: Getter) -> list[dict]:
    """Attach `xcheck` to each row with an x.com status URL; return those rows."""
    checked: list[dict] = []
    for row in rows:
        parts = status_parts(row.get(url_key)) if isinstance(row, dict) else None
        if parts is None:
            continue
        post, error = read_post(parts[1], get)
        claim = to_claim(row)
        row["xcheck"] = compare(claim, post, error)
        row["xcheck"]["fingerprint"] = claim_fingerprint(row.get(url_key), claim)
        checked.append(row)
    return checked


def default_getter() -> Getter:
    fixtures = os.environ.get("RADAR_X_FIXTURES")
    if not fixtures:
        return Fetcher().get

    def from_fixtures(url: str) -> tuple[int, str]:
        status_id = re.search(r"(?:status/|id=)(\d+)", url).group(1)
        name = ("fxtwitter" if "fxtwitter" in url else "syndication") + f"_{status_id}.json"
        path = Path(fixtures) / name
        return (200, path.read_text(encoding="utf-8")) if path.is_file() else (404, "")

    return from_fixtures


def run_xcheck(arxiv_id: str | None, candidates: str | None, get: Getter | None = None) -> int:
    if (arxiv_id is None) == (candidates is None):
        print("xcheck needs an arxiv id or --candidates, not both", file=sys.stderr)
        return 1
    get = get or default_getter()
    if candidates is not None:
        path = Path(candidates) if candidates else runs_dir() / "candidates.json"
        if not path.is_file():
            print(f"missing {path}", file=sys.stderr)
            return 1
        document = read_json(path)
        # Update the list draft reads in place; never add a key.
        checked = check_rows(stored_candidates(document), "post_url", candidate_claim, get)
    else:
        if not is_valid_arxiv_id(arxiv_id):
            print(f"invalid arxiv id: {arxiv_id!r}", file=sys.stderr)
            return 1
        path = paper_dir(canonical_arxiv_id(arxiv_id)) / "trace.json"
        if not path.is_file():
            print(f"missing {path}", file=sys.stderr)
            return 1
        document = read_json(path)
        spread = document.get("spread") if isinstance(document.get("spread"), list) else []
        checked = check_rows(spread, "url", trace_claim, get)
        for row in checked:
            row["verified"] = trace_row_verified(row)
    write_json(path, document)
    _print_table(checked)
    print(path)
    return 1 if any(row["xcheck"]["status"] == "fail" for row in checked) else 0


def _print_table(rows: list[dict]) -> None:
    print("status       source       handle  date  likes  quote  url / reason")
    if not rows:
        print("(no x.com status rows)")
    for row in rows:
        result = row["xcheck"]
        fields = result["fields"]
        marks = [_mark(fields.get(name, {}).get("ok", "-")) for name in ("handle", "date", "likes", "quote")]
        url = row.get("post_url") or row.get("url")
        tail = f"{url} {result['reason']}".strip()
        print(f"{result['status']:<12} {result['source'] or '-':<12} {marks[0]:<7} {marks[1]:<5} {marks[2]:<6} {marks[3]:<6} {tail}")


def _mark(ok: object) -> str:
    if ok is True:
        return "ok"
    if ok is False:
        return "FAIL"
    return "?" if ok is None else str(ok)
