from uuid import uuid4
from typing import Callable, Optional

from openai import OpenAI

from config import DEEPSEEK_MODEL, THINKING_PASS3
from models import SectionNode, CaseNode
from parser import extract_case_mentions
from prompts import CASE_SYSTEM, CASE_USER_PREFIX, CASE_USER_SUFFIX
from indexer import safe_parse_json


def extract_all_cases(sections: list[SectionNode]) -> list[tuple[str, str]]:
    seen = set()
    results = []
    for section in sections:
        for name, ctx in extract_case_mentions(section.content):
            key = name.lower().replace(" ", "")
            if key not in seen:
                seen.add(key)
                results.append((name, ctx))
    return results


def verify_cases(
    client: OpenAI,
    case_mentions: list[tuple[str, str]],
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> list[CaseNode]:
    nodes = []
    total = len(case_mentions)
    for i, (name, context) in enumerate(case_mentions):
        if progress_cb:
            progress_cb(i, total, name)
        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            max_tokens=10000,
            extra_body={"thinking": {"type": "enabled"}},
            reasoning_effort=THINKING_PASS3,
            messages=[
                {"role": "system", "content": CASE_SYSTEM},
                {"role": "user", "content": CASE_USER_PREFIX + CASE_USER_SUFFIX.format(
                    name=name,
                    outline_description=context,
                )}
            ]
        )
        msg = response.choices[0].message
        content = msg.content or ""
        data = safe_parse_json(content)
        if not data:
            rc = getattr(msg, "reasoning_content", None)
            if rc:
                data = safe_parse_json(rc)
        nodes.append(CaseNode(
            id=str(uuid4()),
            name=name,
            citation=data.get("citation", ""),
            court=data.get("court", ""),
            year=data.get("year"),
            holding=data.get("holding", ""),
            rule=data.get("rule", ""),
            status=data.get("status", "unknown"),
            confidence=int(data.get("confidence", 0)),
            outline_description=context,
            discrepancy=data.get("discrepancy"),
        ))
    return nodes
