"""RAG route without a model: the right sections are found, only shown sections count as evidence, a large base stays fast."""
import json
import random
import time
import unittest
import retrieval
from knowledge import KB
from measure_retrieval import ACCOUNTS, cases, found
from test_brain import OFFER, YES, Talk, reading


def context(talk, n=-1):
    return talk.seen[n][2]


class Search(unittest.TestCase):
    def test_recall(self):
        rows = [r for r in cases() if not found(retrieval.PINNED, r[2])]
        hit = sum(found(retrieval.select(q, (), ACCOUNTS[a]) + retrieval.PINNED, n) for q, a, n in rows)
        self.assertGreaterEqual(hit / len(rows), .93)

    def test_clean_query_finds_what_the_message_missed(self):
        # The kind of query the model is asked to write when the first search misses.
        for message, query, need in (("как проверить остаток трафика", "internet paketinin qalığını yoxlamaq", "NET-28"),
                                     ("nomremi nece acim", "xəttin aktiv statusunu bərpa etmək", "LINE-04"),
                                     ("futbol yayimi ucun abune", "Kinon və Kinon Plus idman kanalı", "KIN-06"),
                                     ("balansimdan ozu pul cixir", "ödənişin mənbəyini müəyyənləşdirmək", "VAS-01"),
                                     ("eve internet cekdirmek", "ev interneti yeni qoşulma", "FIB-01")):
            self.assertIn(need, retrieval.select(message, extra=query), message)

    def test_account_state_and_dialogue_help(self):
        self.assertIn("LINE-03", retrieval.select("niye alinmir", (), ACCOUNTS["blocked"]))
        self.assertIn("KIN-04", retrieval.select("bes nece legv edim", [["kinon necheyedi", "Kinon gündə 0,30 AZN-dir."]]))
        self.assertEqual(retrieval.select("salam", cited=["FIB-03"])[0], "FIB-03")

    def test_size_is_fixed(self):
        for text in ("", "?", "3 gb", "a" * 4000, "internet paket tarif balans rominq esim kinon " * 40):
            self.assertLessEqual(len(retrieval.select(text, [["x", "y"]], ACCOUNTS["blocked"], ["FIB-01"])), retrieval.TOP_K)

    def test_large_base(self):
        """3 000 sections of other departments: partly the same words, as in a real company base."""
        rng, kb, source = random.Random(1), dict(KB), list(KB.values())
        parts = "ka lo mi ser tan vu ber gol din pra xos yel zum fa rek nis".split()
        other = ["".join(rng.choice(parts) for _ in range(rng.randint(2, 4))) for _ in range(5000)]
        vocabulary = [w for v in source for w in v["text"].split()]
        for i in range(3000):
            base = rng.choice(source)
            body = " ".join(rng.choice(vocabulary if rng.random() < .35 else other) for _ in range(28))
            kb[f"X-{i}"] = {**base, "title": " ".join(rng.sample(vocabulary, 3)), "topic": "Digər", "text": body}
        index, rows = retrieval.Index(kb), [r for r in cases() if not found(retrieval.PINNED, r[2])]
        times, hit = [], 0
        for q, _, need in rows:
            started = time.perf_counter()
            ids = index.search([(q, 1.0)], 16 + len(retrieval.PINNED))
            times.append(time.perf_counter() - started)
            hit += found(ids, need)
        print(f"\n3 161 bölmə: {hit}/{len(rows)} tapıldı, median {sorted(times)[len(times)//2]*1000:.0f} ms, ən çox {max(times)*1000:.0f} ms")
        self.assertGreaterEqual(hit / len(rows), .8)
        self.assertLess(sorted(times)[len(times) // 2], .3)


class Route(unittest.TestCase):
    def test_model_sees_sections_not_the_base(self):
        c = Talk()
        c.turn(reading("answer", reply="Asan İmza ilə bağlı sənədlər lazımdır.", ids=["ID-03"]), "asan imza nece alinir")
        shown = context(c)["bolmeler"]
        self.assertTrue(any(x.startswith("[ID-0") for x in shown))
        self.assertLessEqual(len(shown), retrieval.TOP_K)
        self.assertEqual(c.trace["sections"][0] in KB, True)

    def test_second_search(self):
        c = Talk()
        text = c.turn([reading("answer", search="Kinon və Kinon Plus idman kanalı"),
                       reading("answer", reply=KB["KIN-06"]["text"], ids=["KIN-06"])], "futbol yayimi ucun abune")
        self.assertEqual((len(c.seen), c.result["source_ids"]), (2, ["KIN-06"]))
        self.assertTrue(context(c)["axtarildi"])
        self.assertNotIn("axtarildi", context(c, 0))
        self.assertTrue(text)

    def test_only_one_extra_search_and_never_an_empty_reply(self):
        c = Talk()
        text = c.turn(reading("answer", search="olmayan mövzu"), "marsda internet var")
        self.assertEqual(len(c.seen), 2)
        self.assertIn("Operator", text)

    def test_search_cannot_touch_a_purchase(self):
        c = Talk()
        c.turn(OFFER)
        c.turn(reading("confirm", "NET-01", "clear", search="başqa mövzu"), "bəli")
        self.assertEqual((c.buys, len(c.seen)), (1, 2))

    def test_unseen_evidence_is_rejected(self):
        c = Talk()
        c.turn(reading("answer", reply="Paketlər var.", ids=["FIB-07", "NET-01"]), "3 gb paket")
        self.assertNotIn("FIB-07", context(c)["bolmeler"])
        self.assertEqual(c.result["source_ids"], ["NET-01"])
        # A price that exists only in a section the model was not shown is not evidence either.
        text = c.turn(reading("answer", reply="Bu xidmət 127,44 AZN-dir.", ids=["NET-01"]), "3 gb paket")
        self.assertIn("Operator", text)

    def test_cited_sections_stay_for_the_next_turn(self):
        c = Talk()
        c.turn(reading("answer", reply="Müqavilə lazımdır.", ids=["FIB-03"]), "ev interneti ucun hansi senedler lazimdi")
        c.turn(reading("answer", reply="Bəli."), "bes basqa ne")
        self.assertTrue(context(c)["bolmeler"][0].startswith("[FIB-03]"))
        json.dumps(c.state)

    def test_rules_and_products_are_always_there(self):
        import model
        for k in ("HP-06", "NET-01", "NET-02", "NET-09", "DM-03", "PP-02"):
            self.assertIn(f"[{k}]", model.SYSTEM[0]["text"])
        self.assertNotIn("[FIB-01]", model.SYSTEM[0]["text"])


if __name__ == "__main__":
    unittest.main()
