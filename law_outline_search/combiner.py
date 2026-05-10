import os
import re
from typing import Callable, Optional

from openai import OpenAI

from config import DEEPSEEK_MODEL, MAX_COMBINED_OUTLINE_CHARS, THINKING_PASS0
from prompts import (
    CONVERT_SYSTEM, CONVERT_USER_PREFIX, CONVERT_USER_SUFFIX,
    MERGE_SYSTEM, MERGE_USER_PREFIX, MERGE_USER_SUFFIX,
)


# ── file type support ──────────────────────────────────────────────

DIRECT_READ_EXTENSIONS = {".md", ".txt", ".markdown"}
CONVERT_EXTENSIONS     = {".docx", ".pdf", ".rtf", ".html", ".htm", ".odt"}
SKIP_EXTENSIONS        = {".json", ".py", ".png", ".jpg", ".jpeg", ".gif",
                          ".exe", ".dmg", ".zip", ".tar", ".gz", ".dSYM"}
SKIP_PREFIXES          = {".", "_"}       # hidden files
SKIP_DIRS              = {"node_modules", ".git", "__pycache__", ".venv"}


def _should_skip(filename: str) -> bool:
    if not filename or filename[0] in SKIP_PREFIXES:
        return True
    ext = os.path.splitext(filename)[1].lower()
    return ext in SKIP_EXTENSIONS


# ── Pass 0a: Directory Scan ────────────────────────────────────────

def scan_directory(dir_path: str) -> list[tuple[str, str, str]]:
    """Walk directory, return list of (filename, extension, full_path)."""
    results = []
    for root, dirs, files in os.walk(dir_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in sorted(files):
            if _should_skip(f):
                continue
            ext = os.path.splitext(f)[1].lower()
            full_path = os.path.join(root, f)
            results.append((f, ext, full_path))
    return results


# ── Pass 0a: Convert non-MD files ──────────────────────────────────

def _extract_text(file_path: str, ext: str) -> Optional[str]:
    """Best-effort text extraction for non-MD files. Returns None if impossible."""
    ext = ext.lower()
    if ext in DIRECT_READ_EXTENSIONS:
        with open(file_path, encoding="utf-8", errors="replace") as fh:
            return fh.read()

    # Try raw read for binary formats — often contains readable text
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(5000)  # sample first 5K to check readability
            readable = sum(1 for c in text if c.isalpha() or c.isspace())
            if readable > len(text) * 0.6:
                with open(file_path, encoding="utf-8", errors="replace") as fh2:
                    return fh2.read()
    except Exception:
        pass
    return None


def convert_files(
    client: OpenAI,
    scanned: list[tuple[str, str, str]],
    progress_cb: Optional[Callable[[str, float], None]] = None,
) -> list[tuple[str, str]]:
    """Convert all files to markdown content. Returns [(filename, md_content), ...]."""
    result = []
    total = len(scanned)
    skipped = 0

    for i, (filename, ext, file_path) in enumerate(scanned):
        pct = int((i / max(total, 1)) * 10)
        if progress_cb:
            progress_cb(f"Pass 0a: [{i+1}/{total}] {filename}", pct)

        # Already markdown? Read directly
        if ext in DIRECT_READ_EXTENSIONS:
            try:
                with open(file_path, encoding="utf-8", errors="replace") as fh:
                    content = fh.read()
                result.append((filename, content))
            except Exception:
                skipped += 1
            continue

        # Try text extraction for convert-eligible formats
        raw = _extract_text(file_path, ext)
        if raw is None:
            skipped += 1
            continue

        # Convert via DeepSeek
        try:
            response = client.chat.completions.create(
                model=DEEPSEEK_MODEL,
                max_tokens=10000,

                extra_body={"thinking": {"type": "enabled"}},
                reasoning_effort=THINKING_PASS0,
                messages=[{
                    "role": "system",
                    "content": CONVERT_SYSTEM,
                }, {
                    "role": "user",
                    "content": CONVERT_USER_PREFIX + CONVERT_USER_SUFFIX.format(
                        filename=filename,
                        file_content=raw[:MAX_COMBINED_OUTLINE_CHARS],
                    )
                }]
            )
            md = response.choices[0].message.content.strip()
            md = re.sub(r'^```(?:md|markdown)?\s*\n?', '', md)
            md = re.sub(r'\n?```\s*$', '', md)
            result.append((filename, md))
        except Exception:
            # On API failure, use raw text as-is
            result.append((filename, raw))

    if skipped and progress_cb:
        progress_cb(f"Skipped {skipped} unreadable file(s)", -1)
    return result


# ── Pass 0b: Merge outlines ────────────────────────────────────────

def merge_outlines(
    client: OpenAI,
    files: list[tuple[str, str]],
    progress_cb: Optional[Callable[[str, float], None]] = None,
) -> str:
    """Combine multiple file contents into one coherent markdown outline."""
    if not files:
        return ""

    if progress_cb:
        progress_cb("Pass 0b: Merging outlines…", 10)

    # Build concatenated file text with labels
    parts = []
    for filename, content in files:
        parts.append(f"=== {filename} ===\n{content.strip()}\n")

    files_text = "\n".join(parts)

    # Truncate proportionally if too long
    if len(files_text) > MAX_COMBINED_OUTLINE_CHARS:
        ratio = MAX_COMBINED_OUTLINE_CHARS / len(files_text) * 0.95
        truncated = []
        for filename, content in files:
            limit = int(len(content) * ratio)
            truncated.append(
                f"=== {filename} ===\n{content[:limit].strip()}\n"
            )
        files_text = "\n".join(truncated)

    if progress_cb:
        progress_cb("Pass 0b: Sending merge request to DeepSeek…", 12)

    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        max_tokens=10000,
        extra_body={"thinking": {"type": "enabled"}},
        reasoning_effort=THINKING_PASS0,
        messages=[{
            "role": "system",
            "content": MERGE_SYSTEM,
        }, {
            "role": "user",
            "content": MERGE_USER_PREFIX + MERGE_USER_SUFFIX.format(
                files_text=files_text,
            )
        }]
    )

    merged = response.choices[0].message.content.strip()
    merged = re.sub(r'^```(?:md|markdown)?\s*\n?', '', merged)
    merged = re.sub(r'\n?```\s*$', '', merged)
    return merged
