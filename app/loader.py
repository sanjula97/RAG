from pathlib import Path
from collections import Counter
from pypdf import PdfReader


def _strip_repeated_lines(pages: list[tuple[int, str]], threshold: float = 0.3) -> list[tuple[int, str]]:
    """Drop lines (running headers/footers) that appear on many pages."""
    total = len(pages)
    if total < 5:
        return pages
    counts: Counter = Counter()
    for _, text in pages:
        for line in {l.strip() for l in text.splitlines() if len(l.strip()) >= 10}:
            counts[line] += 1
    repeated = {line for line, c in counts.items() if c / total >= threshold}

    cleaned = []
    for page_number, text in pages:
        kept = [l for l in text.splitlines() if l.strip() not in repeated]
        new_text = "\n".join(kept).strip()
        if new_text:
            cleaned.append((page_number, new_text))
    return cleaned

def load_pdf(path: Path) -> list[tuple[int, str]]:
    """Return [(page_number, text), ...] for pages that contain text."""
    reader = PdfReader(str(path))
    pages = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((page_number, text))
    return _strip_repeated_lines(pages)


def load_pdf_directory(directory: str) -> dict[str, list[tuple[int, str]]]:
    docs = {}
    for path in sorted(Path(directory).glob("*.pdf")):
        pages = load_pdf(path)
        if pages:
            docs[path.name] = pages
        else:
            print(f"WARNING: no extractable text in {path.name} (scanned images?)")
    return docs