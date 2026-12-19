"""Decision layer with a scripted model: whatever the model claims, money moves only under the rules."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import brain
import charges
import model
from knowledge import KB
from model import Charge, Conditions, Reading
from payment import PACKS
from service import Store


def reading(action, pack="none", consent="none", reply="", ids=(), new=False, question=False, keep=False, charge=(None, "unknown"), search="", **cond):
    base = dict(gb=None, min_gb=None, days=None, budget_qepik=None, budget_removed=False, wallet_allowed=None)
    return Reading(action=action, pack_id=pack, consent=consent, new_condition=new, asks_question=question, keep_offer=keep,
                   conditions=Conditions(**{**base, **cond}), charge=Charge(amount_qepik=charge[0], period=charge[1]),
                   search=search, reply=reply, source_ids=list(ids))


OFFER = reading("offer", "NET-01")
YES = reading("confirm", "NET-01", "clear")


class Talk:
    """The organizer's own simulator, in process."""
    def __init__(self, fixture="split"):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.store = Store(Path(self.tmp.name) / "sim.sqlite3")
        self.sid, self.state, self.seen, self.lose = self.store.start("t", fixture), {}, [], 0

    def turn(self, scripted, message="mesaj"):
        t = self.store.turn(self.sid, message)
        token = t["account_token"]

        def call(path, data=None):
            if path == "/activate":
                result = self.store.activate(token, data)
                return (0, {}) if self.lose else result
            return (0, {}) if self.lose else self.store.account(token)

        script = scripted if isinstance(scripted, list) else [scripted]

        def read(*args):
            self.seen.append(args)
            item = script.pop(0) if len(script) > 1 else script[0]
            if isinstance(item, Exception):
                raise item
            return item
        with patch.object(model, "read", read):
            self.result, self.trace = brain.handle(message, t["request_id"], self.state, self.store.account(token)[1], call, lambda: None)
        return self.result["reply"]

    @property
    def buys(self):
        return self.store.inspect(self.sid)["purchases"]

    @property
    def balance(self):
        a = self.store.inspect(self.sid)["state"]
        return a["mobile_q"], a["wallet_q"]


class Consent(unittest.TestCase):
    def test_purchase(self):
        c = Talk()
        text = c.turn(OFFER)
        for part in ("3 GB", "28 gün", "9,00 AZN", "Avtomatik yenilənir", "6,00 AZN", "3,00 AZN", "Təsdiq edirsiniz?"):
            self.assertIn(part, text)
        self.assertEqual(c.buys, 0)
        text = c.turn(YES)
        self.assertEqual((c.buys, c.balance), (1, (0, 200)))
        self.assertIn("aktivləşdirildi", text)
        self.assertIn("yeni ödəniş edilmədi", c.turn(YES))
        self.assertEqual(c.buys, 1)

    def test_no_offer_no_charge(self):
        for r in (YES, OFFER, reading("check", "NET-01", "clear"), reading("answer", "NET-01", "clear", "aktivdir")):
            c = Talk()
            c.turn(r)
            self.assertEqual(c.buys, 0)

    def test_consent_that_does_not_count(self):
        cases = [reading("confirm", "NET-01", "unclear"), reading("confirm", "NET-01", "none"),
                 reading("confirm", "NET-01", "clear", new=True), reading("confirm", "NET-01", "clear", question=True),
                 reading("confirm", "NET-02", "clear"), reading("confirm", "NET-01", "clear", wallet_allowed=False)]
        for r in cases:
            with self.subTest(r=r):
                c = Talk()
                c.turn(OFFER)
                c.turn(r)
                self.assertEqual((c.buys, c.balance), (0, (600, 500)))

    def test_wallet_refusal_voids(self):
        for r in (reading("cancel", wallet_allowed=False), reading("offer", "NET-01", wallet_allowed=False),
                  reading("answer", reply="Yaxşı, toxunmuram.", wallet_allowed=False)):
            with self.subTest(a=r.action):
                c = Talk()
                c.turn(OFFER)
                text = c.turn(r)
                self.assertIn("3,00 AZN çatmır", text)
                self.assertIn("ləğv edildi", text)
                self.assertNotIn("toxunmuram", text)
                self.assertIn("təklif yoxdur", c.turn(reading("confirm", "none", "clear")))
                c.turn(OFFER)
                c.turn(YES)
                self.assertEqual(c.buys, 0)
        c.turn(reading("offer", "NET-01", wallet_allowed=True))
        c.turn(YES)
        self.assertEqual(c.buys, 1)

    def test_cancel_and_change(self):
        c = Talk("standard")
        c.turn(OFFER)
        c.turn(reading("cancel"))
        c.turn(YES)
        self.assertEqual(c.buys, 0)
        c.turn(OFFER)
        self.assertIn("12,00 AZN", c.turn(reading("offer", "NET-02", new=True)))
        c.turn(reading("confirm", "NET-02", "clear"))
        self.assertEqual(c.balance, (300, 0))

    def test_side_question_keeps_full_offer(self):
        c = Talk()
        c.turn(OFFER)
        text = c.turn(reading("answer", reply="Bəli, hər 28 gündən bir yenilənir.", ids=["NET-01"], question=True, keep=True))
        for part in ("yenilənir", "9,00 AZN", "6,00 AZN", "3,00 AZN", "Təsdiq edirsiniz?"):
            self.assertIn(part, text)
        c.turn(YES)
        self.assertEqual(c.buys, 1)

    def test_other_topic_voids(self):
        c = Talk()
        c.turn(OFFER)
        c.turn(reading("answer", reply="Bu mövzuda kömək edə bilmirəm."))
        c.turn(YES)
        self.assertEqual(c.buys, 0)


class Rules(unittest.TestCase):
    def test_limits(self):
        for fixture, pack, words, buys in [
                ("used94", "NET-01", "95%", 0), ("used95", "NET-01", "95%", 1), ("blocked", "NET-01", "bağlıdır", 0),
                ("low", "NET-09", "0,01 AZN çatmır", 0), ("exact", "NET-09", "4,00 AZN", 1), ("wallet", "NET-02", "12,00 AZN", 1),
                ("split", "NET-02", "1,00 AZN çatmır", 0), ("weekly", "NET-01", "sonuncu", 1)]:
            with self.subTest(fixture=fixture):
                c = Talk(fixture)
                self.assertIn(words, c.turn(reading("offer", pack)))
                c.turn(reading("confirm", pack, "clear"))
                self.assertEqual(c.buys, buys)

    def test_budget(self):
        c = Talk("standard")
        text = c.turn(reading("offer", "NET-02", budget_qepik=1000))
        self.assertIn("2,00 AZN aşır", text)
        self.assertIn("3 GB", text)
        self.assertIn("Təsdiq", c.turn(reading("confirm", "none", "clear")))  # accepts the alternative, not a payment
        self.assertEqual(c.buys, 0)
        c.turn(YES)
        self.assertEqual(c.balance, (600, 0))

    def test_check_then_offer(self):
        c = Talk()
        self.assertIn("ödəniş edilməyib", c.turn(reading("check", "NET-01")))
        self.assertIn("Təsdiq edirsiniz?", c.turn(reading("confirm", "none", "clear")))
        self.assertEqual(c.buys, 0)

    def test_failures(self):
        c = Talk("lost_once")
        c.turn(OFFER)
        self.assertIn("aktivləşdirildi", c.turn(YES))
        self.assertEqual((c.buys, c.balance), (1, (0, 200)))
        c = Talk("reject_once")
        c.turn(OFFER)
        self.assertIn("rədd", c.turn(YES))
        c.turn(YES)
        self.assertEqual(c.buys, 0)
        c.turn(OFFER)
        c.turn(YES)
        self.assertEqual(c.buys, 1)

    def test_unknown_outcome(self):
        for fixture, words, buys in (("split", "aktivləşdirildi", 1), ("reject_once", "baş tutmayıb", 0)):
            with self.subTest(fixture=fixture):
                c = Talk(fixture)
                c.turn(OFFER)
                c.lose = 1
                self.assertIn("təsdiqləyə bilmirəm", c.turn(YES))
                c.lose = 0
                self.assertIn(words, c.turn(YES))
                self.assertEqual(c.buys, buys)
                self.assertNotIn("uncertain", c.state)


class Answers(unittest.TestCase):
    def test_evidence(self):
        c = Talk()
        c.turn(reading("answer", reply="*100*3# yığın. [NET-01]", ids=["XYZ-1", "GEN-01", "GEN-01"]))
        self.assertEqual(c.result, {"reply": "*100*3# yığın.", "source_ids": ["GEN-01", "NET-01"]})

    def test_invented_facts_are_not_sent(self):
        bad = reading("answer", reply="Türkiyədə 1 MB 0,37 AZN-dir.", ids=["ROAM-06"])
        good = reading("answer", reply="Qiymət bazada yoxdur.", ids=["ROAM-06"])
        c = Talk()
        self.assertEqual(c.turn([bad, good]), "Qiymət bazada yoxdur.")
        self.assertNotIn("0,37", c.turn([bad, bad]))
        self.assertNotIn("*999*7#", c.turn([reading("answer", reply="*999*7# yığın.")] * 2))

    def test_honest_arithmetic_passes(self):
        c = Talk()
        for text in ("6 GB 12 AZN-dir, fərq 3 AZN-dir.", "Dörd həftə üçün 16 AZN edir.", "Cəmi 11 AZN var.", "Büdcənizdən 1 AZN qalır, 10 manatdan."):
            self.assertEqual(c.turn(reading("answer", reply=text, ids=["NET-01", "NET-02", "NET-09"]), "10 manatım var"), text)

    def test_secrets_stay_home(self):
        c = Talk()
        c.turn(reading("answer", reply="Kart nömrəsi yazmayın."), "kartım 4169 7388 1234 5678")
        self.assertNotIn("7388", str(c.seen) + str(c.state))
        self.assertNotIn(c.store.inspect(c.sid)["state"]["account_id"], str(c.seen))

    def test_model_down(self):
        c = Talk()
        self.assertIn("Təsdiq", c.turn(model.Unavailable("offline"), "28 günlük 3 GB əlavə internet al."))
        self.assertEqual(c.trace["engine"], "offline")
        c.turn(YES)  # the model is back and continues the same offer
        self.assertEqual(c.buys, 1)
        c = Talk()
        c.turn(OFFER)
        c.turn(model.Unavailable("offline"), "Bəli")
        self.assertEqual(c.buys, 1)
        c = Talk()
        c.turn(OFFER)
        c.turn(model.Refused(), "x")
        c.turn(YES)
        self.assertEqual(c.buys, 0)


class Detective(unittest.TestCase):
    def test_prices_match_base(self):
        for name, price, period, stop, sources, owner in charges.SERVICES:
            with self.subTest(name=name, period=period):
                text = " ".join(KB[i]["title"] + " " + KB[i]["text"] for i in sources)
                shown = f"{price/100:.2f}".replace(".", ",")
                self.assertTrue(shown in text or f" {price//100} AZN" in text)
                self.assertIn(name.split(" günlük")[0].split(" + ")[0], text)
                for word in stop.replace("“", "|").replace("”", "|").split("|")[1:2] or [stop.split()[0]]:
                    self.assertIn(word.casefold(), text.casefold())
                self.assertIn(stop[:4] if stop[0] != "*" else stop.split()[0], text)

    def test_results(self):
        a = {"tariff": "DM-05"}
        r = charges.explain(35, "daily", a)
        self.assertIn("4027", r["reply"])
        self.assertIn("10,50 AZN", r["reply"])
        self.assertEqual(r["source_ids"], ["VAS-03", "VAS-04", "VAS-02"])
        self.assertTrue(all(sum(s[1] for s in combo) == 60 for combo in charges.candidates(60, "daily")))
        self.assertIn("təxmin etməyəcəyəm", charges.explain(37, "daily", a)["reply"])
        self.assertNotIn("DigiMax", charges.explain(100, "daily", a)["reply"])
        self.assertIn("DigiMax Günlük", charges.explain(100, "daily", {"tariff": "DM-01"})["reply"])
        started = time.monotonic()
        charges.explain(1, "unknown", a)
        self.assertLess(time.monotonic() - started, .5)

    def test_card(self):
        a = {"tariff": "DM-05"}
        k = charges.card(35, "daily", a)
        self.assertEqual((k["month_q"], k["year_q"], len(k["options"]), k["all"]["to"]), (1050, 12775, 2, "4027"))
        self.assertIn("127,75 AZN", charges.explain(35, "daily", a)["reply"])
        self.assertEqual(charges.card(399, "monthly", a)["year_q"], 4788)
        self.assertIsNone(charges.card(37, "daily", a))
        self.assertIsNone(charges.card(None, "unknown", a))
        for name, price, period, stop, *_ in charges.SERVICES:  # what the page offers to copy is literally in the rule
            h = charges.how(stop)
            self.assertTrue(h["copy"] and h["copy"] in stop and (h["to"] is None or h["to"] in stop), name)
        for owner, (_, stop, _src) in charges.STOP_ALL.items():
            self.assertEqual(charges.how(stop)["copy"], "STOP", owner)

    def test_sender_settles_it(self):
        said = reading("answer", reply="Bu, Balans Oyunu xidmətinə uyğundur, 4000-ə “stop mentiq” göndərin.", ids=["VAS-04"])
        c = Talk()
        c.turn(reading("charge", charge=(35, "daily")))
        self.assertEqual(len(c.trace["card"]["options"]), 2)
        c.turn(said)
        self.assertEqual([o[0]["name"] for o in c.trace["card"]["options"]], ["Balans Oyunu"])
        c.turn(reading("answer", reply="Balansınız 6,00 AZN-dir."))
        self.assertNotIn("card", c.trace)
        c = Talk()
        c.turn(said)  # no charge was discussed
        self.assertNotIn("card", c.trace)
        down = model.Unavailable("offline")
        c.turn(down, "Hər gün balansımdan 35 qəpik çıxılır")
        text = c.turn(down, "4000 nömrəsindən sms gəlir")
        self.assertIn("stop mentiq", text)
        self.assertNotIn("stop oyun", text)
        self.assertEqual(c.buys, 0)

    def test_without_model(self):
        for text, expected in [("Balansımdan hər gün 35 qəpik gedir", (35, "daily")), ("hər ay 3,99 AZN çıxılır", (399, "monthly")),
                               ("28 günlük 3 GB internet al", None), ("Aylıq 9 manatlıq paket al", None), ("Alış üçün 1 qəpik çatmır", None)]:
            self.assertEqual(charges.spot(text), expected, text)
        c = Talk()
        c.turn(OFFER)
        self.assertIn("4027", c.turn(model.Unavailable("offline"), "Balansımdan hər gün 35 qəpik gedir"))
        c.turn(model.Unavailable("offline"), "Bəli")
        self.assertEqual(c.buys, 0)

    def test_in_dialogue(self):
        c = Talk()
        self.assertIn("ehtimal", c.turn(reading("charge", charge=(35, "daily"))))
        self.assertEqual(c.buys, 0)


if __name__ == "__main__":
    unittest.main()
