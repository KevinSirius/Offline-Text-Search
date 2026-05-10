import json
import dataclasses

from models import OutlineGraph, SectionNode, CaseNode, Edge, EdgeType, NodeType


def save(graph: OutlineGraph, path: str) -> None:
    payload = dataclasses.asdict(graph)
    # Convert enums to strings for JSON serialisation
    for s in payload.get("sections", []):
        s["type"] = s["type"].value if isinstance(s["type"], NodeType) else s["type"]
    for c in payload.get("cases", []):
        c["type"] = c["type"].value if isinstance(c["type"], NodeType) else c["type"]
    for e in payload.get("edges", []):
        e["type"] = e["type"].value if isinstance(e["type"], EdgeType) else e["type"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)


def load(path: str) -> OutlineGraph:
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    graph = OutlineGraph(
        outline_file=d.get("outline_file", ""),
        created_at=d.get("created_at", ""),
        sections=[SectionNode(**s) for s in d.get("sections", [])],
        cases=[CaseNode(**c) for c in d.get("cases", [])],
        edges=[Edge(**e) for e in d.get("edges", [])],
    )
    # Re-cast enums that were serialised as strings
    for e in graph.edges:
        e.type = EdgeType(e.type)
    for n in graph.sections:
        n.type = NodeType(n.type)
    for n in graph.cases:
        n.type = NodeType(n.type)
    return graph
