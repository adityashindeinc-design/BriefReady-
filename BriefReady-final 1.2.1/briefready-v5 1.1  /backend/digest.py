"""Turn long document pages into a short, relevant text plus key points. Rules only, no AI."""
import re
from collections import Counter

LIMIT = 5000
SIGNALS = [
    (3, r"(₹|\$|€|£|\brs\.?\s?\d|\binr\b|\d+(\.\d+)?\s?%)"),
    (3, r"\b(budget|deadline|timeline|deliver\w*|require\w*|must|need\w*)\b"),
    (2, r"\b(result\w*|found|findings?|conclu\w+|recommend\w*|significant\w*|increas\w+|decreas\w+)\b"),
    (2, r"\b(objective|aim|goal|propos\w+|method\w*|limitation\w*|feature\w*|should|want\w*)\b"),
    (1, r"\b\d+([.,]\d+)?\b"),
]


def _edge_key(line):
    # only a page number at the start or end is ignored; numbers inside a line are content
    return re.sub(r"^(page\s*)?\d+\b(?![.%,])|\b(page\s*)?\d+(\s*(of|/)\s*\d+)?$", "#", line.strip().lower())


def clean_pages(pages):
    """Remove running headers/footers and page numbers, rejoin wrapped lines, drop the reference list."""
    split = [[l.strip() for l in p.splitlines() if l.strip()] for p in pages]
    edges = Counter()
    for lines in split:
        edges.update({_edge_key(l) for l in lines[:2] + lines[-2:]})
    repeated = {k for k, n in edges.items() if len(split) >= 3 and n >= len(split) * 0.6 and len(k) < 60}  # long lines are body text
    out = []
    for number, lines in enumerate(split, 1):
        kept = []
        for i, line in enumerate(lines):
            edge = i < 2 or i >= len(lines) - 2
            if edge and len(split) > 1 and (_edge_key(line) in repeated
                                            or re.fullmatch(r"(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?", line, re.I)):
                continue
            if len(split) >= 3 and number > len(split) / 2 and re.fullmatch(r"(\d+\.?\s*)?(references|bibliography)", line, re.I):
                out.append("\n".join(kept))
                return out
            if kept and kept[-1].endswith("-") and line[:1].islower():
                kept[-1] = kept[-1][:-1] + line
            elif kept and line[:1].islower() and not kept[-1].endswith((".", "!", "?", ":")):
                kept[-1] += " " + line
            else:
                kept.append(line)
        out.append("\n".join(kept))
    return out


def sentences(page):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", page) if s.strip()]


def score(sentence):
    if not 25 <= len(sentence) <= 400:
        return 0
    return sum(w for w, pattern in SIGNALS if re.search(pattern, sentence, re.I))


def digest(pages):
    """pages: list of page texts -> (text of at most LIMIT characters, key points, was_trimmed)."""
    pages = clean_pages(pages)
    found, seen = [], set()
    for number, page in enumerate(pages, 1):
        for s in sentences(page):
            key = " ".join(s.lower().split())
            if key not in seen:
                seen.add(key)
                found.append((len(found), number, s, score(s)))
    best = sorted(found, key=lambda x: (-x[3], x[0]))
    points = [{"page": n, "text": s} for _, n, s, v in sorted(best[:8]) if v >= 2]
    full = "\n".join(p for p in pages if p).strip()
    if len(full) <= LIMIT:
        return full, points, False
    picked, size = [], 0
    for item in best:
        if size + len(item[2]) + 1 <= LIMIT:
            picked.append(item)
            size += len(item[2]) + 1
    text = "\n".join(s for _, _, s, _ in sorted(picked)) or full[:LIMIT]
    return text[:LIMIT], points, True
