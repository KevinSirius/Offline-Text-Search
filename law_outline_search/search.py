import math
import re
from collections import defaultdict, deque

from config import (
    BFS_MAX_DEPTH, MIN_SCORE_THRESHOLD, DEFAULT_TOP_K,
    W_TITLE, W_KEYWORDS, W_RULES, W_CONCEPTS, W_SUMMARY, W_CONTENT,
)
from models import SectionNode, CaseNode, OutlineGraph, EdgeType, SearchResult


def _tok(text: str) -> list[str]:
    return re.findall(r"\b[\w'-]+\b", text.lower())


class SearchEngine:
    def __init__(self, graph: OutlineGraph):
        self.nodes = {n.id: n for n in graph.sections + graph.cases}
        self.adjacency = self._build_adj(graph.edges)
        self._inv = self._build_tfidf(graph)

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
            for tok in _tok(node.title):
                tf[tok] += W_TITLE
            if isinstance(node, SectionNode):
                for kw in node.keywords:
                    for t in _tok(kw):
                        tf[t] += W_KEYWORDS
                for rl in node.rules:
                    for t in _tok(rl):
                        tf[t] += W_RULES
                for co in node.concepts:
                    for t in _tok(co):
                        tf[t] += W_CONCEPTS
                for tok in _tok(node.summary):
                    tf[tok] += W_SUMMARY
                for tok in _tok(node.content):
                    tf[tok] += W_CONTENT
            else:
                for tok in _tok(node.holding + " " + node.rule):
                    tf[tok] += W_KEYWORDS
                for tok in _tok(node.citation + " " + node.court):
                    tf[tok] += W_SUMMARY
            for tok, weight in tf.items():
                inv[tok].append((node.id, weight))
        self._df = {tok: len(postings) for tok, postings in inv.items()}
        self._N = len(self.nodes)
        return inv

    def search(self, query: str, top_k: int = DEFAULT_TOP_K) -> list[SearchResult]:
        q_toks = _tok(query)
        if not q_toks:
            return []
        seed = self._tfidf_score(q_toks)
        seed_ids = set(seed.keys())
        expanded = self._bfs_expand(seed, seed_ids)
        return self._rank(expanded, q_toks, top_k)

    def _tfidf_score(self, q_toks):
        scores = defaultdict(float)
        N = self._N
        for qt in q_toks:
            for node_id, wtf in self._inv.get(qt, []):
                df = self._df[qt]
                idf = math.log((N + 1) / (df + 1)) + 1
                scores[node_id] += wtf * idf
            if len(qt) >= 4:
                for tok, postings in self._inv.items():
                    if tok != qt and (qt in tok or tok in qt):
                        df = len(postings)
                        idf = math.log((N + 1) / (df + 1)) + 1
                        for node_id, wtf in postings:
                            scores[node_id] += wtf * idf * 0.45
        return scores

    def _bfs_expand(self, seed: dict, seed_ids: set) -> dict:
        scores = {nid: (sc, "direct match") for nid, sc in seed.items()}
        queue = deque((nid, sc, 0, "direct match") for nid, sc in seed.items() if sc > 0)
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
            node = self.nodes[nid]
            # Skip empty shell sections (heading with no content)
            if isinstance(node, SectionNode) and not node.content.strip():
                continue
            excerpt = self._excerpt(node, q_toks)
            results.append(SearchResult(node=node, score=sc, provenance=prov, excerpt=excerpt))
        return results

    def _excerpt(self, node, q_toks, max_len=220) -> str:
        text = getattr(node, "content", "") or getattr(node, "holding", "")
        sentences = re.split(r'(?<=[.!?])\s+|\n', text)
        best, best_sc = "", -1
        for s in sentences:
            sc = sum(1 for t in q_toks if t in s.lower())
            if sc > best_sc:
                best_sc, best = sc, s
        snip = best[:max_len]
        return snip + ("…" if len(best) > max_len else "")
