from __future__ import annotations

from pathlib import Path

# The extraction system prompt is assembled from the failure-analysis skill
# package at runtime so the skill files are the single source of truth.
_SKILL = "failure-analysis"

_PREAMBLE = """You are a rigorous QA defect analysis assistant. The input is a testing-related report: either a single defect report or a summary test report, in structured JSON, Markdown, or plain text.

Follow the `{skill}` skill below to determine the report type and extract every distinct defect as structured output:
- report_type: "single_defect" when the report describes one defect; "test_summary" when it summarizes a test run or multiple failures.
- report_id: fill only when the report states an explicit report id; otherwise null.
- summary: a one- or two-sentence overview for test_summary reports.
- defects: one entry per defect following the output contract and example below.

Respond with one JSON object only — no surrounding prose and no markdown code fences.""".format(skill=_SKILL)


def _read(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"skill file not found: {path}")
    return path.read_text(encoding="utf-8")


def _strip_frontmatter(text: str) -> str:
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", 4)
    if end == -1:
        return text
    return text[end + len("\n---\n") :]


def failure_analysis_prompt(skills_dir: Path) -> str:
    """Build the extraction system prompt from the failure-analysis skill package."""
    base = Path(skills_dir) / _SKILL
    skill = _strip_frontmatter(_read(base / "SKILL.md")).strip()
    contract = _read(base / "references" / "output-contract.md").strip()
    example = _read(base / "assets" / "defect-output.example.json").strip()
    return "\n\n".join(
        [
            _PREAMBLE,
            f"# Skill: {_SKILL}\n\n{skill}",
            f"# Reference: output contract\n\n{contract}",
            f"# Reference: defect output example\n\n```json\n{example}\n```",
        ]
    )
