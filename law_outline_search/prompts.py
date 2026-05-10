# --- Pass 0a — File-to-Markdown Conversion ---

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


# --- Pass 0b — Multi-file Outline Merge ---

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

---
"""

MERGE_USER_SUFFIX = """\
Files to merge:

{files_text}"""


# --- Pass 0c — Outline Normalization ---
# Converts any format (bullets, numbering, bold text, mixed) into clean #-headings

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


# --- Pass 2 — Section Extraction ---
# Prefix (constant instruction → cached after first call) + Suffix (variable per section)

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


# --- Pass 3 — Case Verification ---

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


# --- Pass 4 — Edge Builder ---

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
