import re
from uuid import uuid4
from typing import Callable, Optional

from models import SectionNode, Edge, EdgeType
from prompts import (
    NORMALIZE_SYSTEM, NORMALIZE_USER_PREFIX, NORMALIZE_USER_SUFFIX,
)


# ── format detectors ──────────────────────────────────────────────

_ATX_RE   = re.compile(r"^(#{1,6})\s+(.+)", re.MULTILINE)
_UNDER_RE = re.compile(r"^(.+)\n([=-]{3,})\s*$", re.MULTILINE)
_BOLD_RE  = re.compile(r"^\*\*(.+?)\*\*$")
_BULLET_RE = re.compile(r"^(\s*)[-\*\+]\s+(.+)")
_ROMAN_RE  = re.compile(r"^(\s*)([IVX]+|[A-Z]|\d+)[\.\)]\s+(.+)")

# ── normalise any outline format into ATX #-headings ──────────────

def _normalise(text: str) -> str:
    """Detect the outline format and rewrite lines into #-style headings."""

    # 1. Already has ATX headings? Return as-is.
    if _ATX_RE.search(text):
        return text

    # 2. Underline headings?  "Title\n=====" → "# Title"
    if _UNDER_RE.search(text):
        def _under_replace(m):
            title = m.group(1).strip()
            marker = m.group(2)[0]  # = or -
            level = 1 if marker == "=" else 2
            return f"{'#' * level} {title}"
        return _UNDER_RE.sub(_under_replace, text)

    # 3. Bold-as-headings?  "**Torts**" on its own line → "# Torts"
    bold_lines = [l for l in text.splitlines() if _BOLD_RE.match(l.strip())]
    if len(bold_lines) >= 2:
        out = []
        for line in text.splitlines():
            m = _BOLD_RE.match(line.strip())
            if m:
                level = 1 if not line.startswith(" ") and not line.startswith("\t") else 2
                out.append(f"{'#' * level} {m.group(1)}")
            else:
                out.append(line)
        return "\n".join(out)

    # 4. Bulleted list hierarchy?  Indentation depth → heading level
    bullet_lines = [l for l in text.splitlines() if _BULLET_RE.match(l)]
    if len(bullet_lines) >= 2:
        out = []
        for line in text.splitlines():
            m = _BULLET_RE.match(line)
            if m:
                indent = len(m.group(1))
                level = min(1 + indent // 2, 6)
                out.append(f"{'#' * level} {m.group(2)}")
            else:
                out.append(line)
        return "\n".join(out)

    # 5. Roman / legal numbering?  "I. Torts", "  A. Negligence"
    roman_lines = [l for l in text.splitlines() if _ROMAN_RE.match(l)]
    if len(roman_lines) >= 2:
        out = []
        for line in text.splitlines():
            m = _ROMAN_RE.match(line)
            if m:
                indent = len(m.group(1))
                level = min(1 + indent // 2, 6)
                out.append(f"{'#' * level} {m.group(3)}")
            else:
                out.append(line)
        return "\n".join(out)

    # 6. Fallback: split on blank lines into top-level sections
    blocks = re.split(r"\n\s*\n", text)
    if len(blocks) >= 2:
        out_lines = []
        for block in blocks:
            block = block.strip()
            if not block:
                continue
            first_line = block.split("\n")[0].strip()
            title = first_line[:80]
            out_lines.append(f"# {title}")
            rest = block[len(first_line):].strip()
            if rest:
                out_lines.append(rest)
        return "\n".join(out_lines)

    return text


# ── Pass 0 — LLM normalization ────────────────────────────────────

def normalize_outline(
    client,                       # openai.OpenAI
    text: str,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """Use DeepSeek to convert any outline format into clean #-heading markdown."""
    if progress_cb:
        progress_cb("Normalizing outline format with DeepSeek…")

    # Skip LLM for small or already-clean outlines
    if len(text) < 200:
        return _normalise(text)

    try:
        response = client.chat.completions.create(
            model="deepseek-v4-pro",
            max_tokens=10000,
            extra_body={"thinking": {"type": "enabled"}},
            reasoning_effort="high",
            messages=[{
                "role": "system",
                "content": NORMALIZE_SYSTEM,
            }, {
                "role": "user",
                "content": NORMALIZE_USER_PREFIX + NORMALIZE_USER_SUFFIX.format(
                    outline_text=text,
                )
            }]
        )
        normalized = response.choices[0].message.content.strip()
        # Strip markdown code fences if the model wrapped the output
        normalized = re.sub(r'^```(?:md|markdown)?\s*\n?', '', normalized)
        normalized = re.sub(r'\n?```\s*$', '', normalized)
        return normalized
    except Exception:
        # Fallback to regex-based normalisation if LLM call fails
        return _normalise(text)


# ── main parser ───────────────────────────────────────────────────

def parse_outline(text: str) -> list[SectionNode]:
    """Parse any outline format into a list of hierarchical SectionNodes."""
    text = _normalise(text)

    sections = []
    current = None
    lines = []

    for line in text.splitlines():
        m = _ATX_RE.match(line)
        if m:
            if current is not None:
                current.content = "\n".join(lines).strip()
                sections.append(current)
            level = len(m.group(1))
            title = m.group(2).strip()
            current = SectionNode(id=str(uuid4()), title=title, level=level)
            lines = []
        else:
            lines.append(line)

    if current is not None:
        current.content = "\n".join(lines).strip()
        sections.append(current)

    # Assign parent_id by tracking level stack
    stack: list[SectionNode] = []
    for section in sections:
        while stack and stack[-1].level >= section.level:
            stack.pop()
        section.parent_id = stack[-1].id if stack else None
        stack.append(section)

    return sections


# ── case citation extraction ──────────────────────────────────────

def extract_case_mentions(text: str) -> list[tuple[str, str]]:
    CASE_RE = re.compile(
        r'\b([A-Z][\w\s,\.&]{2,40}?)\s+v\.\s+([A-Z][\w\s,\.&]{2,40}?)'
        r'(?=\s*[,;\(\n]|\s+\d|\s*$)',
        re.MULTILINE
    )

    results = []
    for m in CASE_RE.finditer(text):
        name = f"{m.group(1).strip()} v. {m.group(2).strip()}"
        start = max(0, m.start() - 50)
        end = min(len(text), m.end() + 50)
        context = text[start:end].replace("\n", " ")
        results.append((name, context))

    seen = set()
    unique = []
    for name, ctx in results:
        key = re.sub(r'\s+', ' ', name.lower())
        if key not in seen:
            seen.add(key)
            unique.append((name, ctx))
    return unique
