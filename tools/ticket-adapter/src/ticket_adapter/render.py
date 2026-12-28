from __future__ import annotations

import markdown as md


def markdown_to_html(text: str) -> str:
    return md.markdown(text, extensions=["extra", "sane_lists"], output_format="html")
