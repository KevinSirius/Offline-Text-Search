from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Optional, Union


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


@dataclass
class SectionNode:
    id:          str
    type:        NodeType        = NodeType.SECTION
    title:       str             = ""
    level:       int             = 1          # heading depth 1-6
    content:     str             = ""
    parent_id:   Optional[str]  = None       # set during parsing
    # Filled by Pass 2 (Claude Haiku)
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
    # Filled by Pass 3 (Claude Sonnet)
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


@dataclass
class SearchResult:
    node:       Union[SectionNode, CaseNode]
    score:      float
    provenance: str   # e.g. "direct match", "via CITED_IN", "via RELATED_TO"
    excerpt:    str   # most relevant sentence snippet
