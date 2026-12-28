from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKC", title).lower()
    text = _NON_WORD.sub(" ", text)
    return _WS.sub(" ", text).strip()


def _tokens(text: str) -> set[str]:
    norm = normalize_title(text)
    tokens = set(re.findall(r"[a-z0-9]+", norm))
    cjk = "".join(ch for ch in norm if "\u4e00" <= ch <= "\u9fff")
    tokens.update(cjk)
    tokens.update(cjk[i : i + 2] for i in range(len(cjk) - 1))
    return tokens


def title_similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)
