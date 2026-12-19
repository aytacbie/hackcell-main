"""Free check of the search alone: are the needed sections among those the model reads? python measure_retrieval.py"""
import json
import random
from pathlib import Path
import retrieval

HERE = Path(__file__).resolve().parent
ACCOUNTS = json.loads((HERE / "accounts.json").read_text(encoding="utf-8"))
ASCII = str.maketrans("əğıöşüçƏĞİÖŞÜÇ", "egiosucEGIOSUC")


def colloquial():
    """Misspelled, short and Russian questions: retrieval_cases.txt."""
    for line in (HERE / "retrieval_cases.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            question, account, need = [x.strip() for x in line.split("|")]
            yield question, account, [set(x.strip() for x in g.split("/")) for g in need.split(",")]


def ordinary():
    """Correctly written questions over the whole base: retrieval_questions.json."""
    for c in json.loads((HERE / "retrieval_questions.json").read_text(encoding="utf-8")):
        yield c["q"], "standard", [set(c["sources"])]


def public():
    """The organizer's open dialogues with their accounts and history."""
    fixtures = [c["fixture"] for c in json.loads((HERE / "practice_cases.json").read_text(encoding="utf-8"))]
    for case, account in zip(json.loads((HERE / "public.json").read_text(encoding="utf-8")), fixtures):
        history = []
        for t in case["turns"]:
            if t["sources"]:
                yield t["message"], account, [set(g) for g in t["sources"]], list(history)
            history.append([t["message"], t["reference"]])


def misspell(text, rng):
    """Keyboard without Azerbaijani letters; half of the longer words lose a letter or get two swapped."""
    words = []
    for w in text.split():
        if len(w) > 4 and rng.random() < .5:
            i = rng.randrange(1, len(w) - 1)
            w = w[:i] + w[i + 1:] if rng.random() < .5 else w[:i] + w[i + 1] + w[i] + w[i + 2:]
        words.append(w)
    return " ".join(words).translate(ASCII)


def missed(rows, top=None):
    return [r[0] for r in rows if not all(
        g & set(retrieval.shown(retrieval.select(r[0], r[3] if len(r) > 3 else (), ACCOUNTS[r[1]], top=top))) for g in r[2])]


def sets():
    rng = random.Random(1)
    return {"danışıq dili": list(colloquial()), "adi suallar": list(ordinary()),
            "adi suallar, yazı səhvi ilə": [(misspell(q, rng), a, n) for q, a, n in ordinary()], "açıq ssenarilər": list(public())}


if __name__ == "__main__":
    print(f"Daimi bölmə: {len(retrieval.HOT)}, axtarış: {retrieval.kind()}, bir mesaja {retrieval.TOP} bölmə")
    for name, rows in sets().items():
        out = missed(rows)
        print(f"{name}: {len(rows) - len(out)}/{len(rows)}", "| tapılmadı: " + "; ".join(out) if out else "")
