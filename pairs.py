"""A price or validity stated for a pack must belong to a product of that size, not to another one."""
import re
from knowledge import KB

VOLUME = re.compile(r"(\d+(?:[.,]\d+)?)\s*(GB|MB)")
PRICE = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:AZN|manat)")
PERIOD = re.compile(r"(\d+)\s*gün")
# Arithmetic, balances and repeated purchases are not statements of a pack's own price.
OTHER = re.compile(r"çat[mı]|balans|pulqab|büdc|fərq|artıq|baha|ucuz|qənaət|dəfə|iki|ild|ayda|cəmi|birlikdə|qal", re.I)


def number(s):
    return float(s.replace(",", "."))


def size(m):
    return number(m[1]) * (1000 if m[2] == "GB" else 1)


PRODUCTS, TOGETHER = {}, {}
for section in KB.values():
    for m in VOLUME.finditer(section["text"]):
        row = PRODUCTS.setdefault(size(m), (set(), set()))
        row[0].update(number(x) for x in PRICE.findall(section["text"]))
        row[1].update(number(x) for x in PERIOD.findall(section["text"]))
        TOGETHER.setdefault(size(m), []).append([{number(x) for x in p.findall(section["text"])} for p in (PRICE, PERIOD)])
ALL = [set().union(*(row[i] for row in PRODUCTS.values())) for i in (0, 1)]


def mismatch(reply):
    """First price or period that exists in the base, but only for a different size. None if all agree."""
    for s in re.split(r"(?<!\d)[.;!?]|[.;!?](?!\d)|\n", reply):
        volumes, stated = list(VOLUME.finditer(s)), {}
        for kind, pattern in enumerate((PRICE, PERIOD)):
            for m in pattern.finditer(s):
                before = [v for v in volumes if v.end() <= m.start()]
                after = [v for v in volumes if v.start() >= m.end()]
                if not before or size(before[-1]) not in PRODUCTS or size(before[-1]) == 1000:  # "1 GB" is also a unit price
                    continue
                value, tail = number(m[1]), s[m.end():m.end() + 25]
                if OTHER.search(s[before[-1].end():m.end()] + tail) or "tarif" in tail:
                    continue
                if after and value in PRODUCTS.get(size(after[0]), ((), ()))[kind]:
                    continue
                if value in ALL[kind] and value not in PRODUCTS[size(before[-1])][kind]:
                    return f"{before[-1][0]} does not match {m[0]}"
                if value in ALL[kind]:
                    stated.setdefault(before[-1].start(), (before[-1], set(), set()))[kind + 1].add(value)
        # One price and one period for one pack must come from the same section.
        for volume, prices, periods in stated.values():
            if len(prices) == len(periods) == 1 and not any(prices <= p and periods <= d for p, d in TOGETHER[size(volume)]):
                return f"{volume[0]} has no {prices.pop():g} AZN price for {periods.pop():g} days"
    return None
