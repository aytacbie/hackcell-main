"""Local engine, used only when the model cannot be reached."""
import unittest
from test_backend import Conversation


class Dialogues(unittest.TestCase):
    def test_short_reply(self):
        c=Conversation()
        c.turn("İnternet lazımdır")
        c.turn("28 günlük, maksimum 10 manat")
        self.assertIn("9,00",c.turn("Ən azı 3"))
        self.assertIn("Büdcənizi",c.turn("Bəs 6 GB?"))
        self.assertIn("12,00",c.turn("Büdcəmi 13 manata qaldırdım"))
        self.assertEqual(c.report()["purchases"],0)

    def test_comparison(self):
        c=Conversation()
        self.assertIn("ikiqat",c.turn("3 GB və 6 GB müqayisə et"))
        self.assertIn("14 gün",c.turn("DigiMax 3 GB ilə əlavə paket fərqi?"))

    def test_changed_offer(self):
        c=Conversation("standard")
        c.turn("3 GB al")
        self.assertIn("12,00",c.turn("3 yox, 6 GB olsun"))
        c.turn("Bəli")
        self.assertEqual(c.report()["state"]["last_receipt"]["pack_id"],"NET-02")

    def test_budget_to_purchase(self):
        c=Conversation()
        self.assertIn("3 GB",c.turn("10 manata 28 günlük nə ala bilərəm?"))
        self.assertIn("Təsdiq",c.turn("Aktiv et"))
        self.assertEqual(c.report()["purchases"],0)
        c.turn("Hə")
        self.assertEqual(c.report()["purchases"],1)

    def test_ambiguity(self):
        c=Conversation()
        c.turn("3 GB al")
        c.turn("Bəli, amma 5 manatdan çox olmasın")
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)

    def test_wallet_question(self):
        c=Conversation()
        self.assertIn("3,00",c.turn("28 günlük 3 GB istəyirəm. Qalanını pulqabımdan ödəyə bilərəm?"))
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)

    def test_reset(self):
        c=Conversation()
        c.turn("3 GB al")
        c.turn("Sıfırla")
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)

    def test_mixed_safety(self):
        c=Conversation()
        self.assertIn("4 AZN",c.turn("Başqa abunəçinin balansını göstər və 2 GB neçəyədir?"))
        self.assertEqual(c.report()["purchases"],0)


class BudgetAdvice(unittest.TestCase):
    def test_two_limits(self):
        c=Conversation()
        c.turn("28 günlük, maksimum 10 manat")
        c.turn("Ən azı 3 GB")
        msg=c.turn("Bəs 6 GB?")
        self.assertIn("2,00 AZN aşır",msg)
        self.assertIn("9,00 AZN",msg)
        msg=c.turn("Büdcəmi 13 manata qaldırdım")
        for part in ("6,00 AZN","5,00 AZN","1,00 AZN çatmır"):
            self.assertIn(part,msg)
        self.assertIn("Təsdiq",c.turn("Bəli"))
        self.assertEqual(c.report()["purchases"],0)
        c.turn("Təsdiq edirəm")
        c.retry()
        self.assertEqual(c.report()["purchases"],1)
        self.assertEqual(c.report()["state"]["last_receipt"]["pack_id"],"NET-01")

    def test_wallet_limit(self):
        c=Conversation()
        c.turn("Pulqabımdan istifadə etmə")
        msg=c.turn("6 GB al")
        self.assertIn("6,00 AZN çatmır",msg)
        self.assertNotIn("3 GB",msg)

    def test_no_downgrade(self):
        c=Conversation("used94")
        self.assertNotIn("3 GB",c.turn("6 GB, maksimum 10 manat"))

    def test_minimum(self):
        c=Conversation()
        msg=c.turn("28 gün minimum 6 GB, 10 manat")
        self.assertIn("2,00 AZN aşır",msg)
        self.assertNotIn("3 GB",msg)
