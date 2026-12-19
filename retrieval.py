"""RAG: choose the few sections of the knowledge base that the model reads for one message.

Two tiers. HOT sections (what we sell, how a purchase works, where to get help) are in every request, inside the cached
system prompt, where a token costs 1/20 of a normal one. Everything else is found by search and sent with the message.
The search joins three rankings: whole words (BM25), three-letter pieces (typos, endings) and meaning (a vector database,
vectors.py). The word index is inverted, so a query touches only its own terms. Without the embedding files, or with
AYLA_EMBED=0, the first two still work.
"""
import json
import math
import os
import re
import threading
from collections import Counter, defaultdict
from itertools import zip_longest
from knowledge import KB, grams, norm, tokens

FULL = os.getenv("AYLA_RAG") == "off"  # the whole base in every request, to compare the two ways
TOP = int(os.getenv("AYLA_TOP", "12"))  # sections found for one message
WIDE = 14  # second search, when the model says that the first one was not enough

HOT = tuple(k for k in (
    *(f"HP-0{i}" for i in range(1, 9)),                                       # rules of the account and of a purchase
    "NET-01", "NET-02", "NET-03", "NET-04", "NET-05", "NET-09",               # internet packs on sale
    "DM-01", "DM-02", "DM-03", "DM-04", "DM-05", "DM-06", "PP-01", "PP-02",   # tariffs on sale
    "GEN-01", "NET-07", "NET-10", "NET-11", "NET-24", "NET-25",               # pack and tariff together, renewal, switching
    "LINE-03", "LINE-04", "SUP-01", "SUP-02",                                 # blocked line, support
    "VAS-01",                                                                 # unknown charges: our own feature starts here
    "PAY-02", "ROAM-06",                                                      # facts the base says it does not have
) if k in KB)
TITLES = 400  # a larger base shows the model its topics only


def contents(kb=KB):
    """Table of contents of what has to be searched for. The model picks titles from it when the first search misses."""
    topics = {}
    for k, v in kb.items():
        if k not in HOT:
            topics.setdefault(v["topic"], []).append(v["title"])
    return "\n".join(f"- {t}" + (": " + "; ".join(titles) if len(kb) <= TITLES else "") for t, titles in topics.items())

CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                    "a b v g d e e j z i y k l m n o p r s t u f x s c s s  i  e u a".split(" ")))
GIGA = re.compile(r"(?<![^\W\d])(qb|gb|giq\w*|gig\w*)(?!\w)")


def plain(text):
    """One spelling for all: Latin letters without marks, one name for a gigabyte."""
    return GIGA.sub("gb", "".join(CYRILLIC.get(c, c) for c in norm(text)))


def passage(v):
    """A section read alone may not name its service ("Qiymət və sınaq müddəti"), so its topic goes in front."""
    return f"{v['topic']}. {v['title']}. {v['text']}"


class Index:
    def __init__(self, kb):
        self.ids, self.words, self.pieces = list(kb), defaultdict(list), defaultdict(list)
        self.length, self.count = {}, {}
        for k, v in kb.items():
            text = passage(v)
            terms, parts = Counter(tokens((v["title"] + " ") * 2 + text)), grams(text)
            self.length[k], self.count[k] = sum(terms.values()), len(parts)
            for t, n in terms.items():
                self.words[t].append((k, n))
            for p in parts:
                self.pieces[p].append(k)
        self.mean = sum(self.length.values()) / len(kb)

    def by_words(self, text):
        scores = defaultdict(float)
        for t in set(tokens(text)):
            rows = self.words.get(t, ())
            weight = math.log((len(self.ids) + 1) / (len(rows) + .5)) * 2.2
            for k, n in rows:
                scores[k] += weight * n / (n + 1.2 * (.25 + .75 * self.length[k] / self.mean))
        return scores

    def by_pieces(self, text):
        query = grams(text)
        common = Counter(k for p in query for k in self.pieces.get(p, ()))
        return {k: n / math.sqrt(len(query) * self.count[k]) for k, n in common.items()}

    def rank(self, text, meaning=None):
        """All sections, best first. Reciprocal rank fusion: only positions count, so the scales need no tuning."""
        text, total = plain(text), defaultdict(float)
        for scores in (self.by_words(text), self.by_pieces(text), meaning or {}):
            for place, k in enumerate(sorted(scores, key=lambda k: (-scores[k], k))):
                total[k] += 1 / (10 + place)
        return sorted(total, key=lambda k: (-total[k], k))


INDEX = Index(KB)
_vectors, _guard = None, threading.Lock()


def vectors():
    """None when its files or libraries are missing; search then uses words only."""
    global _vectors
    with _guard:
        if _vectors is None:
            _vectors = False
            if os.getenv("AYLA_EMBED") != "0":
                try:
                    from vectors import Embedder, VectorDB
                    _vectors = VectorDB({k: passage(v) for k, v in KB.items()}, Embedder())
                except Exception as error:  # search must never stop the assistant
                    print(json.dumps({"event": "vectors_off", "type": type(error).__name__}), flush=True)
        return _vectors or None


def kind():
    return "full" if FULL else "hybrid" if vectors() else "words"


def rank(text):
    engine = vectors()
    return INDEX.rank(text, engine.scores(text) if engine else None)


def situation(account):
    """What the account itself makes relevant, in the language of the base."""
    return "rominq aktiv deyil, xaricdə şəbəkəyə qoşulmaq olmursa" if (account or {}).get("roaming_active") is False else ""


def select(message, history=(), account=None, cited=(), top=None):
    """Sections to send besides HOT: the subscriber's own tariff, recent evidence, then search results."""
    if FULL:
        return []
    chosen = [k for k in dict.fromkeys([(account or {}).get("tariff"), *list(cited)[:4]]) if k in KB and k not in HOT]
    if not re.search(r"[^\W_]{2}", message):  # "???"
        return chosen
    found = [k for k in rank(message) if k not in HOT]
    if history and len(message.split()) <= 6:  # "bəs necə ləğv edim?" means nothing without the previous message
        joined = [k for k in rank(history[-1][0] + " " + message) if k not in HOT]
        found = [k for pair in zip(found, joined) for k in pair] or found or joined
    if situation(account):
        found = [k for k in rank(situation(account)) if k not in HOT][:2] + found
    room = len(chosen) + (top or TOP)
    for k in found:
        if len(chosen) == room:
            break
        if k not in chosen:
            chosen.append(k)
    return chosen


def again(query, account=None, cited=()):
    """Second search: the model may name several titles, each gets its own places."""
    found = [select(part, (), account, cited, WIDE) for part in [p for p in query.split(";") if p.strip()][:3]]
    return list(dict.fromkeys(k for row in zip_longest(*found) for k in row if k))[:WIDE + 6]


def lines(ids):
    return [f"[{k}] {KB[k]['title']}: {KB[k]['text']}" for k in ids]


def shown(ids):
    """The model may cite only what it has read in this turn."""
    return list(KB) if FULL else [*HOT, *ids]
