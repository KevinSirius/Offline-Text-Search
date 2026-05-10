"""Flask API server for Law Outline Search — Electron backend."""

import os
import sys
import json
import threading
from datetime import datetime, timezone

from flask import Flask, request, jsonify
from openai import OpenAI

# Ensure local imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import DEEPSEEK_BASE_URL, DEFAULT_INDEX_PATH
from models import OutlineGraph
from combiner import scan_directory, convert_files, merge_outlines
from parser import parse_outline, normalize_outline
from indexer import enrich_sections
from case_verifier import extract_all_cases, verify_cases
from edge_builder import build_structural_edges, build_cross_edges
from graph import save as save_graph, load as load_graph
from search import SearchEngine

app = Flask(__name__)


def _expand_path(p: str) -> str:
    if p.startswith("~"):
        p = os.path.expanduser(p)
    return p

# ── Global state ───────────────────────────────────────────────────
_state = {
    "graph": None,
    "engine": None,
    "indexing": False,
    "progress_msg": "Ready",
    "progress_pct": 0,
    "error": None,
}
_lock = threading.Lock()


def _update_progress(msg: str, pct: float):
    with _lock:
        _state["progress_msg"] = msg
        _state["progress_pct"] = pct


# ── Health ─────────────────────────────────────────────────────────

@app.route("/api/status")
def api_status():
    g = _state["graph"]
    return jsonify({
        "loaded": g is not None,
        "sections": len(g.sections) if g else 0,
        "cases": len(g.cases) if g else 0,
        "edges": len(g.edges) if g else 0,
        "outline_file": g.outline_file if g else "",
        "indexing": _state["indexing"],
        "progress_msg": _state["progress_msg"],
        "progress_pct": _state["progress_pct"],
        "error": _state["error"],
    })


# ── Indexing ───────────────────────────────────────────────────────

@app.route("/api/index", methods=["POST"])
def api_index():
    if _state["indexing"]:
        return jsonify({"error": "Indexing already in progress"}), 409

    data = request.json
    dir_path = _expand_path((data.get("directory") or "").strip())
    api_key = (data.get("api_key") or "").strip()
    index_path = (data.get("index_path") or DEFAULT_INDEX_PATH).strip()

    if not dir_path or not os.path.isdir(dir_path):
        return jsonify({"error": "Invalid directory path"}), 400
    if not api_key:
        return jsonify({"error": "API key required"}), 400

    with _lock:
        _state["indexing"] = True
        _state["error"] = None
        _state["progress_msg"] = "Starting…"
        _state["progress_pct"] = 0

    thread = threading.Thread(
        target=_run_indexing, args=(dir_path, api_key, index_path),
        daemon=True,
    )
    thread.start()
    return jsonify({"ok": True})


@app.route("/api/index/progress")
def api_index_progress():
    return jsonify({
        "indexing": _state["indexing"],
        "msg": _state["progress_msg"],
        "pct": _state["progress_pct"],
        "error": _state["error"],
    })


def _run_indexing(dir_path: str, api_key: str, index_path: str):
    try:
        client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)

        # Pass 0a: Scan & convert
        _update_progress("Scanning directory…", 0)
        scanned = scan_directory(dir_path)
        if not scanned:
            raise ValueError("No readable files found in directory")

        files = convert_files(client, scanned)
        _update_progress(f"Loaded {len(files)} file(s)", 5)

        # Pass 0b: Merge
        if len(files) > 1:
            text = merge_outlines(client, files)
            _update_progress(f"Merged {len(files)} files", 12)
        else:
            text = files[0][1]

        # Pass 0c: Normalize
        _update_progress("Normalizing outline format…", 14)
        text = normalize_outline(client, text)
        _update_progress("Outline normalized", 18)

        # Pass 1: Parse
        _update_progress("Parsing outline structure…", 20)
        sections = parse_outline(text)
        _update_progress(f"Parsed {len(sections)} sections", 22)

        # Pass 2: Enrich (with progress)
        total = len(sections)

        def pass2_cb(done, total_s, title):
            pct = 22 + int((done / max(total_s, 1)) * 28)
            _update_progress(f"Extracting keywords [{done}/{total_s}] — {title}", pct)

        enrich_sections(client, sections, progress_cb=pass2_cb)
        _update_progress(f"Enriched {len(sections)} sections", 50)

        # Pass 3: Verify cases
        _update_progress("Scanning for cases…", 52)
        case_mentions = extract_all_cases(sections)

        def pass3_cb(i, total_c, name):
            pct = 52 + int((i / max(total_c, 1)) * 18)
            _update_progress(f"Verifying cases [{i+1}/{total_c}] — {name}", pct)

        cases = verify_cases(client, case_mentions, progress_cb=pass3_cb)
        _update_progress(f"Verified {len(cases)} cases", 70)

        # Structural edges
        _update_progress("Building edges…", 72)
        structural_edges = build_structural_edges(sections)

        graph = OutlineGraph(
            outline_file=dir_path,
            created_at=datetime.now(timezone.utc).isoformat(),
            sections=sections,
            cases=cases,
            edges=list(structural_edges),
        )

        # Pass 4: Cross edges
        _update_progress("Building cross-doctrinal edges…", 75)
        cross_edges = build_cross_edges(client, graph)
        graph.edges.extend(cross_edges)
        _update_progress(f"Built {len(cross_edges)} cross-edges", 85)

        # Save & load
        _update_progress("Saving index…", 90)
        save_graph(graph, index_path)
        engine = SearchEngine(graph)

        with _lock:
            _state["graph"] = graph
            _state["engine"] = engine
            _state["indexing"] = False
            _state["progress_msg"] = (
                f"Done — {len(graph.sections)} sections, "
                f"{len(graph.cases)} cases, {len(graph.edges)} edges"
            )
            _state["progress_pct"] = 100

    except Exception as e:
        with _lock:
            _state["indexing"] = False
            _state["error"] = str(e)
            _state["progress_msg"] = f"Error: {e}"


# ── Search ─────────────────────────────────────────────────────────

@app.route("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if not q or _state["engine"] is None:
        return jsonify({"results": []})

    results = _state["engine"].search(q)
    out = []
    for r in results:
        node = r.node
        entry = {
            "id": node.id,
            "title": node.title if hasattr(node, "title") else node.name,
            "type": "section" if hasattr(node, "level") else "case",
            "score": round(r.score, 1),
            "provenance": r.provenance,
            "excerpt": r.excerpt,
        }
        if hasattr(node, "level"):
            entry["level"] = node.level
            entry["keywords"] = node.keywords
            entry["concepts"] = node.concepts
            entry["rules"] = node.rules
            entry["summary"] = node.summary
            entry["content"] = node.content
        else:
            entry["citation"] = node.citation
            entry["court"] = node.court
            entry["year"] = node.year
            entry["holding"] = node.holding
            entry["confidence"] = node.confidence
            entry["discrepancy"] = node.discrepancy
        out.append(entry)
    return jsonify({"results": out})


# ── Graph data ─────────────────────────────────────────────────────

@app.route("/api/graph")
def api_graph():
    if _state["graph"] is None:
        return jsonify({"nodes": [], "edges": []})

    from collections import defaultdict
    kw_sections = defaultdict(list)
    for s in _state["graph"].sections:
        for kw in s.keywords:
            kw_sections[kw.lower()].append(s.id)

    # Filter to keywords in ≥2 sections
    keywords = sorted(
        [(kw, len(sids)) for kw, sids in kw_sections.items() if len(sids) >= 2],
        key=lambda x: -x[1],
    )[:80]

    node_list = [{"id": kw, "label": kw, "size": freq} for kw, freq in keywords]
    kw_set = {kw for kw, _ in keywords}

    # Build edges between co-occurring keywords
    section_kws = defaultdict(set)
    for s in _state["graph"].sections:
        section_kws[s.id] = {k.lower() for k in s.keywords}

    edge_weights = defaultdict(int)
    for s_kws in section_kws.values():
        relevant = s_kws & kw_set
        for a in relevant:
            for b in relevant:
                if a < b:
                    edge_weights[(a, b)] += 1

    edge_list = [
        {"from": a, "to": b, "weight": w}
        for (a, b), w in sorted(edge_weights.items(), key=lambda x: -x[1])[:300]
    ]

    return jsonify({"nodes": node_list, "edges": edge_list})


# ── Section content ────────────────────────────────────────────────

@app.route("/api/section/<section_id>")
def api_section(section_id):
    if _state["graph"] is None:
        return jsonify({"error": "No index loaded"}), 404
    for s in _state["graph"].sections:
        if s.id == section_id:
            return jsonify({
                "id": s.id,
                "title": s.title,
                "level": s.level,
                "content": s.content,
                "keywords": s.keywords,
                "concepts": s.concepts,
                "rules": s.rules,
                "summary": s.summary,
            })
    return jsonify({"error": "Section not found"}), 404

@app.route("/api/sections/by-keyword")
def api_sections_by_keyword():
    kw = (request.args.get("kw") or "").strip().lower()
    if not kw or _state["graph"] is None:
        return jsonify({"sections": []})

    matching = []
    for s in _state["graph"].sections:
        if any(kw in k.lower() for k in s.keywords):
            matching.append({
                "id": s.id,
                "title": s.title,
                "level": s.level,
                "keywords": s.keywords[:8],
            })
    return jsonify({"sections": matching[:12]})


# ── Load saved index ───────────────────────────────────────────────

@app.route("/api/load", methods=["POST"])
def api_load():
    data = request.json
    path = _expand_path((data.get("path") or DEFAULT_INDEX_PATH).strip())
    if not os.path.exists(path):
        return jsonify({"error": f"File not found: {path}"}), 404
    try:
        graph = load_graph(path)
        engine = SearchEngine(graph)
        with _lock:
            _state["graph"] = graph
            _state["engine"] = engine
            _state["error"] = None
        return jsonify({
            "ok": True,
            "sections": len(graph.sections),
            "cases": len(graph.cases),
            "edges": len(graph.edges),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Main ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"Law Outline Search server on http://localhost:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
