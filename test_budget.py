"""Budget planner: prices come from the base, limits are respected."""
import unittest
from budget import EXTRAS, TARIFFS, build, plan
from knowledge import KB


def ids(p):
    return [x["id"] for x in p["parts"]] if p else None


class Budget(unittest.TestCase):
    def test_rows_match_base(self):
        for key, row in {**TARIFFS, **EXTRAS}.items():
            text = KB[key]["text"].replace("\u00a0", " ")
            mb, days, price, code = row[0], row[-3], row[-2], row[-1]
            self.assertIn(f"{price // 100} AZN", text)
            self.assertIn(code, text)
            self.assertIn(f"{mb // 1000} GB" if mb >= 1000 else f"{mb} MB", text)
            self.assertIn("Günlük haqq" if days == 1 else f"{days} gün", text)
            if key in TARIFFS:
                self.assertIn(f"{row[1]} ölkədaxili dəqiqə" if row[1] < 1000 else f"{row[1] // 1000} {row[1] % 1000:03d} ölkədaxili", text)

    def test_example(self):
        r = plan(2500, 10, 200, "DM-04")
        self.assertEqual(ids(r["cheapest"]), ["DM-05"])
        self.assertEqual((r["cheapest"]["cost_q"], r["cheapest"]["month_q"], r["cheapest"]["year_q"]), (1800, 1950, 23400))
        self.assertIsNone(r["keep"])  # 5 + 6 GB is 24 AZN per 28 days, 26 AZN a month
        self.assertEqual(r["keep_needs_q"], 2600)

    def test_lower_budget_changes_the_answer(self):
        r = plan(1500, 10, 200, "DM-05")
        self.assertFalse(r["fits"])
        self.assertEqual((r["needs_q"], ids(r["closest"])), (1950, ["DM-04"]))

    def test_larger_budget(self):
        r = plan(4000, 10, 200, "DM-05")
        self.assertEqual((ids(r["cheapest"]), ids(r["keep"]), ids(r["largest"])), (["DM-05"], ["DM-05"], ["DM-06"]))
        self.assertGreater(r["largest"]["gb"], r["cheapest"]["gb"])

    def test_keep_tariff_adds_a_pack(self):
        r = plan(3500, 15, 200, "DM-05")
        self.assertEqual(ids(r["keep"]), ["DM-05", "NET-02"])
        self.assertNotIn("TAR-02", r["keep"]["source_ids"])

    def test_every_answer_obeys_the_limits(self):
        for budget in range(300, 13000, 700):
            for gb in (0, 1, 5, 10, 25, 60, 150):
                for minutes in (0, 200, 700, 4000):
                    r = plan(budget, gb, minutes, "DM-05")
                    for name in ("cheapest", "largest", "keep"):
                        p = r[name]
                        if p:
                            self.assertTrue(p["month_q"] <= budget and p["gb"] >= gb and p["minutes"] >= minutes)
                    if r["keep"]:
                        self.assertLessEqual(r["cheapest"]["cost_q"], r["keep"]["cost_q"])
                    self.assertEqual(r["fits"], bool(r["needs_q"] and r["needs_q"] <= budget))

    def test_unknown_tariff_and_saving(self):
        self.assertIsNone(plan(2500, 5, 200, "OLD-02")["keep"])
        self.assertEqual(plan(3500, 5, 200, "DM-06")["saving_year_q"], (3000 - 1200) * 13)
        self.assertTrue(build("DM-02", None, None)["short_period"])


if __name__ == "__main__":
    unittest.main()
