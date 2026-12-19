"""Local retrieval over the organizer's core and policy documents."""
import json
import re
import math
from collections import Counter
from pathlib import Path

KB = {}
for scope in ("core","policy","optional"):
    for line in (Path(__file__).parent/"kb"/"jsonl"/(scope+".jsonl")).read_text(encoding="utf8").splitlines():
        item = json.loads(line)
        KB[item["source_id"]] = item


def norm(text):
    return text.casefold().replace("\u0307","").translate(str.maketrans("əğıöşüç","egiosuc")).strip()


def answer(text, *ids):
    return {"reply":text,"source_ids":list(dict.fromkeys(ids))}


def cite(*ids):
    return answer(" ".join(KB[i]["text"] for i in ids), *ids)


def tokens(s):
    stop = {"bir","ve","ne","bu","men","de","da","ucun","var","ile","mi","niye","mene","nedir"}
    return [w[:5] for w in re.findall(r"\w+",norm(s)) if w not in stop]


docs = {k:Counter(tokens((v["title"]+" ")*2+v["text"])) for k,v in KB.items() if v["scope"]=="core"}
df = Counter(t for doc in docs.values() for t in doc)
avg = sum(map(lambda d:sum(d.values()),docs.values()))/len(docs)


def grams(text):
    return {w[i:i+3] for w in re.findall(r"\w+",norm(text)) for i in range(len(w)-2)}


trigrams = {k: grams(KB[k]["title"]+" "+KB[k]["text"]) for k in docs}


def rank(text):
    words, query = set(tokens(text)), grams(text)
    lexical, fuzzy = {}, {}
    for k,d in docs.items():
        length = sum(d.values())/avg
        lexical[k] = sum(math.log((len(docs)+1)/(df[t]+.5))*2.2*d[t]/
                         (d[t]+1.2*(.25+.75*length)) for t in words.intersection(d))
        fuzzy[k] = len(query & trigrams[k])/math.sqrt(max(1,len(query)*len(trigrams[k])))
    scores = Counter()
    for method in (lexical,fuzzy):
        for pos,k in enumerate(sorted(method,key=method.get,reverse=True)[:12]):
            if method[k]>0:
                scores[k] += 1/(10+pos)
    return [k for k,_ in scores.most_common(8)],lexical,fuzzy


def lookup(text, context=None):
    """Offline engine only. The model route reads the whole knowledge base instead."""
    ranked,lex,fuzzy = rank(text)
    if ranked:
        k = ranked[0]
        if (lex[k]>=4 and fuzzy[k]>.09) or fuzzy[k]>.32:
            return cite(k)
    return answer("Hansı mobil xidməti nəzərdə tutursunuz? Paket, tarif, balans və rominq üzrə kömək edə bilərəm.")
