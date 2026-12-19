"""Free check of the search alone: how often are the needed sections found? python measure_retrieval.py"""
import json
import sys
from pathlib import Path
import retrieval
from knowledge import rank

HERE = Path(__file__).resolve().parent
ACCOUNTS = json.loads((HERE / "accounts.json").read_text(encoding="utf-8"))


def cases():
    for line in (HERE / "retrieval_cases.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            question, account, need = [x.strip() for x in line.split("|")]
            yield question, account, [set(x.strip() for x in g.split("/")) for g in need.split(",")]


def found(ids, need):
    return all(group & set(ids) for group in need)


if __name__ == "__main__":
    rows = list(cases())
    hard = [r for r in rows if not found(retrieval.PINNED, r[2])]
    print(f"{len(rows)} sual, {len(hard)} sualda cavab daimi bölmələrdə deyil, {len(retrieval.PINNED)} daimi bölmə")
    print("köhnə axtarış, ilk 8:", sum(found(rank(q)[0], n) for q, _, n in hard), "/", len(hard))
    for k in (4, 8, 12, 16, 24):
        print(f"hibrid, ilk {k}:", sum(found(retrieval.PINNED + retrieval.select(q, (), ACCOUNTS[a], k=k), n) for q, a, n in hard), "/", len(hard))
    for q, a, n in hard:
        if not found(retrieval.PINNED + retrieval.select(q, (), ACCOUNTS[a]), n):
            print("tapılmadı:", q, n)
