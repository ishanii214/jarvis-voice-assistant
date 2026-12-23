import re
from dataclasses import dataclass
from pathlib import Path

from core.config import BASE_DIR

DOCS_DIR = BASE_DIR / "sample_docs"

STOP_WORDS = frozenset(
    "a an and are at be by can do does for from how i in is it me my of on or our "  # noqa: SIM905
    "tell that the this to was we what when where which who will with you your".split()
)


@dataclass(frozen=True)
class SearchResult:
    file_name: str
    text: str
    score: int


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - STOP_WORDS


def search_documents(
    query: str, folder: Path = DOCS_DIR, limit: int = 3
) -> list[SearchResult]:
    """Return the paragraphs sharing the most words with the query, best first."""
    if not folder.is_dir():
        raise FileNotFoundError(f"Document folder not found: {folder}")

    wanted = _words(query)
    results = []
    for path in sorted(folder.glob("*.txt")):
        content = path.read_text(encoding="utf-8-sig", errors="replace")
        for paragraph in re.split(r"\n\s*\n", content):
            score = len(wanted & _words(paragraph))
            if score:
                text = " ".join(paragraph.split())
                results.append(SearchResult(path.name, text, score))

    results.sort(key=lambda result: result.score, reverse=True)
    return results[:limit]
