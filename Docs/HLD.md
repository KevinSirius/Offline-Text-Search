# Law Outline Search — High Level Design

## Overview

A two-phase desktop tool that helps law students rapidly match exam fact patterns to their outline during open-notes exams. The student indexes their outline **before** the exam using Claude (requires internet), then searches it **fully offline** during the exam.

> **Core insight:** A law outline is a knowledge graph, not a flat list. Sections have hierarchy from headings, cross-doctrinal relationships (e.g. battery → consent defense → contract law), and cases that anchor multiple doctrines simultaneously. A flat keyword search misses these connections. A DAG captures them explicitly — which is exactly what issue spotting in law exams demands.

---

## System Architecture

### Two Phases

**Phase 1 — Indexing** *(before the exam, requires internet + Anthropic API)*  
The student loads their `.md` or `.txt` outline, enters their API key, and runs the indexer. Four passes build the knowledge graph and save it locally as `outline_index.json`.

**Phase 2 — Search** *(during the exam, fully offline)*  
The student opens the app, loads the saved index, and types keywords from the exam question. Results are ranked and displayed instantly with no API calls.

---

## Phase 1: Four-Pass Indexing Pipeline

### Pass 1 · Section Parser
- Split outline by `#` markdown headings
- Assign each section a unique ID, heading level, and parent reference
- Output: flat list of **section nodes** with title, level, content

### Pass 2 · Claude Haiku — Per-Section Extraction
For each section node, call Claude Haiku to extract structured metadata:
- `keywords` — 6–14 specific legal terms, case names, statutes, latin phrases
- `concepts` — 3–7 broader doctrines covered
- `rules` — specific legal tests and elements (e.g. *res ipsa loquitur*, strict scrutiny, but-for causation)
- `summary` — one-sentence plain English description
- `issue_flags` — signals that this section is commonly tested

Output: **enriched section nodes**

### Pass 3 · Case Verifier — Claude Sonnet ✦ new
This pass treats cited cases as first-class nodes in the graph.

**Extraction step:** Regex scan across all section content for case citations matching patterns like `X v. Y`.

**Verification step:** For each unique case found, call Claude Sonnet (more reliable for factual recall than Haiku) to verify:
- Correct citation and reporter
- Court and year
- Actual holding
- Legal rule established
- Current status (good law / overruled / limited)
- Confidence score (0–100%)

**Discrepancy detection:** Claude compares its verified holding against what the outline says about the case. Any mismatch is flagged as a `discrepancy` and surfaced prominently in the UI.

> **Important caveat:** Claude's training has a knowledge cutoff. Very recent cases (2024–2025) will reliably receive low confidence scores. The app flags these with a ⚠ warning and instructs the student to verify independently.

Output: **case nodes** with citation, holding, rule, status, confidence; **discrepancy flags**

### Pass 4 · Edge Builder — Claude Sonnet ✦ new
Claude reads the full list of section and case node titles and emits typed edges between them:

| Edge Type | Description | Search Decay |
|---|---|---|
| `PARENT_OF` / `CHILD_OF` | Heading hierarchy (free from structure) | ×0.80 / ×0.65 |
| `RELATED_TO` | Cross-doctrinal connection (bidirectional) | ×0.50 |
| `DEFENSE_OF` | Defense applicable to a claim | ×0.60 |
| `PREREQ_OF` | Conceptual prerequisite | ×0.45 |
| `CITED_IN` | Case cited within a section | ×0.70 |
| `ESTABLISHES` | Case establishes a legal rule | ×0.70 |
| `OVERRULED_BY` | Later case overrules earlier one | ×0.55 |

Output: **full DAG** saved to `outline_index.json`

---

## Knowledge Graph: Node Schema

### Section Node
```json
{
  "id": "uuid",
  "type": "section",
  "title": "Proximate Cause",
  "level": 3,
  "content": "...",
  "keywords": ["foreseeability", "but-for", "NESS test"],
  "concepts": ["causation", "scope of liability"],
  "rules": ["Palsgraf foreseeability test", "Polemis direct consequences"],
  "summary": "Limits liability to foreseeable consequences of the defendant's breach.",
  "issue_flags": ["commonly tested", "Cardozo vs Andrews split"]
}
```

### Case Node
```json
{
  "id": "uuid",
  "type": "case",
  "name": "Palsgraf v. Long Island R.R. Co.",
  "citation": "248 N.Y. 339 (1928)",
  "court": "Court of Appeals of New York",
  "year": 1928,
  "holding": "Duty is owed only to plaintiffs within the foreseeable zone of danger.",
  "rule": "Foreseeable plaintiff test for negligence duty analysis.",
  "status": "good law",
  "confidence": 97,
  "outline_description": "...",
  "discrepancy": null
}
```

### Edge Schema
```json
{
  "from_id": "section-uuid",
  "to_id": "case-uuid",
  "type": "CITED_IN",
  "weight": 1.0
}
```

---

## Phase 2: Offline Search Algorithm

### Step 1 — TF-IDF Seed Scoring
- Tokenize query into terms
- Score all nodes (section + case) using weighted TF-IDF over their indexed fields
- Title tokens weighted ×4, keywords ×3, concepts/rules ×2, body ×1
- Partial/substring matching applied at ×0.45 weight for terms ≥4 characters
- Output: top-k seed nodes ranked by score

### Step 2 — BFS Graph Traversal
- From each seed node, traverse edges up to depth 2
- Apply edge-type decay factor to neighbour scores
- Prevents over-expansion: score must exceed minimum threshold to include

### Step 3 — Rank & Merge
- Deduplicate nodes that appear via multiple paths (keep highest score)
- Sort by final aggregated score
- Annotate each result with its provenance edge (e.g. *via CITED_IN*, *via RELATED_TO*)

### Result Display
Each result card shows:
- Node type badge (Section vs. ⚖ Case)
- Title + score + provenance
- Keyword chips (for sections) or citation + court + year (for cases)
- Excerpt: most relevant sentence from the section body
- Summary (for sections) or holding (for cases) in gold italics
- Confidence badge + ⚠ warning if below 70% (for cases)
- "Show full section" expand toggle

---

## UI: Two-Tab Desktop App (Python + Tkinter)

### Search Tab *(primary during exam)*
- Large keyword input field — results update as you type (180ms debounce)
- Scrollable results panel with section cards and case cards styled differently
- Click to expand any result and read the full outline section
- Discrepancy banner shown at top if flagged cases are in results

### Setup Tab *(used before exam)*
- Browse for outline file (.md / .txt)
- Enter Anthropic API key (masked, also reads from `ANTHROPIC_API_KEY` env var)
- Configure index save path (default: `~/law_outline_index.json`)
- Progress bar and per-section status during indexing
- "Load Saved Index" button for exam day (no API key needed)

---

## Key Design Decisions

**Why DAG over flat TF-IDF?**  
Law exams test issue spotting — recognizing that one fact pattern simultaneously implicates battery, consent, and contract doctrine. Flat search returns sections that match keywords but has no concept of "what else to check." The DAG encodes those chains explicitly.

**Why Sonnet for cases, Haiku for sections?**  
Per-section extraction is high volume and low stakes — Haiku is fast and cheap. Case verification is low volume but high stakes; a wrong holding during an exam is catastrophic. Sonnet's superior factual recall is worth the cost for this step only.

**Why confidence scores?**  
Claude can and does misremember citations, especially for lesser-known or recent cases. Surfacing uncertainty explicitly is safer than false confidence. Anything below 70% gets a red dashed border and a mandatory "verify independently" label.

**Why save to JSON?**  
No dependencies during the exam — no database server, no network. A single JSON file can be loaded instantly and searched in memory.

---

## File Outputs

| File | Purpose |
|---|---|
| `law_outline_search.py` | Main application (single file, no install beyond Python + tkinter) |
| `outline_index.json` | Saved DAG index — the only file needed on exam day |
| `requirements.txt` | `anthropic` only (for indexing step) |

---

## Implementation Status

- [x] Phase 2 search app with flat TF-IDF (v0.1 complete)
- [ ] Pass 3: Case extraction regex + Claude Sonnet verification
- [ ] Pass 4: Cross-doctrinal edge builder
- [ ] Graph-aware BFS search replacing flat TF-IDF
- [ ] Case result cards with citation styling + confidence badges
- [ ] Discrepancy flag UI
- [ ] Setup instructions / README
