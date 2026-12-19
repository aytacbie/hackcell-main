"""Hybrid retrieval for the model route: words + character n-grams, several queries, rank fusion.

The index is inverted, so a search touches only the postings of its own terms, not every document.
Rules and the product catalogue are pinned: they are needed in every dialogue, and "the cheapest"
or "the largest" cannot be answered from a top-K list.
"""
import math
import os
import re
from collections import Counter, defaultdict
from budget import EXTRAS, TARIFFS
from knowledge import KB, norm

TOP_K = 16
CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                    "a b v g d e e j z i y k l m n o p r s t u f x s c s s  i  e u a".split(" ")))
STOP = set("bir ve ne bu men de da ucun var ile mi niye mene nedir nece hansi olar isteyirem lazimdir".split())
PINNED = [k for k, v in KB.items() if v["scope"] == "policy" or k in TARIFFS or k in EXTRAS] + ["GEN-01", "SUP-01"]


def plain(text):
    return "".join(CYRILLIC.get(c, c) for c in norm(text))


def words(text):
    return [w[:5] for w in re.findall(r"\w+", plain(text)) if w not in STOP]


def grams(text):
    return [g for w in re.findall(r"\w+", plain(text)) if w not in STOP for p in [f"_{w}_"] for g in
            (p[i:i + 3] for i in range(len(p) - 2))]


class Field:
    """BM25 over one kind of term."""
    def __init__(self, texts, split):
        self.split, self.postings, self.size = split, defaultdict(list), {}
        for k, text in texts.items():
            terms = Counter(split(text))
            self.size[k] = sum(terms.values())
            for t, n in terms.items():
                self.postings[t].append((k, n))
        self.mean = sum(self.size.values()) / len(self.size)

    def search(self, query, limit):
        scores, total = defaultdict(float), len(self.size)
        for t in set(self.split(query)):
            rows = self.postings.get(t)
            if not rows or len(rows) > max(50, total * .4):  # a term found almost everywhere tells nothing
                continue
            weight = math.log(1 + (total - len(rows) + .5) / (len(rows) + .5))
            for k, n in rows:
                scores[k] += weight * 2.2 * n / (n + 1.2 * (.25 + .75 * self.size[k] / self.mean))
        return sorted(scores, key=lambda k: (-scores[k], k))[:limit]


class Index:
    def __init__(self, kb):
        self.kb = kb
        full = {k: f"{v['title']} {v['title']} {v['topic']} {v['text']}" for k, v in kb.items()}
        self.fields = [(1.0, Field(full, words)), (1.0, Field(full, grams)),
                       (.7, Field({k: v["title"] for k, v in kb.items()}, grams))]

    def search(self, queries, k=TOP_K):
        """queries: [(text, weight)]. Reciprocal rank fusion over every query and field."""
        scores = defaultdict(float)
        for text, weight in queries:
            for share, field in self.fields:
                for pos, key in enumerate(field.search(text, 50)):
                    scores[key] += weight * share / (10 + pos)
        return sorted(scores, key=lambda key: (-scores[key], key))[:k]


INDEX = Index(KB)
if os.getenv("AYLA_RAG") == "off":  # whole base in the prompt: only for comparing the two ways on a small base
    PINNED = list(KB)


def situation(account):
    """What the account itself makes relevant, in the language of the base."""
    parts = []
    if account.get("line_status") == "outgoing_blocked":
        parts.append("Birtərəfli bağlı xətt, aktiv statusun bərpası")
    if account.get("roaming_active") is False:
        parts.append("Rominq aktiv deyil, xaricdə şəbəkəyə qoşulmaq olmursa")
    if account.get("packs"):
        parts.append("Daha kiçik paket üçün 95% həddi, paketin yenilənməsini dayandırmaq")
    return parts
TOPICS = list(dict.fromkeys(v["topic"] for v in KB.values()))


def lines(ids):
    return [f"[{k}] {KB[k]['title']}: {KB[k]['text']}" for k in ids]


def select(message, history=(), account=None, cited=(), extra=None, k=TOP_K):
    """Section ids for this turn besides PINNED: what was cited lately, then the best fused matches."""
    if len(PINNED) == len(KB):
        return []
    queries = [(message, 1.0)]
    if extra:  # the first wording already failed, so it only supports the new one
        queries = [(extra, 1.5), (message, .3)]
    if history:
        queries.append((history[-1][0] + " " + message, .6))
    queries += [(text, .35) for text in situation(account or {})]
    keep = [i for i in dict.fromkeys(cited) if i in KB and i not in PINNED][:4]
    found = [i for i in INDEX.search(queries, k + len(PINNED) + len(keep)) if i not in PINNED and i not in keep]
    return (keep + found)[:k]
