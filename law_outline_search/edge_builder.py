import json
import re
from typing import Callable, Optional, Union

from openai import OpenAI

from config import DEEPSEEK_MODEL, MAX_EDGES_FROM_EDGE_BUILDER, THINKING_PASS4
from models import SectionNode, OutlineGraph, Edge, EdgeType
from prompts import EDGE_SYSTEM, EDGE_USER_PREFIX, EDGE_USER_SUFFIX


def build_structural_edges(sections: list[SectionNode]) -> list[Edge]:
    edges = []
    for section in sections:
        if section.parent_id:
            edges.append(Edge(
                from_id=section.parent_id, to_id=section.id,
                type=EdgeType.PARENT_OF,
            ))
            edges.append(Edge(
                from_id=section.id, to_id=section.parent_id,
                type=EdgeType.CHILD_OF,
            ))
    return edges


def safe_parse_json_array(text: Optional[str]) -> list:
    if not text:
        return []
    # Strip markdown fences
    text = re.sub(r'^```(?:json|markdown)?\s*\n?', '', text.strip())
    text = re.sub(r'\n?```\s*$', '', text)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        m = re.search(r'\[.*\]', text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group())
            except (json.JSONDecodeError, TypeError):
                pass
    return []


def build_cross_edges(
    client: OpenAI,
    graph: OutlineGraph,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> list[Edge]:
    sections_list = "\n".join(f"{s.id[:8]}: {s.title}" for s in graph.sections)
    cases_list = "\n".join(f"{c.id[:8]}: {c.name}" for c in graph.cases)

    if progress_cb:
        progress_cb("Building cross-doctrinal edges with DeepSeek…")

    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        max_tokens=10000,
        extra_body={"thinking": {"type": "enabled"}},
        reasoning_effort=THINKING_PASS4,
        messages=[
            {"role": "system", "content": EDGE_SYSTEM},
            {"role": "user", "content": EDGE_USER_PREFIX + EDGE_USER_SUFFIX.format(
                sections_list=sections_list,
                cases_list=cases_list,
                max_edges=MAX_EDGES_FROM_EDGE_BUILDER,
            )}
        ]
    )
    msg = response.choices[0].message
    content = msg.content or ""
    raw = safe_parse_json_array(content)
    if not raw:
        rc = getattr(msg, "reasoning_content", None)
        if rc:
            raw = safe_parse_json_array(rc)

    lookup = {n.id[:8]: n.id for n in graph.sections + graph.cases}

    edges = []
    for item in raw:
        from_id = lookup.get(item.get("from", ""))
        to_id = lookup.get(item.get("to", ""))
        etype = item.get("type", "")
        if from_id and to_id and etype in EdgeType.__members__:
            edges.append(Edge(from_id=from_id, to_id=to_id, type=EdgeType[etype]))
    return edges
