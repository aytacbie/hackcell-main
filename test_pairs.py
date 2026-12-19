import json, unittest
from types import SimpleNamespace as N
import brain
from knowledge import KB
from pairs import mismatch
ACC = {**json.load(open("accounts.json", encoding="utf-8"))["standard"], "version": 1, "last_receipt": None}
PACK = {2: (4, 7), 3: (9, 28), 6: (12, 28), 12: (19, 28), 30: (29, 28), 56: (39, 28)}
GOOD = ["3 GB yerinə 12 AZN-ə 6 GB ala bilərsiniz.", "6 GB paketi 18 AZN-lik tarifinizə əlavə olunur.", "3 GB paketini iki dəfə alsanız, 18 AZN ödəyərsiniz.",
        "1 GB təxminən 2 AZN-ə başa gəlir, 3 GB paketində isə 1 GB 3 AZN-dir.", "3 GB üçün mobil balansınızda 4 AZN var.", "6 GB üçün 8 AZN çatmır.",
        "3 GB paketi 12 AZN büdcənizə sığır.", "6 GB 12 AZN-dir, 3 GB isə 9 AZN-dir.", "DigiMax 3 GB 14 gün üçün 8 AZN-dir, əlavə 3 GB isə 28 gün üçün 9 AZN.",
        "2 GB paketi 7 gün üçün 4 AZN-dir.", "DigiMax 10 GB 28 gün üçün 18 AZN-dir, DigiMax 5 GB isə 12 AZN."]
class Pairs(unittest.TestCase):
    def check(self, text): return brain.verified(N(reply=text, source_ids=["NET-01"]), ACC, {}, "3 GB neçəyədir?", [])[1]
    def test_reported_case(self):
        self.assertIsNone(self.check("3 GB əlavə internet paketi 9 AZN-dir və 28 gün qüvvədədir."))
        for bad in ("3 GB əlavə internet paketi 12 AZN-dir və 28 gün qüvvədədir.", "3 GB paketi 9 AZN-dir və 7 gün qüvvədədir.", "3 GB 12 AZN, 6 GB isə 9 AZN-dir."):
            self.assertIsNotNone(self.check(bad), bad)
    def test_swapped_prices(self):
        missed = [(a, b) for a in PACK for b in PACK if a != b and not mismatch(f"{a} GB əlavə internet paketi {PACK[b][0]} AZN-dir.")]
        self.assertLessEqual(len(missed), 1, missed)
    def test_true_statements_pass(self):
        for text in GOOD + [v["text"] for v in KB.values()]:
            self.assertIsNone(mismatch(text), text)
if __name__ == "__main__": unittest.main()
