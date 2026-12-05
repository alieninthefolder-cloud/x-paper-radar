import re
from dataclasses import dataclass
from html.parser import HTMLParser

_SKIP_TAGS = {"script", "style", "noscript", "svg"}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK_TAGS = {"p", "li", "tr"}
_HEADING_NUM = re.compile(r"^((?:\d+|[A-Z])(?:\.\d+)*)(?:\s+|[.]\s+)(.+)$")


@dataclass(frozen=True)
class AbsMeta:
    title: str
    authors: list[str]
    date: str
    abstract: str


def parse_abs_html(html: str) -> AbsMeta:
    parser = _AbsHTMLParser()
    parser.feed(html)
    parser.close()
    abstract = re.sub(r"\s+", " ", "".join(parser.abstract_parts)).strip()
    abstract = re.sub(r"(?i)^abstract:\s*", "", abstract).strip()
    return AbsMeta(
        title=parser.title.strip(),
        authors=list(parser.authors),
        date=_normalize_date(parser.date),
        abstract=abstract,
    )


def parse_paper_html(html: str) -> list[dict]:
    parser = _PaperHTMLParser()
    parser.feed(html)
    parser.close()
    return parser.sections


def _normalize_date(value: str) -> str:
    text = value.strip().replace("/", "-")
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return text


def _classes(attrs: list[tuple[str, str | None]]) -> set[str]:
    found: set[str] = set()
    for key, value in attrs:
        if key == "class" and value:
            found.update(part.casefold() for part in value.split() if part)
    return found


def _attr(attrs: list[tuple[str, str | None]], name: str) -> str:
    for key, value in attrs:
        if key == name and value:
            return value
    return ""


def _clean_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _clean_number(value: str) -> str:
    return re.sub(r"\s+", "", value).strip(".")


def _split_heading(number: str, heading: str) -> tuple[str, str]:
    heading = _clean_space(heading).strip(" .")
    number = _clean_number(number)
    if number and heading.startswith(number):
        rest = heading[len(number) :].lstrip(" .")
        if rest:
            heading = rest
        return number, heading
    if number:
        return number, heading
    match = _HEADING_NUM.match(heading)
    if match:
        return match.group(1), match.group(2).strip()
    return "", heading


class _AbsHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.authors: list[str] = []
        self.date = ""
        self.abstract_parts: list[str] = []
        self._in_abstract = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            name = _attr(attrs, "name")
            content = _attr(attrs, "content").strip()
            if not content:
                return
            if name == "citation_title" and not self.title:
                self.title = content
            elif name == "citation_author":
                self.authors.append(content)
            elif name == "citation_date":
                self.date = content
            elif name == "citation_online_date" and not self.date:
                self.date = content
            return
        if tag == "blockquote" and "abstract" in _classes(attrs):
            self._in_abstract = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "blockquote" and self._in_abstract:
            self._in_abstract = False

    def handle_data(self, data: str) -> None:
        if self._in_abstract:
            self.abstract_parts.append(data)


class _PaperHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: list[dict] = []
        self._stack: list[dict] = []
        self._skip_count = 0
        self._article_depth = 0
        self._current: dict | None = None
        self._para: list[str] = []
        self._in_heading = False
        self._ignore_heading = False
        self._heading_chars: list[str] = []
        self._number_chars: list[str] = []
        self._numspan_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = _classes(attrs)
        skip = False
        if self._skip_count > 0 or tag in _SKIP_TAGS:
            skip = True
        alt = _attr(attrs, "alttext")
        is_math = tag == "math" or "ltx_math" in classes
        if is_math and alt and not skip:
            self._take_text(alt)
            skip = True
        frame = {
            "tag": tag,
            "skip": skip,
            "is_heading": False,
            "numspan": False,
        }
        if skip:
            self._skip_count += 1
        if tag == "article":
            self._article_depth += 1
        self._stack.append(frame)
        if skip or self._article_depth == 0:
            return
        if tag == "br":
            self._para.append(" ")
            return
        if tag in _BLOCK_TAGS:
            self._flush_para()
        if tag in _HEADING_TAGS:
            self._flush_para()
            self._in_heading = True
            self._ignore_heading = "ltx_title_document" in classes
            self._heading_chars = []
            self._number_chars = []
            frame["is_heading"] = True
            return
        if self._in_heading and "ltx_tag" in classes:
            frame["numspan"] = True
            self._numspan_depth += 1

    def handle_endtag(self, tag: str) -> None:
        index = None
        for position in range(len(self._stack) - 1, -1, -1):
            if self._stack[position]["tag"] == tag:
                index = position
                break
        if index is None:
            return
        while len(self._stack) > index:
            frame = self._stack.pop()
            self._close_frame(frame)

    def handle_data(self, data: str) -> None:
        self._take_text(data)

    def close(self) -> None:
        super().close()
        self._flush_para()
        self._finish_section()

    def _close_frame(self, frame: dict) -> None:
        if frame["skip"] and self._skip_count > 0:
            self._skip_count -= 1
        if frame["numspan"] and self._numspan_depth > 0:
            self._numspan_depth -= 1
        if frame["tag"] == "article" and self._article_depth > 0:
            self._article_depth -= 1
        if frame["skip"]:
            return
        if frame["is_heading"]:
            self._close_heading()
            return
        if frame["tag"] in _BLOCK_TAGS and self._article_depth > 0:
            self._flush_para()

    def _take_text(self, data: str) -> None:
        if not data or self._skip_count > 0 or self._article_depth == 0:
            return
        if self._in_heading:
            if self._ignore_heading:
                return
            if self._numspan_depth > 0:
                self._number_chars.append(data)
            else:
                self._heading_chars.append(data)
            return
        if self._current is not None:
            self._para.append(data)

    def _close_heading(self) -> None:
        number, heading = _split_heading(
            "".join(self._number_chars),
            "".join(self._heading_chars),
        )
        ignored = self._ignore_heading
        self._in_heading = False
        self._ignore_heading = False
        self._heading_chars = []
        self._number_chars = []
        if ignored or (not number and not heading):
            return
        self._finish_section()
        self._current = {"number": number, "heading": heading, "parts": []}

    def _flush_para(self) -> None:
        text = _clean_space("".join(self._para).replace("\xa0", " "))
        self._para = []
        if text and self._current is not None:
            self._current["parts"].append(text)

    def _finish_section(self) -> None:
        self._flush_para()
        if self._current is None:
            return
        self.sections.append(
            {
                "number": self._current["number"],
                "heading": self._current["heading"],
                "text": "\n\n".join(self._current["parts"]),
            }
        )
        self._current = None
