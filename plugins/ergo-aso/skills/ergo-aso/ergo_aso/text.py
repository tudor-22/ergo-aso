from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


TOKEN_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)


def normalize_text(value: str) -> str:
    return " ".join(TOKEN_RE.findall(unicodedata.normalize("NFKC", value).casefold()))


def tokens(value: str) -> list[str]:
    return normalize_text(value).split()


def token_set(value: str) -> set[str]:
    return set(tokens(value))


def contains_phrase(text: str, phrase: str) -> bool:
    return f" {normalize_text(phrase)} " in f" {normalize_text(text)} "


def phrase_coverage(values: Iterable[str], phrase: str) -> float:
    wanted = set(tokens(phrase))
    if not wanted:
        return 0.0
    return len(wanted & token_set(" ".join(values))) / len(wanted)


def overlap(a: Iterable[str], b: Iterable[str]) -> set[str]:
    return set(a) & set(b)

