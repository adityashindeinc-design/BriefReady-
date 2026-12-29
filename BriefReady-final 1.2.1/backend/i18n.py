"""Server-side translation of the client message. Shares frontend/i18n.json with the browser."""
import json
import re
from functools import lru_cache
from pathlib import Path

LANGS = {"hi": 0, "hg": 1}  # Hindi, Hinglish


@lru_cache(maxsize=1)
def table():
    path = Path(__file__).resolve().parent.parent / "frontend" / "i18n.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["strings"], [(re.compile(rx), *out) for rx, *out in data["patterns"]]


def line(text, lang, depth=0):
    """Translate one line; anything unknown (such as the client's own words) is left alone."""
    strings, patterns = table()
    if text in strings:
        return strings[text][LANGS[lang]]
    if depth < 3:
        for rx, *out in patterns:
            m = rx.fullmatch(text)
            if m:
                return re.sub(r"\$(\d)", lambda g: line(m[int(g[1])] or "", lang, depth + 1), out[LANGS[lang]])
    return text


def translate(text, lang):
    if lang not in LANGS:
        return text
    return "\n".join(line(part, lang) for part in text.split("\n"))
