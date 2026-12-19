"""RAG route without a model: the right sections are found, only shown sections count as evidence, a large base stays fast."""
import json
import random
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import retrieval
from knowledge import KB
from measure_retrieval import ACCOUNTS, missed, sets
from test_brain import OFFER, YES, Talk, reading
import model


def context(talk, n=-1):
    return talk.seen[n][2]


class Search(unittest.TestCase):
    def test_needed_sections_are_found(self):
        for (name, rows), least in zip(sets().items(), (.95, .99, .97, 1)):
            self.assertGreaterEqual(1 - len(missed(rows)) / len(rows), least, name)

    def test_clean_query_finds_what_the_message_missed(self):
        # The kind of query the model is asked to write when the first search misses.
        for query, need in (("internet paketinin qalığını yoxlamaq", "NET-28"), ("Kinon və Kinon Plus idman kanalı", "KIN-06"),
                            ("ev interneti yeni qoşulma", "FIB-01")):
            self.assertIn(need, retrieval.select(query, top=retrieval.WIDE), query)

    def test_titles_from_the_contents_lead_to_their_sections(self):
        contents = retrieval.contents()
        for k, v in KB.items():
            if k not in retrieval.HOT:
                self.assertIn(v["title"], contents)
                self.assertIn(k, retrieval.again(f"{v['topic']} {v['title']}")[:6], k)
        both = retrieval.again("Kinon və Kinon Plus Setanta Sports + TV; Aztelekom ev interneti Optik internet və TV")
        self.assertTrue({"KIN-06", "FIB-06"} <= set(both[:4]))
        large = retrieval.contents({**KB, **{f"X-{i}": {"topic": f"T{i % 9}", "title": f"Başlıq {i}", "text": ""} for i in range(900)}})
        self.assertLess(len(large), 3000)

    def test_account_state_and_dialogue_help(self):
        self.assertIn("LINE-03", retrieval.HOT)
        self.assertIn("ROAM-02", retrieval.select("internet islemir", (), ACCOUNTS["offline"]))
        self.assertIn("KIN-04", retrieval.select("bəs necə ləğv edim?", [["Kinon neçəyədir?", "..."]]))
        self.assertIn("YAN-06", retrieval.select("bəs necə ləğv edim?", [["Yandex Plus neçəyədir?", "..."]]))

    def test_size_does_not_depend_on_the_message(self):
        ids = retrieval.select("Kinon neçəyədir?", [], {"tariff": "OLD-05"}, ["VAS-02", "VAS-03", "VAS-04", "VAS-05", "VAS-06"])
        self.assertEqual(ids[:5], ["OLD-05", "VAS-02", "VAS-03", "VAS-04", "VAS-05"])
        for text in ("", "?", "a" * 4000, "internet paket tarif balans rominq esim kinon " * 40):
            ids = retrieval.select(text, [["x", "y"]], ACCOUNTS["offline"], ["FIB-01"])
            self.assertLessEqual(len(ids), 5 + retrieval.TOP)
            self.assertFalse(set(ids) & set(retrieval.HOT))
        self.assertEqual(retrieval.select("???"), [])

    def test_hot_sections_exist(self):
        self.assertEqual(len(retrieval.HOT), 35)

    def test_large_base(self):
        """3 000 sections of other departments: partly the same words, as in a real company base."""
        rng, kb, source = random.Random(1), dict(KB), list(KB.values())
        parts = "ka lo mi ser tan vu ber gol din pra xos yel zum fa rek nis".split()
        other = ["".join(rng.choice(parts) for _ in range(rng.randint(2, 4))) for _ in range(5000)]
        vocabulary = [w for v in source for w in v["text"].split()]
        for i in range(3000):
            body = " ".join(rng.choice(vocabulary if rng.random() < .35 else other) for _ in range(28))
            kb[f"X-{i}"] = {"title": " ".join(rng.sample(other, 3)), "topic": "Digər", "text": body}
        index, rows, times = retrieval.Index(kb), sets()["adi suallar"], []
        def timed(text):
            started = time.perf_counter()
            result = index.rank(text)
            times.append(time.perf_counter() - started)
            return result
        with patch.object(retrieval, "rank", timed):
            hit = len(rows) - len(missed(rows))
        print(f"\n3 161 bölmə: {hit}/{len(rows)} tapıldı, median {sorted(times)[len(times)//2]*1000:.0f} ms, ən çox {max(times)*1000:.0f} ms")
        self.assertGreaterEqual(hit / len(rows), .9)
        self.assertLess(sorted(times)[len(times) // 2], .3)


class Route(unittest.TestCase):
    def test_model_sees_sections_not_the_base(self):
        c = Talk()
        c.turn(reading("answer", reply="Asan İmza ilə bağlı sənədlər lazımdır.", ids=["ID-03"]), "asan imza nece alinir")
        shown = context(c)["bolmeler"]
        self.assertTrue(any(x.startswith("[ID-0") for x in shown))
        self.assertLessEqual(len(shown), retrieval.TOP + 5)
        self.assertEqual(c.trace["sections"][0] in KB, True)
        self.assertEqual((c.trace["always"], c.trace["total"]), (len(retrieval.HOT), len(KB)))  # the page shows both parts
        self.assertFalse(set(c.trace["sections"]) & set(retrieval.HOT))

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

    @patch.object(retrieval, "TOP", 5)  # so that the first search misses
    def test_rejected_reply_gets_a_wider_search(self):
        c = Talk()
        self.assertNotIn("NET-28", retrieval.select("как проверить остаток трафика", (), ACCOUNTS["split"]))
        answer = reading("answer", reply="Остаток можно проверить кодом *100#.", ids=["NET-28"])
        text = c.turn([answer, answer], "как проверить остаток трафика")
        self.assertIn("*100#", text)
        self.assertEqual((len(c.seen), c.result["source_ids"]), (2, ["NET-28"]))
        c = Talk()  # a code that exists nowhere still never reaches the subscriber
        wrong = reading("answer", reply="Kod *987#.", ids=["NET-28"])
        self.assertNotIn("*987#", c.turn([wrong, wrong], "как проверить остаток трафика"))

    def test_no_time_for_the_second_search(self):
        c = Talk()
        text = c.turn([reading("answer", search="Kinon və Kinon Plus idman kanalı"), model.Unavailable("time")], "futbol yayimi ucun abune")
        self.assertIn("Operator", text)
        self.assertEqual(c.trace["engine"], "llm")
        c = Talk()  # an offer that was understood is not lost either
        self.assertIn("Təsdiq edirsiniz?", c.turn([reading("offer", "NET-01", search="başqa mövzu"), model.Unavailable("time")]))

    def test_search_cannot_touch_a_purchase(self):
        c = Talk()
        c.turn(OFFER)
        c.turn(reading("confirm", "NET-01", "clear", search="başqa mövzu"), "bəli")
        self.assertEqual((c.buys, len(c.seen)), (1, 2))

    def test_unseen_evidence_is_rejected(self):
        c = Talk()
        unseen = next(k for k in ("KIN-06", "ID-02") if k not in retrieval.select("3 gb paket", (), ACCOUNTS["split"]))
        c.turn(reading("answer", reply="Paketlər var.", ids=[unseen, "NET-01"]), "3 gb paket")
        self.assertEqual(c.result["source_ids"], ["NET-01"])
        # A price that exists only in a section the model was not shown is not evidence either.
        read = " ".join(KB[k]["text"] for k in retrieval.shown(retrieval.select("3 gb paket", [["3 gb paket", ""]], ACCOUNTS["split"])))
        price = next(p for p in ("10,99 AZN", "2,50 AZN") if p in KB["KIN-06"]["text"] + KB["ID-02"]["text"] and p not in read)
        text = c.turn(reading("answer", reply=f"Bu xidmət {price}-dir.", ids=["NET-01"]), "3 gb paket")
        self.assertIn("Operator", text)

    def test_cited_sections_stay_for_the_next_turn(self):
        c = Talk()
        c.turn(reading("answer", reply="Müqavilə lazımdır.", ids=["FIB-03"]), "ev interneti ucun hansi senedler lazimdi")
        c.turn(reading("answer", reply="Bəli."), "bes basqa ne")
        self.assertTrue(context(c)["bolmeler"][0].startswith("[FIB-03]"))
        json.dumps(c.state)

    def test_rules_and_products_are_always_there(self):
        for k in retrieval.HOT:
            self.assertIn(f"[{k}]", model.SYSTEM[0]["text"])
        self.assertNotIn("[FIB-01]", model.SYSTEM[0]["text"])


try:
    import numpy
    import sqlite_vec
    import vectors
except ImportError:
    vectors = None


class FakeEmbedder:
    """Counts of letters instead of a model: enough to check the database itself."""
    def __init__(self):
        self.seen = []

    def vectors(self, texts):
        self.seen += texts
        rows = numpy.array([[t.removeprefix("passage: ").count(chr(97 + i % 26)) + .01 for i in range(384)] for t in texts], dtype=numpy.float32)
        return rows / numpy.linalg.norm(rows, axis=1, keepdims=True)

    def query(self, text):
        return self.vectors([text])[0].tobytes()


@unittest.skipUnless(vectors, "pip install -r requirements-embed.txt")
class VectorDatabase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "v.sqlite3")

    def make(self, passages):
        db = vectors.VectorDB(passages, FakeEmbedder(), self.path)
        self.addCleanup(db.db.close)
        return db

    def test_only_changed_sections_are_embedded_again(self):
        self.assertEqual(self.make({"A": "aaa", "B": "bbb", "C": "ccc"}).changed, (3, 0))
        self.assertEqual(self.make({"A": "aaa", "B": "bbb", "C": "ccc"}).changed, (0, 0))
        db = self.make({"A": "aaa", "B": "zzz", "D": "ddd"})
        self.assertEqual(db.changed, (2, 2))
        self.assertEqual(sorted(db.embedder.seen), ["passage: ddd", "passage: zzz"])
        self.assertEqual(set(db.scores("z")), {"A", "B", "D"})
        self.assertEqual(max(db.scores("zz"), key=db.scores("zz").get), "B")

    def test_damaged_file_does_not_stop_the_search(self):
        Path(self.path).write_bytes(b"not a database" * 500)
        self.assertEqual(max((s := self.make({"A": "aaa", "B": "bbb"}).scores("a")), key=s.get), "A")

    def test_many_threads(self):
        db = self.make({chr(97 + i): chr(97 + i) * 5 for i in range(26)})
        with ThreadPoolExecutor(8) as pool:
            best = list(pool.map(lambda c: max((s := db.scores(c)), key=s.get), "abcdefgh" * 10))
        self.assertEqual("".join(best), "abcdefgh" * 10)

    def test_real_index_matches_the_base(self):
        if retrieval.kind() != "hybrid":
            self.skipTest("python get_embedder.py")
        db = retrieval.vectors()
        self.assertEqual({i for i, in db.db.execute("select id from sections")}, set(KB))
        near = list(db.scores("nömrəmi elektron karta keçirmək istəyirəm"))[:5]  # the word "eSIM" is not said
        self.assertGreaterEqual(sum(k.startswith("ESIM") for k in near), 2)

    def test_search_without_vectors(self):
        with patch.object(retrieval, "_vectors", False):
            self.assertEqual(retrieval.kind(), "words")
            self.assertIn("KIN-01", retrieval.select("Kinon neçəyədir?"))


if __name__ == "__main__":
    unittest.main()
