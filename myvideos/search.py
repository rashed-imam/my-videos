"""Search as on YouTube, but only among the videos that a device may see: nothing is asked of YouTube.

Whole words count more than their beginnings, titles more than channels, and small typing mistakes are forgiven."""
import difflib
import re
import time
import unicodedata
from collections import Counter
from math import log, log10

from .ranking import COMMON, WORD

SMALL = COMMON | set("a an of to in on at is by or it be we i my me do as if so no up us".split())  # a title may leave these out
TITLE, OTHER = 1, 0.5
WHOLE, SAME, START, INSIDE = 1, 0.9, 0.75, 0.35  # cat; cats for cat; cater for cat; vacation for cat
PARTS = re.compile(r"[^\w\s'\u2019\u0300-\u036f\u0900-\u0dff-]+|\s-\s")  # a suggestion never runs over a "|" or ":"
SHOWN = re.compile(WORD.pattern + r"(?:['\u2019]\w+)?")  # "elmo's", which people also type as "elmos"
SUGGESTIONS = 8
FEW = 10
_kept = []  # the last libraries and their words, as in ranking.topics


def tokens(text):
    return WORD.findall(unicodedata.normalize("NFC", text).casefold().replace("'", "").replace("\u2019", ""))


def _index(library, about=False):
    """{word: {video: weight}} of titles and channels, or of what descriptions start with."""
    for known, kind, found in _kept:
        if known is library and kind == about:
            return found
    found = {}
    for i, v in library.items():
        for weight, text in ((OTHER, f"{v.channel} {v.category}"), (TITLE, v.title)) if not about else ((OTHER, f"{v.title} {v.about}"),):  # the title last: it counts
            for word in tokens(text):
                found.setdefault(word, {})[i] = weight
    _kept.insert(0, (library, about, found))
    del _kept[8:]
    return found


def _single(word):
    return word[:-1] if word.isascii() and len(word) > 3 and word.endswith("s") else word


def _like(term, index):
    """{word of the library: how well it answers this one}"""
    found = {}
    for word in index:
        if word == term:
            found[word] = WHOLE
        elif _single(word) == _single(term):
            found[word] = SAME
        elif len(term) > 1 and word.startswith(term):
            found[word] = START
        elif len(term) > 2 and term in word:
            found[word] = INSIDE
    return found


def _corrected(terms, index):
    """The same words, with unknown ones replaced by the most similar known one."""
    fixed = []
    for term in terms:
        if not term.isdigit() and len(term) > 2 and not _like(term, index):
            near = difflib.get_close_matches(term, [w for w in index if abs(len(w) - len(term)) < 3], 5, 0.7)
            # Of equally similar words the one that stands in more videos
            term = max(near, key=lambda w: (round(difflib.SequenceMatcher(None, term, w).ratio(), 1), len(index[w])), default=term)
        fixed.append(term)
    return fixed


def _hits(terms, library, index):
    """{video: 0 to 1}, only those that answer every word; small words may be missing."""
    needed = [t for t in terms if t not in SMALL] or terms
    total, sizes = None, 0
    for term in dict.fromkeys(needed):
        best = {}
        for word, quality in _like(term, index).items():
            for i, weight in index[word].items():
                best[i] = max(best.get(i, 0), quality * weight)
        rare = log(1 + len(library) / (1 + len(best)))
        sizes += rare
        total = {i: rare * x + (0 if total is None else total[i]) for i, x in best.items() if total is None or i in total}
    return {i: x / sizes for i, x in (total or {}).items()}


def find(library, text, order="", liked=None, now=None):
    """(videos, the best first; the words that were searched instead, or ""). `liked`: the same videos in the order this device likes."""
    terms, index, instead = tokens(text)[:12], _index(library), ""
    hits = _hits(terms, library, index)
    if terms and len(hits) < FEW:  # descriptions help out; in a long list they would only bring what is not meant
        hits = {**_hits(terms, library, _index(library, about=True)), **hits}
    if terms and not hits:
        fixed = _corrected(terms, index)
        if fixed != terms and (hits := _hits(fixed, library, index)):
            terms, instead = fixed, " ".join(fixed)
    if order == "new":
        return sorted((library[i] for i in hits), key=lambda v: -v.published), instead
    if order == "views":
        return sorted((library[i] for i in hits), key=lambda v: -v.views), instead
    now, phrase = now or time.time(), " ".join(terms)
    needed = [t for t in terms if t not in SMALL] or terms
    place = {i: n for n, i in enumerate(liked or library)}

    def score(i):
        v, title = library[i], tokens(library[i].title)
        first = next((n for n, w in enumerate(title) if any(w.startswith(_single(t)) for t in needed)), len(title))  # what a title starts with is its subject
        fresh = 0.5 ** (max(0, now - v.published) / 86400 / 180) if v.published else 0
        return (hits[i] + (0.25 if len(terms) > 1 and phrase in " ".join(title) else 0) + 0.1 * min(1, len(terms) / (len(title) or 1)) + 0.15 * (1 - first / (len(title) or 1))
                + 0.15 * log10(v.views + 1) / 9 + 0.05 * fresh + 0.05 / (1 + place[i] / 50))
    return [library[i] for i in sorted(hits, key=score, reverse=True)], instead


def suggest(library, text):
    """What could be meant while someone types: pieces of titles and names of channels, those in the most videos first."""
    terms, index = tokens(text)[:6], _index(library)
    if not terms:
        return []
    if not any(word.startswith(terms[-1]) for word in index) or any(term not in index for term in terms[:-1]):
        terms = _corrected(terms, index)
    ids = None
    for term in terms[:-1]:
        ids = set(index.get(term, ())) & (ids if ids is not None else set(library))
    last = {i for word, videos in index.items() if word.startswith(terms[-1]) for i in videos}
    count, ends, names = Counter(), Counter(), Counter()  # ends: how often a title or a part of it ends there
    for i in last if ids is None else last & ids:
        v, here = library[i], set()
        if v.channel and tokens(v.channel)[:len(terms) - 1] == terms[:-1] and " ".join(tokens(v.channel)).startswith(" ".join(terms)):
            names[" ".join(v.channel.split()).lower()] += 1
        for part in PARTS.split(v.title):
            words = SHOWN.findall(unicodedata.normalize("NFC", part).casefold())
            for start in range(len(words) - len(terms) + 1):
                piece = [w.replace("'", "").replace("\u2019", "") for w in words[start:start + len(terms)]]
                if piece[:-1] == terms[:-1] and piece[-1].startswith(terms[-1]):
                    for end in range(start + len(terms), min(len(words), start + len(terms) + 3) + 1):
                        if words[end - 1] not in SMALL and "'" not in words[end - 1] and "\u2019" not in words[end - 1]:
                            here.add(" ".join(words[start:end]))
                            ends[" ".join(words[start:end])] += end == len(words)
        count.update(here)
    # "moon base" says all that "moon base update" does when both stand in the same videos; shorter ones come first
    # "how to draw a funny" breaks off, so it is left out; a single word or a very common start is not
    ranked = sorted((p for p in count if ends[p] or " " not in p or count[p] >= 10), key=lambda p: (-count[p], len(p)))
    chosen = [name for name, _ in names.most_common(2)]
    for phrase in ranked:
        if len(chosen) == SUGGESTIONS:
            break
        if _single(phrase) not in map(_single, chosen) and not any(count[other] == count[phrase] and phrase.startswith(other + " ") for other in chosen if count[other] > 1):
            chosen.append(phrase)
    return chosen
