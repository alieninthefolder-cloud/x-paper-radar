const SOURCES = [
  ["all", "전체"],
  ["examples", "예시"],
  ["papers", "생성"],
];
const KINDS = [
  ["all", "전체"],
  ["explainer", "해설"],
  ["trace", "추적"],
  ["paper", "원문"],
];
const VERDICTS = [
  ["supported", "지지됨"],
  ["overstated", "과장"],
  ["not_in_paper", "논문에 없음"],
  ["unclear", "불명확"],
  ["no_claim", "검증할 주장 없음"],
];
const KIND_LABELS = { explainer: "해설", trace: "추적", paper: "원문" };
const SOURCE_LABELS = { examples: "예시", papers: "생성" };
const STAGE_LABELS = {
  paper: "논문",
  paper_abstract: "초록",
  author: "작성자",
  news: "뉴스",
  viral_post: "널리 퍼진 글",
  other: "그 외",
};

const state = {
  items: [],
  source: "all",
  kind: "all",
  verdict: "all",
  q: "",
  current: "",
};
let requestToken = 0;

const listEl = document.getElementById("list");
const detailEl = document.getElementById("detail");
const countEl = document.getElementById("count");
const statusEl = document.getElementById("status");
const emptyEl = document.getElementById("empty");
const verdictEl = document.getElementById("verdict");
const searchEl = document.getElementById("q");

document.addEventListener("DOMContentLoaded", init);

async function init() {
  buildSeg(document.getElementById("source-filter"), "source", SOURCES);
  buildSeg(document.getElementById("kind-filter"), "kind", KINDS);
  searchEl.addEventListener("input", () => {
    state.q = searchEl.value;
    renderList();
  });
  verdictEl.addEventListener("change", () => {
    state.verdict = verdictEl.value;
    renderList();
  });
  window.addEventListener("hashchange", openFromHash);
  window.addEventListener("popstate", openFromHash);
  await loadCatalog();
  openFromHash();
}

function buildSeg(container, key, options) {
  options.forEach(([value, label]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.dataset.value = value;
    button.addEventListener("click", () => {
      state[key] = value;
      paintSeg(container, key);
      renderList();
    });
    container.appendChild(button);
  });
  paintSeg(container, key);
}

function paintSeg(container, key) {
  container.querySelectorAll("button").forEach((button) => {
    button.setAttribute("aria-pressed", button.dataset.value === state[key] ? "true" : "false");
  });
}

async function loadCatalog() {
  statusEl.hidden = true;
  try {
    const response = await fetch("/api/catalog");
    if (!response.ok) throw new Error(String(response.status));
    const payload = await response.json();
    state.items = Array.isArray(payload.items) ? payload.items : [];
    fillVerdicts();
    renderList();
  } catch (error) {
    state.items = [];
    renderList();
    statusEl.hidden = false;
    statusEl.textContent = "목록을 불러오지 못했습니다. 로컬 browse 서버로 이 페이지를 여세요.";
  }
}

function fillVerdicts() {
  const known = new Set(VERDICTS.map(([code]) => code));
  const extra = [];
  state.items.forEach((item) => {
    if (item.verdict && !known.has(item.verdict) && !extra.includes(item.verdict)) {
      extra.push(item.verdict);
    }
  });
  const previous = state.verdict;
  verdictEl.replaceChildren();
  const options = [["all", "모든 판정"], ...VERDICTS.map(([code, label]) => [code, label]), ["none", "판정 없음"]];
  extra.forEach((code) => options.splice(options.length - 1, 0, [code, code]));
  options.forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    verdictEl.appendChild(option);
  });
  if (![...verdictEl.options].some((option) => option.value === previous)) {
    state.verdict = "all";
  }
  verdictEl.value = state.verdict;
}

function visibleItems() {
  const query = state.q.trim().toLowerCase();
  return state.items.filter((item) => {
    if (state.source !== "all" && item.source !== state.source) return false;
    if (state.kind !== "all" && item.kind !== state.kind) return false;
    if (state.verdict === "none" && item.verdict) return false;
    if (state.verdict !== "all" && state.verdict !== "none" && item.verdict !== state.verdict) return false;
    if (!query) return true;
    const haystack = [item.title, item.summary, item.arxiv_id, item.id, item.authors, item.verdict, item.date]
      .join("\n")
      .toLowerCase();
    return haystack.includes(query);
  });
}

function renderList() {
  const items = visibleItems();
  const examples = state.items.filter((item) => item.source === "examples").length;
  const papers = state.items.filter((item) => item.source === "papers").length;
  countEl.textContent = items.length === state.items.length
    ? `예시 ${examples}건 · 생성 ${papers}건`
    : `예시 ${examples}건 · 생성 ${papers}건 · 표시 ${items.length}건`;
  listEl.replaceChildren();
  emptyEl.hidden = items.length > 0;
  emptyEl.textContent = items.length ? "" : emptyMessage(examples, papers);
  if (!items.length) return;
  items.forEach((item) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "card";
    const key = itemKey(item);
    if (key === state.current) button.setAttribute("aria-current", "true");
    const tags = document.createElement("div");
    tags.className = "meta";
    tags.append(
      pill(SOURCE_LABELS[item.source] || item.source, ""),
      pill(KIND_LABELS[item.kind] || item.kind, "info"),
    );
    button.appendChild(tags);
    const title = document.createElement("p");
    title.className = "card-title";
    title.textContent = item.title || item.id;
    const summary = document.createElement("p");
    summary.className = "card-summary";
    summary.textContent = item.summary || "요약 없음";
    const meta = document.createElement("div");
    meta.className = "meta";
    if (item.date) meta.appendChild(textSpan(item.date, "arxiv"));
    if (item.arxiv_id) meta.appendChild(textSpan(item.arxiv_id, "arxiv"));
    if (item.verdict) meta.appendChild(pill(verdictLabel(item.verdict), "v-" + item.verdict));
    if (item.verify_passed === true) meta.appendChild(pill("검증 통과", "ok"));
    if (item.verify_passed === false) meta.appendChild(pill("검증 실패", "bad"));
    button.append(title, summary, meta);
    button.addEventListener("click", () => {
      const next = "#" + item.source + "/" + encodeURIComponent(item.id);
      if (location.hash === next) openFromHash();
      else location.hash = next;
    });
    li.appendChild(button);
    listEl.appendChild(li);
  });
}

function emptyMessage(examples, papers) {
  if (!state.items.length) return "읽을 항목이 없습니다.";
  if (state.source === "papers" && papers === 0) {
    return "생성된 결과가 없습니다. papers 폴더에 paper.json, draft.json, verify.json, trace.json이 생기면 여기에 나타납니다.";
  }
  if (state.source === "examples" && examples === 0) return "예시 페이지가 없습니다.";
  return "검색과 필터에 맞는 항목이 없습니다.";
}

function itemKey(item) {
  return item.source + "/" + item.id;
}

function openFromHash() {
  const parsed = parseHash(location.hash);
  if (!parsed) {
    state.current = "";
    requestToken += 1;
    showPlaceholder();
    renderList();
    return;
  }
  state.current = parsed.source + "/" + parsed.id;
  renderList();
  loadDetail(parsed.source, parsed.id);
}

function parseHash(hash) {
  let raw;
  try {
    raw = decodeURIComponent(hash.replace(/^#/, ""));
  } catch (error) {
    return null;
  }
  const slash = raw.indexOf("/");
  if (slash <= 0) return null;
  const source = raw.slice(0, slash);
  const id = raw.slice(slash + 1);
  if (source !== "examples" && source !== "papers") return null;
  if (!id) return null;
  return { source, id };
}

async function loadDetail(source, id) {
  const token = ++requestToken;
  document.body.classList.add("reading");
  detailEl.replaceChildren(backButton(), loadingNote("불러오는 중…"));
  try {
    const response = await fetch("/api/item?source=" + encodeURIComponent(source) + "&id=" + encodeURIComponent(id));
    const payload = await response.json();
    if (token !== requestToken) return;
    if (!response.ok) throw new Error(payload.error || "not found");
    renderDetail(payload);
  } catch (error) {
    if (token !== requestToken) return;
    detailEl.replaceChildren(backButton(), banner("이 항목을 열지 못했습니다."));
  }
}

function showPlaceholder() {
  document.body.classList.remove("reading");
  detailEl.replaceChildren();
  const note = document.createElement("p");
  note.className = "placeholder";
  note.textContent = "목록에서 항목을 고르면 여기에 내용이 열립니다.";
  detailEl.appendChild(note);
}

function renderDetail(item) {
  document.body.classList.add("reading");
  const head = document.createElement("header");
  const kicker = document.createElement("p");
  kicker.className = "kicker";
  kicker.textContent = (SOURCE_LABELS[item.source] || item.source) + " · " + (KIND_LABELS[item.kind] || item.kind);
  const title = document.createElement("h2");
  title.textContent = item.title || item.id;
  head.append(kicker, title, headerMeta(item));
  const body = document.createElement("div");
  if (item.errors && item.errors.length) {
    body.appendChild(banner(item.errors.join(" · ")));
  }
  if (item.source === "examples") body.appendChild(renderMarkdown(item.markdown || ""));
  else body.appendChild(renderPaper(item));
  detailEl.replaceChildren(backButton(), head, body);
}

function headerMeta(item) {
  const meta = document.createElement("div");
  meta.className = "meta";
  if (item.date) meta.appendChild(textSpan(item.date, "arxiv"));
  if (item.arxiv_id) meta.appendChild(textSpan(item.arxiv_id, "arxiv"));
  if (item.authors) meta.appendChild(textSpan(item.authors, ""));
  if (item.verdict) meta.appendChild(pill(verdictLabel(item.verdict), "v-" + item.verdict));
  if (item.verify_passed === true) meta.appendChild(pill("인용 검증 통과", "ok"));
  if (item.verify_passed === false) meta.appendChild(pill("인용 검증 실패", "bad"));
  if (item.fulltext_available === true) meta.appendChild(pill("전문 있음", "ok"));
  if (item.fulltext_available === false) meta.appendChild(pill("초록만", "info"));
  if (item.draft_flag === true) meta.appendChild(pill("draft", ""));
  if (item.draft_flag === false) meta.appendChild(pill("draft 아님", ""));
  const files = document.createElement("span");
  files.className = "arxiv";
  files.textContent = (item.files || []).join(", ") || "파일 없음";
  meta.appendChild(files);
  const links = document.createElement("div");
  links.className = "links";
  if (item.source_paper) links.appendChild(anchor(item.source_paper, "논문 원문"));
  if (item.source_post) links.appendChild(anchor(item.source_post, "X 글"));
  const wrap = document.createElement("div");
  wrap.append(meta, links);
  return wrap;
}

function renderPaper(item) {
  const root = document.createElement("div");
  const jumps = document.createElement("div");
  jumps.className = "jump";
  const sections = [];
  if (item.draft) sections.push(["초안", renderDraft(item.draft)]);
  if (item.verify) sections.push(["검증", renderVerify(item)]);
  if (item.trace) sections.push(["추적", renderTrace(item.trace)]);
  else if (item.trace_markdown) sections.push(["추적", renderMarkdown(item.trace_markdown)]);
  if (item.paper) sections.push(["본문", renderSections(item.paper)]);
  if (!sections.length) {
    root.appendChild(paragraph("표시할 파이프라인 파일이 없습니다."));
  }
  sections.forEach(([label, node], index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => node.scrollIntoView({ behavior: "smooth", block: "start" }));
    jumps.appendChild(button);
    node.id = "part-" + index;
    root.appendChild(node);
  });
  if (sections.length > 1) root.prepend(jumps);
  ["draft", "verify", "trace"].forEach((key) => {
    if (item[key]) root.appendChild(rawDetails(key + ".json", item[key]));
  });
  if (item.paper) root.appendChild(rawDetails("paper.json (긴 절은 잘림)", item.paper));
  if (item.trace_markdown) root.appendChild(rawDetails("trace.md", item.trace_markdown));
  return root;
}

function renderDraft(draft) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading("초안", "h2"));
  (draft.truncation_notes || []).forEach((note) => {
    const quote = document.createElement("blockquote");
    quote.textContent = "Note: " + note;
    section.appendChild(quote);
  });
  section.appendChild(block("한 줄 요약", draft.tldr));
  section.appendChild(block("핵심 질문", draft.question));
  section.appendChild(block("방법", draft.method));
  section.appendChild(quoteList("결과", draft.results, "claim"));
  section.appendChild(quoteList("한계", draft.limitations, "text"));
  section.appendChild(renderPost(draft.post_check || {}));
  return section;
}

function renderPost(post) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading("X 글 주장 vs 논문"));
  if (post.verdict === "no_claim") {
    section.appendChild(paragraph("게시물에서 검증할 주장을 찾지 못했습니다."));
  }
  section.appendChild(labeled("주장", post.post_claim));
  section.appendChild(labeled("판정", post.verdict ? verdictLabel(post.verdict) : ""));
  section.appendChild(labeled("설명", post.explanation));
  if (post.quote) section.appendChild(quoteBlock(post.quote, "절 " + (post.section || "")));
  return section;
}

function renderVerify(item) {
  const verify = item.verify || {};
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading("검증", "h2"));
  const checks = Array.isArray(verify.checks) ? verify.checks : [];
  section.appendChild(table(
    ["항목", "절", "결과", "유사도", "근거"],
    checks.map((check) => [
      [check.kind, check.index].filter((part) => part !== undefined && part !== null && part !== "").join(" "),
      check.section,
      check.status,
      check.ratio == null ? "—" : Number(check.ratio).toFixed(3),
      check.reason,
    ]),
  ));
  section.appendChild(heading("의미 검사"));
  if (!verify.semantic) {
    section.appendChild(paragraph("의미 검사를 아직 돌리지 않았습니다."));
    return section;
  }
  if (item.semantic_fresh === false) {
    section.appendChild(paragraph("초안이 바뀐 뒤라 이전 의미 검사 결과는 표시하지 않습니다."));
    return section;
  }
  const semantic = verify.semantic.items || verify.semantic;
  const rows = Array.isArray(semantic) ? semantic : [];
  section.appendChild(table(
    ["항목", "support", "저자 한계", "이유"],
    rows.map((row) => [
      [row.kind, row.index].filter((part) => part !== undefined && part !== null && part !== "").join(" "),
      row.support,
      row.is_author_limitation === true ? "예" : row.is_author_limitation === false ? "아니오" : "—",
      row.reason,
    ]),
  ));
  return section;
}

function renderTrace(trace) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading("용어 추적", "h2"));
  section.appendChild(paragraph("용어: " + (trace.term || "")));
  const definitions = Array.isArray(trace.definitions) ? trace.definitions : [];
  if (definitions.length) {
    section.appendChild(heading("논문 안의 정의"));
    definitions.forEach((row) => {
      section.appendChild(quoteBlock(
        row.quote || "",
        [row.role === "define" ? "정의" : "한정", row.section, row.status].filter(Boolean).join(" · "),
      ));
    });
  }
  const spread = Array.isArray(trace.spread) ? trace.spread : [];
  section.appendChild(heading("퍼진 경로"));
  section.appendChild(table(
    ["단계", "출처", "날짜", "문장", "이동", "xcheck"],
    spread.map((row) => [
      stageLabel(row),
      row.source,
      row.date,
      row.phrase || row.quote,
      row.shift,
      xcheckLabel(row.xcheck),
    ]),
  ));
  return section;
}

function renderSections(paper) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading("논문 본문", "h2"));
  const authors = Array.isArray(paper.authors) ? paper.authors.join(", ") : paper.authors;
  if (authors) section.appendChild(paragraph(authors));
  (paper.sections || []).forEach((part) => {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    const label = [part.number, part.heading].filter(Boolean).join(" ");
    summary.textContent = (label || "절") + (part.truncated ? " · 앞부분만" : "");
    const body = document.createElement("p");
    body.className = "keep-breaks";
    body.textContent = part.text || "";
    details.append(summary, body);
    if (part.truncated) {
      const note = document.createElement("p");
      note.className = "section-label";
      note.textContent = "이 절은 " + part.text_chars + "자 중 앞부분만 보여 줍니다.";
      details.appendChild(note);
    }
    section.appendChild(details);
  });
  if (!paper.sections || !paper.sections.length) section.appendChild(paragraph("저장된 절이 없습니다."));
  return section;
}

function renderMarkdown(source) {
  const root = document.createElement("div");
  root.className = "prose";
  const text = String(source || "").replace(/\r\n/g, "\n").replace(/^\s*#[^\n]*\n+/, "");
  const lines = text.split("\n");
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (line.startsWith("### ")) {
      root.appendChild(heading(line.slice(4), "h3"));
      index += 1;
      continue;
    }
    if (line.startsWith("## ")) {
      root.appendChild(heading(line.slice(3), "h2"));
      index += 1;
      continue;
    }
    if (line.startsWith("# ")) {
      root.appendChild(heading(line.slice(2), "h2"));
      index += 1;
      continue;
    }
    if (line.startsWith("|")) {
      const tableBlock = readTable(lines, index);
      if (tableBlock) {
        root.appendChild(tableBlock.node);
        index = tableBlock.next;
        continue;
      }
    }
    if (line.startsWith(">")) {
      const chunk = [];
      while (index < lines.length && lines[index].startsWith(">")) {
        chunk.push(lines[index].replace(/^>\s?/, ""));
        index += 1;
      }
      const quote = document.createElement("blockquote");
      if (chunk.join(" ").includes("WARNING")) quote.className = "warn";
      chunk.forEach((part) => {
        const paragraphNode = document.createElement("p");
        paragraphNode.innerHTML = inline(part);
        quote.appendChild(paragraphNode);
      });
      root.appendChild(quote);
      continue;
    }
    if (line.startsWith("- ")) {
      const ul = document.createElement("ul");
      while (index < lines.length && lines[index].startsWith("- ")) {
        const li = document.createElement("li");
        li.innerHTML = inline(lines[index].slice(2));
        ul.appendChild(li);
        index += 1;
      }
      root.appendChild(ul);
      continue;
    }
    const parts = [];
    while (index < lines.length && lines[index].trim() && !isBlock(lines[index])) {
      parts.push(lines[index]);
      index += 1;
    }
    const paragraphNode = document.createElement("p");
    paragraphNode.innerHTML = inline(parts.join(" "));
    root.appendChild(paragraphNode);
  }
  return root;
}

function readTable(lines, start) {
  if (!lines[start + 1] || !isSeparator(lines[start + 1])) return null;
  const headers = splitRow(lines[start]);
  const rows = [];
  let index = start + 2;
  while (index < lines.length && lines[index].startsWith("|")) {
    rows.push(splitRow(lines[index]));
    index += 1;
  }
  return { node: table(headers, rows), next: index };
}

function isSeparator(line) {
  const cells = splitRow(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

function splitRow(line) {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  const cells = [];
  let current = "";
  for (let index = 0; index < trimmed.length; index += 1) {
    if (trimmed[index] === "\\" && trimmed[index + 1] === "|") {
      current += "|";
      index += 1;
    } else if (trimmed[index] === "|") {
      cells.push(current.trim());
      current = "";
    } else current += trimmed[index];
  }
  cells.push(current.trim());
  return cells;
}

function isBlock(line) {
  return line.startsWith("#") || line.startsWith("|") || line.startsWith(">") || line.startsWith("- ");
}

function inline(text) {
  const safe = escapeHtml(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  return safe.replace(
    /(https?:\/\/[^\s<&]+)/g,
    '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>',
  );
}

function table(headers, rows) {
  const wrap = document.createElement("div");
  wrap.className = "table-wrap";
  const node = document.createElement("table");
  const head = document.createElement("tr");
  headers.forEach((header) => {
    const cell = document.createElement("th");
    cell.textContent = header;
    head.appendChild(cell);
  });
  const thead = document.createElement("thead");
  thead.appendChild(head);
  const body = document.createElement("tbody");
  const bodyRows = rows.length ? rows : [headers.map(() => "—")];
  bodyRows.forEach((row) => {
    const tr = document.createElement("tr");
    headers.forEach((_, index) => {
      const cell = document.createElement("td");
      const value = row[index];
      fillCell(cell, value == null || value === "" ? "—" : String(value));
      tr.appendChild(cell);
    });
    body.appendChild(tr);
  });
  node.append(thead, body);
  wrap.appendChild(node);
  return wrap;
}

function quoteList(title, items, key) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading(title));
  const rows = Array.isArray(items) ? items.filter((item) => item && typeof item === "object") : [];
  if (!rows.length) {
    section.appendChild(paragraph("없음"));
    return section;
  }
  rows.forEach((item) => {
    section.appendChild(paragraph(item[key] || "없음"));
    if (item.quote) section.appendChild(quoteBlock(item.quote, "절 " + (item.section || "")));
  });
  return section;
}

function block(title, text) {
  const section = document.createElement("section");
  section.className = "section";
  section.appendChild(heading(title));
  section.appendChild(paragraph(text || "없음", "keep-breaks"));
  return section;
}

function quoteBlock(quote, label) {
  const wrap = document.createElement("div");
  const node = document.createElement("blockquote");
  node.className = "keep-breaks";
  node.textContent = quote;
  wrap.appendChild(node);
  if (label) {
    const note = document.createElement("p");
    note.className = "section-label";
    note.textContent = label;
    wrap.appendChild(note);
  }
  return wrap;
}

function labeled(label, text) {
  const p = document.createElement("p");
  const strong = document.createElement("strong");
  strong.textContent = label + ": ";
  p.append(strong, document.createTextNode(text || "—"));
  return p;
}

function rawDetails(name, value) {
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = name + " 원문";
  const pre = document.createElement("pre");
  pre.className = "raw";
  pre.textContent = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  details.append(summary, pre);
  return details;
}

function fillCell(cell, text) {
  String(text).split(/(\d{4}-\d{2}-\d{2})/).forEach((part) => {
    if (!part) return;
    if (/^\d{4}-\d{2}-\d{2}$/.test(part)) {
      const span = document.createElement("span");
      span.className = "nowrap";
      span.textContent = part;
      cell.appendChild(span);
    } else {
      cell.appendChild(document.createTextNode(part));
    }
  });
}

function heading(text, level) {
  const node = document.createElement(level || "h3");
  node.textContent = text;
  return node;
}

function paragraph(text, className) {
  const node = document.createElement("p");
  if (className) node.className = className;
  node.textContent = text || "";
  return node;
}

function pill(text, className) {
  const node = document.createElement("span");
  node.className = "pill" + (className ? " " + className : "");
  node.textContent = text;
  return node;
}

function textSpan(text, className) {
  const node = document.createElement("span");
  if (className) node.className = className;
  node.textContent = text;
  return node;
}

function anchor(href, label) {
  const node = document.createElement("a");
  node.href = href;
  node.target = "_blank";
  node.rel = "noopener noreferrer";
  node.textContent = label;
  return node;
}

function banner(text) {
  const node = document.createElement("p");
  node.className = "banner";
  node.textContent = text;
  return node;
}

function loadingNote(text) {
  const node = document.createElement("p");
  node.className = "placeholder";
  node.textContent = text;
  return node;
}

function backButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "back";
  button.textContent = "목록";
  button.addEventListener("click", () => {
    if (location.hash) history.pushState(null, "", location.pathname + location.search);
    openFromHash();
  });
  return button;
}

function verdictLabel(code) {
  const found = VERDICTS.find(([value]) => value === code);
  return found ? found[1] + " · " + code : code;
}

function stageLabel(row) {
  const stage = row.stage || "";
  const base = STAGE_LABELS[stage] || stage;
  if (stage === "author" && row.author_confirmed === false) return base + " (미확인)";
  return base;
}

function xcheckLabel(value) {
  if (!value) return "—";
  if (typeof value === "string") return value;
  return value.status || "—";
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
