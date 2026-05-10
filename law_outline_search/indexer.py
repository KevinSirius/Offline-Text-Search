import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Callable, Optional

from openai import OpenAI

from config import DEEPSEEK_MODEL, MAX_SECTION_CONTENT_CHARS, THINKING_PASS2
from models import SectionNode
from prompts import SECTION_SYSTEM, SECTION_USER_PREFIX, SECTION_USER_SUFFIX

PARALLEL_WORKERS = 8


def safe_parse_json(text: Optional[str]) -> dict:
    """Parse JSON from LLM output, handling thinking-mode artifacts."""
    if not text:
        return {}
    text = re.sub(r'^```(?:json|markdown)?\s*\n?', '', text.strip())
    text = re.sub(r'\n?```\s*$', '', text)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        pass
    m = re.search(r'\{.*\}', text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except (json.JSONDecodeError, TypeError):
            pass
    return {}


def _enrich_one(
    client: OpenAI,
    section: SectionNode,
    idx: int,
) -> tuple[int, dict]:
    """Enrich a single section. Returns (index, parsed_data). Thread-safe."""
    if not section.content.strip():
        return (idx, {})

    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        max_tokens=10000,
        extra_body={"thinking": {"type": "enabled"}},
        reasoning_effort=THINKING_PASS2,
        messages=[
            {"role": "system", "content": SECTION_SYSTEM},
            {"role": "user", "content": SECTION_USER_PREFIX + SECTION_USER_SUFFIX.format(
                title=section.title,
                content=section.content[:MAX_SECTION_CONTENT_CHARS],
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
    return (idx, data)


def enrich_sections(
    client: OpenAI,
    sections: list[SectionNode],
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> None:
    """Enrich all sections in parallel using a thread pool."""
    total = len(sections)
    to_process = [
        (i, s) for i, s in enumerate(sections) if s.content.strip()
    ]
    done = 0
    lock = Lock()

    if progress_cb:
        progress_cb(done, total, "Starting…")

    with ThreadPoolExecutor(max_workers=PARALLEL_WORKERS) as pool:
        futures = {
            pool.submit(_enrich_one, client, section, idx): (idx, section)
            for idx, section in to_process
        }
        for future in as_completed(futures):
            try:
                idx, data = future.result()
            except Exception:
                # Single section failure shouldn't kill the whole pass
                idx, data = futures[future][0], {}

            section = sections[idx]
            section.keywords = data.get("keywords", [])
            section.concepts = data.get("concepts", [])
            section.rules = data.get("rules", [])
            section.summary = data.get("summary", "")
            section.issue_flags = data.get("issue_flags", [])

            with lock:
                done += 1
                if progress_cb:
                    progress_cb(done, total, section.title)

    if progress_cb:
        progress_cb(done, total, "Pass 2 complete")
