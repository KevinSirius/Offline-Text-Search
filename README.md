# ⚖ Law Outline Search

A desktop tool that helps law students rapidly match exam fact patterns to their outline during open-notes exams. Index your outline **before** the exam using DeepSeek, then search it **fully offline** during the exam.

## High-Level Design

### Two phases

| Phase | When | Network | What happens |
|---|---|---|---|
| **Index** | Before exam | Internet required | Reads outline files, builds a knowledge graph, saves `law_outline_index.json` |
| **Search** | During exam | Fully offline | Loads the saved index, instant keyword search with graph traversal |

### Indexing pipeline (5+ passes)

```
Outline directory
  │
  ├── Pass 0a  Scan directory, convert .docx/.pdf/.rtf to markdown (DeepSeek)
  ├── Pass 0b  Merge multiple files into one coherent outline (DeepSeek)
  ├── Pass 0c  Normalize to clean #-heading hierarchy (DeepSeek)
  │
  ├── Pass 1   Parse markdown → section tree with parent/child links
  ├── Pass 2   Extract keywords, concepts, rules per section (DeepSeek, parallel)
  ├── Pass 3   Verify case citations with confidence scores (DeepSeek)
  ├── Pass 4   Build cross-doctrinal edges — RELATED_TO, DEFENSE_OF, PREREQ_OF (DeepSeek)
  │
  ▼
  outline_index.json  (DAG: sections + cases + typed edges)
```

### Search

- **TF-IDF** with weighted fields (title ×6, keywords ×5, rules ×3, concepts ×2.5)
- **BFS graph traversal** (depth 2) with edge-type decay rates
- **Result provenance** tracks which edge type brought each result (via CITED_IN, via RELATED_TO)

### Architecture

```
Electron App (main.js + renderer)
  │  spawns & communicates via HTTP
  ▼
Python Flask Server (server.py :8765)
  │  uses
  ▼
Search Engine + Indexer (config, models, search, indexer, combiner, …)
```

## Quick Start

### Prerequisites

- Python 3.12+ with tkinter support
- Node.js 22+
- A [DeepSeek API key](https://platform.deepseek.com)

### Install

```bash
cd law_outline_search

# Python backend
python3 -m venv .venv
.venv/bin/pip install flask openai

# Electron frontend
cd electron
npm install
cd ..
```

### Run

```bash
# From the law_outline_search directory
cd electron && npx electron .
```

Or run just the backend (for development):

```bash
.venv/bin/python3 server.py
# → http://localhost:8765
```

### Usage

1. Go to the **Setup** tab
2. Select your outline directory (supports `.md`, `.txt`, `.docx`, `.pdf`, `.html`)
3. Paste your DeepSeek API key
4. Click **⚡ Index Outline** — wait for the progress bar to complete
5. Switch to the **Search** tab and type keywords from your exam question
6. Click keyword nodes in the graph to jump to specific sections
7. Use the **List** tab to browse all sections

### Offline exam mode

Once indexed, you only need the saved `law_outline_index.json` file. No API key, no network. Click **📂 Load Saved Index** on the Setup tab.

## Project Structure

```
law_outline_search/
├── server.py             # Flask API server
├── config.py             # Weights, thresholds, colors, model config
├── models.py             # SectionNode, CaseNode, Edge, OutlineGraph
├── prompts.py            # All DeepSeek prompt templates
├── combiner.py           # Pass 0: multi-file scan, convert, merge
├── parser.py             # Pass 1: markdown parser + normalize
├── indexer.py            # Pass 2: parallel keyword extraction
├── case_verifier.py      # Pass 3: case citation verification
├── edge_builder.py       # Pass 4: cross-doctrinal edge builder
├── graph.py              # Save/load outline_index.json
├── search.py             # TF-IDF + BFS search engine
├── electron/
│   ├── main.js           # Electron main process
│   ├── preload.js        # Context bridge
│   └── renderer/
│       ├── index.html    # Three-tab UI
│       ├── style.css     # Dark theme
│       └── app.js        # Frontend logic
├── ui/                   # (Legacy tkinter UI — replaced by Electron)
└── requirements.txt
```
