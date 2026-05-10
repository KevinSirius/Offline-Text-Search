# Law Outline Search — Low Level Design

> **Parent HLD:** Law Outline Search — High Level Design  
> This document is the implementation reference for Claude Code. Every section maps directly to a file, class, method, or prompt. Follow the **Implementation Sequence** at the bottom to build in dependency order.

---

## 1. Repository Layout

```
law_outline_search/
├── main.py               # Entry point — instantiates App, calls mainloop()
├── config.py             # All constants and tuneable thresholds
├── models.py             # Dataclasses: SectionNode, CaseNode, Edge, OutlineGraph
├── prompts.py            # All DeepSeek prompt templates (no logic, strings only)
├── parser.py             # Pass 1 — markdown heading splitter + case citation regex
├── combiner.py           # Pass 0 — multi-file scan, convert to MD, merge into outline
├── indexer.py            # Pass 2 — DeepSeek per-section extraction
├── case_verifier.py      # Pass 3 — case regex scan + DeepSeek verification
├── edge_builder.py       # Pass 4 — DeepSeek cross-doctrinal edge identification
├── graph.py              # DAG container, serialise/deserialise outline_index.json
├── search.py             # TF-IDF index + BFS graph traversal + SearchResult
├── ui/
│   ├── __init__.py
│   ├── app.py            # Root Tk window, notebook, header, status bar
│   ├── search_tab.py     # Search input, scrollable results canvas
│   ├── graph_tab.py      # Interactive keyword graph visualization
│   ├── setup_tab.py      # Directory picker, API key, progress bar, action buttons
│   └── cards.py          # SectionCard and CaseCard widgets
└── requirements.txt      # openai>=1.0.0, markdown, tkinterweb
```

---

## 2. Data Models (`models.py`)

### 2.1 Enumerations

```python
from enum import Enum

class NodeType(str, Enum):
    SECTION = "section"
    CASE    = "case"

class EdgeType(str, Enum):
    PARENT_OF    = "PARENT_OF"
    CHILD_OF     = "CHILD_OF"
    RELATED_TO   = "RELATED_TO"
    DEFENSE_OF   = "DEFENSE_OF"
    PREREQ_OF    = "PREREQ_OF"
    CITED_IN     = "CITED_IN"
    ESTABLISHES  = "ESTABLISHES"
    OVERRULED_BY = "OVERRULED_BY"

# BFS score multiplier when traversing each edge type
EDGE_DECAY: dict[EdgeType, float] = {
    EdgeType.PARENT_OF:    0.80,
    EdgeType.CHILD_OF:     0.65,
    EdgeType.RELATED_TO:   0.50,
    EdgeType.DEFENSE_OF:   0.60,
    EdgeType.PREREQ_OF:    0.45,
    EdgeType.CITED_IN:     0.70,
    EdgeType.ESTABLISHES:  0.70,
    EdgeType.OVERRULED_BY: 0.55,
}
```

### 2.2 Node Dataclasses

```python
from dataclasses import dataclass, field
from typing import Literal, Optional, Union

@dataclass
class SectionNode:
    id:          str
    type:        NodeType        = NodeType.SECTION
    title:       str             = ""
    level:       int             = 1          # heading depth 1-6
    content:     str             = ""
    parent_id:   Optional[str]  = None       # set during parsing
    # Filled by Pass 2 (DeepSeek)
    keywords:    list[str]      = field(default_factory=list)
    concepts:    list[str]      = field(default_factory=list)
    rules:       list[str]      = field(default_factory=list)
    summary:     str             = ""
    issue_flags: list[str]      = field(default_factory=list)

@dataclass
class CaseNode:
    id:                  str
    type:                NodeType = NodeType.CASE
    name:                str      = ""
    # Filled by Pass 3 (DeepSeek)
    citation:            str      = ""
    court:               str      = ""
    year:                Optional[int] = None
    holding:             str      = ""
    rule:                str      = ""
    status:              Literal["good law", "overruled", "limited", "unknown"] = "unknown"
    confidence:          int      = 0        # 0-100
    outline_description: str      = ""       # raw text from outline mentioning this case
    discrepancy:         Optional[str] = None  # None = no mismatch found

@dataclass
class Edge:
    from_id: str
    to_id:   str
    type:    EdgeType
    weight:  float = 1.0

@dataclass
class OutlineGraph:
    outline_file:  str               = ""
    created_at:    str               = ""   # ISO-8601
    sections:      list[SectionNode] = field(default_factory=list)
    cases:         list[CaseNode]    = field(default_factory=list)
    edges:         list[Edge]        = field(default_factory=list)
```

### 2.3 Search Result

```python
@dataclass
class SearchResult:
    node:       Union[SectionNode, CaseNode]
    score:      float
    provenance: str   # e.g. "direct match", "via CITED_IN", "via RELATED_TO"
    excerpt:    str   # most relevant sentence snippet
```

---

## 3. Configuration (`config.py`)

```python
import os

# --- DeepSeek API ---
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL   = "deepseek-v4-pro"

# --- Thinking mode ---
THINKING_PASS0 = "high"   # Pass 0: normalizing — volume
THINKING_PASS2 = "max"    # Pass 2: section extraction
THINKING_PASS3 = "max"    # Pass 3: case verification (legal accuracy)
THINKING_PASS4 = "max"    # Pass 4: edge builder (structural analysis)

# --- Indexing ---
MAX_SECTION_CONTENT_CHARS = 3000
MAX_EDGES_FROM_EDGE_BUILDER = 40
CASE_REGEX = r'\b([A-Z][\w\s,\.&]+?)\s+v\.\s+([A-Z][\w\s,\.&]+?)(?=\s*[,;\(\n]|\s+\d)'
MAX_COMBINED_OUTLINE_CHARS = 80000   # truncate total input to Pass 0 merge call

# --- Search ---
BFS_MAX_DEPTH        = 2
MIN_SCORE_THRESHOLD  = 0.4
DEFAULT_TOP_K        = 8
SEARCH_DEBOUNCE_MS   = 180

# --- TF-IDF field weights ---
W_TITLE    = 4.0
W_KEYWORDS = 3.0
W_RULES    = 2.5
W_CONCEPTS = 2.0
W_SUMMARY  = 1.5
W_CONTENT  = 1.0

# --- Case confidence ---
CONFIDENCE_WARN_THRESHOLD = 70

# --- Paths ---
DEFAULT_INDEX_PATH = os.path.join(os.path.expanduser("~"), "law_outline_index.json")

# --- UI colours ---
COLOR = {
    "bg":     "#12121f",
    "panel":  "#1c1c30",
    "card":   "#1e2040",
    "accent": "#0d3b6e",
    "red":    "#e94560",
    "teal":   "#4ecdc4",
    "gold":   "#f7b731",
    "purple": "#a78bfa",
    "text":   "#e8e8f0",
    "muted":  "#7a7a9a",
}
```

---

## 4. Prompt Templates (`prompts.py`)

### 4.1 Pass 0a — File-to-Markdown Conversion

```python
CONVERT_SYSTEM = (
    "You are a document format converter. "
    "Respond ONLY with valid markdown — no preamble, no code fences, no explanation."
)

CONVERT_USER_PREFIX = """\
Convert the following document into clean markdown.
Preserve ALL factual content, headings, case citations, rule statements,
and structural hierarchy. Do NOT summarise.

---
"""

CONVERT_USER_SUFFIX = """\
Original file ({filename}):
{file_content}"""
```

### 4.2 Pass 0b — Multi-file Outline Merge

```python
MERGE_SYSTEM = (
    "You are a law professor consolidating multiple outline files into one "
    "comprehensive study outline. "
    "Respond ONLY with valid markdown — no preamble, no code fences, no explanation."
)

MERGE_USER_PREFIX = """\
Below are multiple outline files from a law student's study materials.
Combine them into ONE coherent, well-structured markdown outline.

Rules:
- Merge overlapping topics — do NOT duplicate sections.
- Preserve ALL case citations, rule statements, legal tests, and hypos.
- Organise logically: broad topics first, then subtopics, then details.
- Use # / ## / ### / #### heading hierarchy consistently.
- Omit tables of contents, page numbers, headers/footers.
- If the same doctrine appears across multiple files, unify it under one section.
- Keep the richest version of each explanation — do not lose detail.
- Maximum output length: {max_chars} characters.

---
"""

MERGE_USER_SUFFIX = """\
Files to merge:

{files_text}"""
```

### 4.3 Pass 0c — Outline Normalization

```python
NORMALIZE_SYSTEM = (
    "You are a legal document formatter. "
    "Your ONLY job is to convert a law student's outline into clean markdown with "
    "# / ## / ### headings. "
    "Respond ONLY with the transformed markdown — no preamble, no explanation, "
    "no markdown fences."
)

NORMALIZE_USER_PREFIX = """\
Convert the following law outline into a clean hierarchical markdown format.
Use ONLY ATX-style headings (# Title, ## Subtitle, ### Sub-subtitle).

Rules:
- Preserve ALL original content — do not summarise, rewrite, or drop anything.
- Omit tables of contents (TOC). A TOC is a list of section titles at the start of
  the document with no substantive content. Do NOT emit TOC entries as headings.
- Detect the logical section hierarchy (topic → subtopic → detail).
- The highest-level topics get a single #, next level gets ##, then ###, maximum ####.
- If the original has no obvious hierarchy, create one based on paragraph topics.
- Keep case citations, rule statements, and legal tests intact.
- Normalise inconsistent formatting (mixed bold/bullets/numbering) into a single scheme.
- Remove stray artifacts like page numbers or headers/footers.

---
"""

NORMALIZE_USER_SUFFIX = """\
Raw outline:
{outline_text}"""
```

### 4.4 Pass 2 — Section Extraction

```python
SECTION_SYSTEM = (
    "You are an expert law school exam tutor indexing a student's outline. "
    "Respond ONLY with valid JSON — no markdown fences, no explanation."
)

SECTION_USER_PREFIX = """\
Return a JSON object with exactly these keys:
- "keywords":    list of 6-14 specific legal terms, case names, statutes, latin phrases
- "concepts":    list of 3-7 broader legal doctrines or areas covered
- "rules":       list of specific tests or standards (e.g. "but-for causation", "strict scrutiny")
- "summary":     one sentence plain-English summary of this section's core topic
- "issue_flags": list of strings flagging if this section is commonly tested, controversial, or tricky

---
"""

SECTION_USER_SUFFIX = """\
Outline section title: {title}

Section content:
{content}"""
```

### 4.5 Pass 3 — Case Verification

```python
CASE_SYSTEM = (
    "You are a careful legal research assistant. "
    "Respond ONLY with valid JSON — no markdown fences, no explanation. "
    "If you are uncertain about any field, lower the confidence score accordingly. "
    "Never fabricate citations."
)

CASE_USER_PREFIX = """\
Verify this case to the best of your knowledge and return a JSON object:
- "citation":    full citation string (e.g. "248 N.Y. 339 (1928)"), or "" if unknown
- "court":       court name, or "" if unknown
- "year":        integer year, or null if unknown
- "holding":     the actual holding in 1-2 sentences, or "" if unknown
- "rule":        the key legal rule or test this case established, or "" if unknown
- "status":      one of: "good law" | "overruled" | "limited" | "unknown"
- "confidence":  integer 0-100 reflecting your certainty across all fields
- "discrepancy": null if the outline's description matches the actual case,
                 otherwise a string explaining the mismatch

If this appears to be a very recent case (post-2023) or a case you do not recognise,
set confidence below 40 and status to "unknown".

---
"""

CASE_USER_SUFFIX = """\
Case name found in a law student's outline: "{name}"

The outline refers to this case as follows:
\"\"\"{outline_description}\"\"\""""
```

### 4.6 Pass 4 — Edge Builder

```python
EDGE_SYSTEM = (
    "You are a law professor identifying relationships between legal topics. "
    "Respond ONLY with a valid JSON array — no markdown fences, no explanation."
)

EDGE_USER_PREFIX = """\
Below are nodes from a law student's outline. The heading hierarchy (PARENT_OF / CHILD_OF)
is already captured. Your job is to find the NON-HIERARCHICAL relationships only.

Return a JSON array of edge objects. Each object:
  {{ "from": "<id>", "to": "<id>", "type": "<EdgeType>" }}

Allowed types: RELATED_TO | DEFENSE_OF | PREREQ_OF | CITED_IN | ESTABLISHES | OVERRULED_BY

Rules:
- CITED_IN:     case → section (case is cited within that section)
- ESTABLISHES:  case → section (case establishes the rule that section discusses)
- OVERRULED_BY: older_case → newer_case
- DEFENSE_OF:   defense_section → claim_section
- PREREQ_OF:    foundational_section → advanced_section
- RELATED_TO:   bidirectional cross-doctrinal connection

Emit at most {max_edges} edges. Omit weak or speculative connections.

---
"""

EDGE_USER_SUFFIX = """\
SECTION NODES (id → title):
{sections_list}

CASE NODES (id → name):
{cases_list}"""
```

---

## 5. Complete Indexing Pipeline

```
                     ┌──────────────────────────┐
                     │  User selects a DIRECTORY │
                     └────────────┬─────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │                 PASS 0a: Scan & Convert                │
      │                                                       │
      │  Scan directory → collect all files (recursive).       │
      │  For each .md / .txt file → read directly.            │
      │  For .docx / .pdf / .rtf → call DeepSeek to convert   │
      │    to markdown via CONVERT_USER prompt.               │
      │  Output: list of (filename, markdown_content) tuples.  │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │                 PASS 0b: Merge Outlines                │
      │                                                       │
      │  Concatenate all file contents with filename labels.   │
      │  Single DeepSeek call: merge into ONE coherent outline │
      │    using MERGE_USER prompt.                            │
      │  Truncate input at MAX_COMBINED_OUTLINE_CHARS.         │
      │  Output: single merged markdown string.                │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │                 PASS 0c: Normalize                     │
      │                                                       │
      │  Use DeepSeek to ensure clean #-heading hierarchy,    │
      │  omit TOCs, remove artifacts.                         │
      │  Output: clean markdown outline.                       │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │    PASS 1: Parse (parser.py)                           │
      │    Split on # headings → SectionNodes with hierarchy   │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │    PASS 2: Enrich (indexer.py)                         │
      │    DeepSeek per-section → keywords, concepts, rules    │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │    PASS 3: Verify Cases (case_verifier.py)             │
      │    Regex scan + DeepSeek → CaseNodes with confidence   │
      └───────────────────────────┬───────────────────────────┘
                                  │
      ┌───────────────────────────▼───────────────────────────┐
      │    PASS 4: Build Edges (edge_builder.py)               │
      │    Structural edges + DeepSeek cross-doctrinal edges   │
      └───────────────────────────┬───────────────────────────┘
                                  │
                                  ▼
                         outline_index.json
```

### Progress bar mapping:

| % | Step |
|---|---|
| 0 | Reading directory… |
| 0–5 | Pass 0a: Converting non-MD files |
| 5–15 | Pass 0b: Merging outlines |
| 15–20 | Pass 0c: Normalizing format |
| 20 | Parsing headings |
| 20–50 | Pass 2: Enriching sections |
| 50–70 | Pass 3: Verifying cases |
| 70–85 | Pass 4: Building edges |
| 85–95 | Saving index |
| 100 | Complete |

---

## 6. Combiner (`combiner.py`)

### 6.1 `scan_directory(dir_path: str) -> list[tuple[str, str, str]]`

Walk directory recursively. Collect files with supported extensions.
Returns list of `(filename, extension, file_path)`.

Supported extensions:
- `.md`, `.txt` — read directly
- `.docx`, `.pdf`, `.rtf`, `.html` — needs LLM conversion
- Skip: `.json`, `.py`, `.png`, `.jpg`, `.exe`, `.dmg`, hidden files

### 6.2 `convert_file(client, file_path, filename, progress_cb) -> str`

```
Read raw file (for .docx/.pdf: use best-effort text extraction).
If text extraction fails → skip file with warning.
If file is already .md/.txt → return content as-is.

For other formats:
  Call DeepSeek with CONVERT_USER prompt.
  Return markdown content.
```

### 6.3 `merge_outlines(client, files, progress_cb) -> str`

```
Build files_text = concatenation of all file contents:
  "=== {filename} ===\n{content}\n\n"

If total length > MAX_COMBINED_OUTLINE_CHARS:
  Truncate each file proportionally to fit.

Single DeepSeek call with MERGE_USER prompt.
Return merged markdown outline.
```

---

## 7. Parser (`parser.py`)

### 7.1 `normalize_outline(client, text, progress_cb) -> str`

Use DeepSeek to convert any outline format into clean `#`-heading markdown.
Falls back to regex-based `_normalise()` on API failure.

### 7.2 `parse_outline(text: str) -> list[SectionNode]`

```
Algorithm:
  text = _normalise(text)  # regex fallback if not pre-normalized
  sections = []
  current = None
  lines   = []

  for line in text.splitlines():
    if HEADING_RE.match(line):
      if current: flush(current, lines) → sections.append
      current = SectionNode(id=uuid4(), title=..., level=...)
      lines = []
    else:
      lines.append(line)

  flush last section

  # Assign parent_id by tracking level stack
  stack: list[SectionNode] = []
  for section in sections:
    while stack and stack[-1].level >= section.level:
      stack.pop()
    section.parent_id = stack[-1].id if stack else None
    stack.append(section)

  return sections
```

### 7.3 `extract_case_mentions(text: str) -> list[tuple[str, str]]`

```python
CASE_RE = re.compile(
    r'\b([A-Z][\w\s,\.&]{2,40}?)\s+v\.\s+([A-Z][\w\s,\.&]{2,40}?)'
    r'(?=\s*[,;\(\n]|\s+\d|\s*$)',
    re.MULTILINE
)

def extract_case_mentions(text):
    results = []
    for m in CASE_RE.finditer(text):
        name = f"{m.group(1).strip()} v. {m.group(2).strip()}"
        start = max(0, m.start() - 50)
        end   = min(len(text), m.end() + 50)
        context = text[start:end].replace("\n", " ")
        results.append((name, context))
    # Deduplicate by normalised name
    seen = set()
    unique = []
    for name, ctx in results:
        key = re.sub(r'\s+', ' ', name.lower())
        if key not in seen:
            seen.add(key)
            unique.append((name, ctx))
    return unique
```

---

## 8. Indexer (`indexer.py`)

### 8.1 `enrich_sections(client, sections, progress_cb) -> None`

Mutates each `SectionNode` in place. Skips sections with empty content.

```
for i, section in enumerate(sections):
    progress_cb(i, len(sections), section.title)
    if not section.content.strip():
        continue
    response = client.chat.completions.create(
        model       = DEEPSEEK_MODEL,
        max_tokens  = 600,
        extra_body  = {"thinking": {"type": "enabled"}},
        reasoning_effort = THINKING_PASS2,
        messages    = [
            {"role": "system", "content": SECTION_SYSTEM},
            {"role": "user", "content": SECTION_USER_PREFIX + SECTION_USER_SUFFIX.format(
                title   = section.title,
                content = section.content[:MAX_SECTION_CONTENT_CHARS]
            )}
        ]
    )
    data = safe_parse_json(response.choices[0].message.content)
    section.keywords    = data.get("keywords", [])
    section.concepts    = data.get("concepts", [])
    section.rules       = data.get("rules", [])
    section.summary     = data.get("summary", "")
    section.issue_flags = data.get("issue_flags", [])
```

### 8.2 `safe_parse_json(text: str) -> dict`

```
Try json.loads(text)
On failure: re.search(r'\{.*\}', text, DOTALL) → try json.loads on match
On failure: return {}
```

---

## 9. Case Verifier (`case_verifier.py`)

### 9.1 `extract_all_cases(sections) -> list[tuple[str, str]]`

Calls `parser.extract_case_mentions(section.content)` for all sections.
Collects `outline_description` = the 100-char context string.
Deduplicates across sections.

### 9.2 `verify_cases(client, case_mentions, progress_cb) -> list[CaseNode]`

```
nodes = []
for name, context in case_mentions:
    response = client.chat.completions.create(
        model       = DEEPSEEK_MODEL,
        max_tokens  = 400,
        extra_body  = {"thinking": {"type": "enabled"}},
        reasoning_effort = THINKING_PASS3,
        messages    = [
            {"role": "system", "content": CASE_SYSTEM},
            {"role": "user", "content": CASE_USER_PREFIX + CASE_USER_SUFFIX.format(
                name                = name,
                outline_description = context
            )}
        ]
    )
    data = safe_parse_json(response.choices[0].message.content)
    nodes.append(CaseNode(
        id                  = str(uuid4()),
        name                = name,
        citation            = data.get("citation", ""),
        court               = data.get("court", ""),
        year                = data.get("year"),
        holding             = data.get("holding", ""),
        rule                = data.get("rule", ""),
        status              = data.get("status", "unknown"),
        confidence          = int(data.get("confidence", 0)),
        outline_description = context,
        discrepancy         = data.get("discrepancy")
    ))
return nodes
```

---

## 10. Edge Builder (`edge_builder.py`)

### 10.1 `build_structural_edges(sections) -> list[Edge]`

Walks the `parent_id` links:

```
edges = []
for section in sections:
    if section.parent_id:
        edges.append(Edge(from_id=section.parent_id, to_id=section.id,        type=EdgeType.PARENT_OF))
        edges.append(Edge(from_id=section.id,         to_id=section.parent_id, type=EdgeType.CHILD_OF))
return edges
```

### 10.2 `build_cross_edges(client, graph, progress_cb) -> list[Edge]`

```
sections_list = "\n".join(f"{s.id[:8]}: {s.title}" for s in graph.sections)
cases_list    = "\n".join(f"{c.id[:8]}: {c.name}"  for c in graph.cases)

response = client.chat.completions.create(
    model       = DEEPSEEK_MODEL,
    max_tokens  = 1500,
    extra_body  = {"thinking": {"type": "enabled"}},
    reasoning_effort = THINKING_PASS4,
    messages    = [
        {"role": "system", "content": EDGE_SYSTEM},
        {"role": "user", "content": EDGE_USER_PREFIX + EDGE_USER_SUFFIX.format(
            sections_list = sections_list,
            cases_list    = cases_list,
            max_edges     = MAX_EDGES_FROM_EDGE_BUILDER
        )}
    ]
)
raw = safe_parse_json_array(response.choices[0].message.content)

lookup = {n.id[:8]: n.id for n in graph.sections + graph.cases}

edges = []
for item in raw:
    from_id = lookup.get(item.get("from", ""))
    to_id   = lookup.get(item.get("to", ""))
    etype   = item.get("type", "")
    if from_id and to_id and etype in EdgeType.__members__:
        edges.append(Edge(from_id=from_id, to_id=to_id, type=EdgeType[etype]))
return edges
```

### 10.3 `safe_parse_json_array(text: str) -> list`

Same pattern as `safe_parse_json` but targets `[...]` instead of `{...}`.

---

## 11. Graph Serialisation (`graph.py`)

### 11.1 `save(graph: OutlineGraph, path: str) -> None`

```python
import json, dataclasses

def save(graph, path):
    payload = dataclasses.asdict(graph)
    # Convert enums to strings for JSON
    for s in payload.get("sections", []):
        s["type"] = s["type"].value if isinstance(s["type"], NodeType) else s["type"]
    for c in payload.get("cases", []):
        c["type"] = c["type"].value if isinstance(c["type"], NodeType) else c["type"]
    for e in payload.get("edges", []):
        e["type"] = e["type"].value if isinstance(e["type"], EdgeType) else e["type"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
```

### 11.2 `load(path: str) -> OutlineGraph`

```python
def load(path):
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    graph = OutlineGraph(
        outline_file = d.get("outline_file", ""),
        created_at   = d.get("created_at", ""),
        sections = [SectionNode(**s) for s in d.get("sections", [])],
        cases    = [CaseNode(**c)    for c in d.get("cases", [])],
        edges    = [Edge(**e)        for e in d.get("edges", [])],
    )
    for e in graph.edges:
        e.type = EdgeType(e.type)
    for n in graph.sections:
        n.type = NodeType(n.type)
    for n in graph.cases:
        n.type = NodeType(n.type)
    return graph
```

---

## 12. Search Engine (`search.py`)

### 12.1 Index Build

```python
class SearchEngine:
    def __init__(self, graph: OutlineGraph):
        self.nodes     = {n.id: n for n in graph.sections + graph.cases}
        self.adjacency = self._build_adj(graph.edges)
        self._inv      = self._build_tfidf(graph)

    def _build_adj(self, edges):
        adj = defaultdict(list)
        for e in edges:
            decay = {
                EdgeType.PARENT_OF: 0.80, EdgeType.CHILD_OF: 0.65,
                EdgeType.RELATED_TO: 0.50, EdgeType.DEFENSE_OF: 0.60,
                EdgeType.PREREQ_OF: 0.45, EdgeType.CITED_IN: 0.70,
                EdgeType.ESTABLISHES: 0.70, EdgeType.OVERRULED_BY: 0.55,
            }
            adj[e.from_id].append((e.to_id, e.type, decay[e.type]))
            if e.type == EdgeType.RELATED_TO:
                adj[e.to_id].append((e.from_id, e.type, decay[e.type]))
        return adj

    def _build_tfidf(self, graph):
        inv = defaultdict(list)
        for node in self.nodes.values():
            tf = defaultdict(float)
            for tok in _tok(node.title):   tf[tok] += W_TITLE
            if isinstance(node, SectionNode):
                for kw  in node.keywords:  [tf.__setitem__(t, tf[t]+W_KEYWORDS) for t in _tok(kw)]
                for rl  in node.rules:     [tf.__setitem__(t, tf[t]+W_RULES)    for t in _tok(rl)]
                for co  in node.concepts:  [tf.__setitem__(t, tf[t]+W_CONCEPTS) for t in _tok(co)]
                for tok in _tok(node.summary):   tf[tok] += W_SUMMARY
                for tok in _tok(node.content):   tf[tok] += W_CONTENT
            else:
                for tok in _tok(node.holding + " " + node.rule):   tf[tok] += W_KEYWORDS
                for tok in _tok(node.citation + " " + node.court): tf[tok] += W_SUMMARY
            for tok, weight in tf.items():
                inv[tok].append((node.id, weight))
        self._df = {tok: len(postings) for tok, postings in inv.items()}
        self._N  = len(self.nodes)
        return inv
```

### 12.2 Search Algorithm (with edge-type provenance)

```python
    def search(self, query: str, top_k: int = DEFAULT_TOP_K) -> list[SearchResult]:
        q_toks = _tok(query)
        if not q_toks:
            return []
        seed        = self._tfidf_score(q_toks)
        seed_ids    = set(seed.keys())
        expanded    = self._bfs_expand(seed, seed_ids)
        return self._rank(expanded, q_toks, top_k)

    def _bfs_expand(self, seed: dict, seed_ids: set) -> dict:
        scores = {nid: (sc, "direct match") for nid, sc in seed.items()}
        queue  = deque((nid, sc, 0, "direct match") for nid, sc in seed.items() if sc > 0)
        visited = set()
        while queue:
            nid, sc, depth, _prov = queue.popleft()
            if depth >= BFS_MAX_DEPTH or nid in visited:
                continue
            visited.add(nid)
            for nbr, etype, decay in self.adjacency.get(nid, []):
                nbr_sc = sc * decay
                if nbr_sc < MIN_SCORE_THRESHOLD:
                    continue
                if nbr_sc > scores.get(nbr, (0, ""))[0]:
                    scores[nbr] = (nbr_sc, f"via {etype.value}")
                queue.append((nbr, nbr_sc, depth + 1, etype.value))
        return scores

    def _rank(self, scored, q_toks, top_k) -> list[SearchResult]:
        ranked = sorted(scored.items(), key=lambda x: x[1][0], reverse=True)[:top_k]
        results = []
        for nid, (sc, prov) in ranked:
            if sc <= 0:
                continue
            node    = self.nodes[nid]
            excerpt = self._excerpt(node, q_toks)
            results.append(SearchResult(node=node, score=sc, provenance=prov, excerpt=excerpt))
        return results
```

---

## 13. UI Component Hierarchy

### 13.1 `ui/app.py` — `App(tk.Tk)`

```
App
├── _build_header()         → Frame (bg=ACCENT)
│   ├── Label "⚖ Law Outline Search"   (FONT_TITLE)
│   └── Label  ← _status_var StringVar
├── _build_notebook()       → ttk.Notebook
│   ├── Tab 0: SearchTab    (search_tab.py)
│   ├── Tab 1: GraphTab     (graph_tab.py)
│   └── Tab 2: SetupTab     (setup_tab.py)
└── _auto_load()            → load DEFAULT_INDEX_PATH if exists
```

### 13.2 `ui/search_tab.py` — `SearchTab(ttk.Frame)`

```
SearchTab
├── _build_bar()        → Entry (textvariable=_q_var, trace → _on_change)
├── _build_canvas()     → Canvas + Scrollbar + inner Frame
├── _on_change()        → after(DEBOUNCE_MS, _run_search)
├── _run_search()       → engine.search(q) → _render_results()
└── _render_results()   → clears canvas, calls cards.SectionCard / CaseCard per result
```

### 13.3 `ui/graph_tab.py` — `GraphTab(ttk.Frame)`

```
GraphTab
├── Left: Canvas — keyword network graph
│   ├── Nodes (ovals) sized by frequency, clickable
│   └── Edges (lines) between co-occurring keywords
├── Right: Detail panel
│   ├── Section list (clickable, filtered by selected keyword)
│   └── Content viewer (markdown-rendered section content)
```

### 13.4 `ui/setup_tab.py` — `SetupTab(ttk.Frame)`

```
SetupTab
├── Directory row       → Entry + Browse button (directory picker)
├── API Key row          → Entry (show="•")
├── Index path row       → Entry + Change button
├── Buttons row          → "⚡ Index Outline"  +  "📂 Load Saved Index"
├── Progress label       ← _prog_var StringVar
└── ttk.Progressbar      ← _pbar.configure(value=pct)
```

`_start_indexing()` — validates inputs, spins up `threading.Thread(target=_index_worker)`

`_index_worker(dir_path, api_key)` — runs all passes (0a → 0b → 0c → 1 → 2 → 3 → 4), emits progress via `self.app.after(0, ...)`, calls `app.on_index_loaded(graph)` on completion.

### 13.5 `ui/cards.py`

#### `SectionCard(tk.Frame)`

```
SectionCard
├── Header: level-prefix + title  (fg=RED)
├── Keyword chips row              (fg=TEAL)
├── Excerpt label                  (fg=#b8b8cc)
├── Summary label, italic          (fg=GOLD)
├── Provenance label               (fg=MUTED, italic)
└── Toggle button "▼ Show full section"
    └── On expand: ScrolledText (content) + Rules label (fg=TEAL)
```

#### `CaseCard(tk.Frame)`

```
CaseCard
├── Header: "⚖ {name}"             (fg=PURPLE, border=PURPLE if conf≥70, RED dashed if <70)
├── Citation + court + year row     (fg=MUTED)
├── Holding label                   (fg=TEAL)
├── Provenance label                (fg=GOLD, e.g. "via CITED_IN")
├── Confidence badge                (green if ≥70, red + "verify independently" if <70)
└── Discrepancy banner (if any)     (bg=#2a0a0a, fg=RED)
```

---

## 14. Threading Model

- All indexing passes run in a single **daemon thread** spawned by `SetupTab._index_worker`.
- Progress updates use `self.app.after(0, lambda: ...)` to marshal UI changes back to the main thread.
- The worker thread calls `progress_cb(message, pct_float)` which updates the `StringVar` and `Progressbar`.
- On error, the thread posts a `messagebox.showerror` via `self.app.after(0, ...)`, re-enables the Index button, and resets the progress bar to 0.

---

## 15. Error Handling

| Scenario | Behaviour |
|---|---|
| DeepSeek returns malformed JSON | `safe_parse_json` returns `{}` — node gets empty metadata, no crash |
| Edge builder returns unknown node id | Silently skip that edge |
| Case regex matches a false positive | DeepSeek returns confidence <40, gets ⚠ badge |
| Directory not found at load time | `messagebox.showerror`, no state change |
| API key invalid (401) | "Invalid API key. Check your DeepSeek API key and try again." |
| Rate limited (429) | "Rate limited by DeepSeek. Wait a minute and try again." |
| Insufficient credits (402) | "DeepSeek account has insufficient credits." |
| Network error | "Could not reach DeepSeek API. Check your internet connection." |
| Non-MD file fails to convert | Skip that file, log warning, continue with remaining files |
| Combined outline too large | Truncate proportionally across files at MAX_COMBINED_OUTLINE_CHARS |
| Very large merged outline (>500 sections) | No change — passes are sequential, just slower |

---

## 16. `outline_index.json` — Full Schema

```json
{
  "outline_file": "/path/to/outline/directory",
  "created_at":   "2026-05-07T14:30:00Z",
  "sections": [
    {
      "id":          "uuid4-string",
      "type":        "section",
      "title":       "Proximate Cause",
      "level":       3,
      "content":     "...",
      "parent_id":   "uuid4-string-of-parent",
      "keywords":    ["foreseeability", "but-for"],
      "concepts":    ["causation"],
      "rules":       ["Palsgraf foreseeability test"],
      "summary":     "Limits liability to foreseeable consequences.",
      "issue_flags": ["commonly tested"]
    }
  ],
  "cases": [
    {
      "id":                  "uuid4-string",
      "type":                "case",
      "name":                "Palsgraf v. Long Island R.R. Co.",
      "citation":            "248 N.Y. 339 (1928)",
      "court":               "Court of Appeals of New York",
      "year":                1928,
      "holding":             "Duty owed only to plaintiffs within foreseeable zone of danger.",
      "rule":                "Foreseeable plaintiff test.",
      "status":              "good law",
      "confidence":          97,
      "outline_description": "...raw context from outline...",
      "discrepancy":         null
    }
  ],
  "edges": [
    { "from_id": "uuid-a", "to_id": "uuid-b", "type": "PARENT_OF",  "weight": 1.0 },
    { "from_id": "uuid-c", "to_id": "uuid-a", "type": "CITED_IN",   "weight": 1.0 },
    { "from_id": "uuid-b", "to_id": "uuid-d", "type": "RELATED_TO", "weight": 1.0 }
  ]
}
```

---

## 17. Implementation Sequence

Build in this order — each step has no dependency on later steps.

1. `config.py` — constants only, no imports from this project
2. `models.py` — dataclasses + enums
3. `prompts.py` — string templates (all 7 prompt groups), no logic
4. `parser.py` — imports `models`, `prompts`; heading splitter + normalize + case regex
5. `combiner.py` — imports `prompts`, `config`; directory scan + file convert + merge
6. `graph.py` — imports `models`; test round-trip save/load
7. `indexer.py` — imports `models`, `prompts`, `config`
8. `case_verifier.py` — imports `parser`, `models`, `prompts`, `config`
9. `edge_builder.py` — imports `models`, `prompts`, `config`
10. `search.py` — imports `models`, `config`
11. `ui/cards.py` — pure UI, imports `models`, `config`
12. `ui/search_tab.py` — imports `search`, `cards`, `config`
13. `ui/graph_tab.py` — imports `models`, `config`
14. `ui/setup_tab.py` — imports `combiner`, `indexer`, `case_verifier`, `edge_builder`, `graph`, `parser`
15. `ui/app.py` — assembles all three tabs
16. `main.py` — one-liner entry point

---

## 18. `requirements.txt`

```
openai>=1.0.0
markdown>=3.0.0
tkinterweb>=4.0.0
```

Install:

```bash
pip install openai markdown tkinterweb
```
