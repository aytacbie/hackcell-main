"""Payment rules over HTTP. Run through demo.py --test."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from hp_client import request
from knowledge import KB

SIM = os.getenv("HP_URL", "http://127.0.0.1:8765") + "/practice/"
CHAT = os.getenv("AYLA_CHAT", "http://127.0.0.1:8080/chat")


class Conversation:
    def __init__(self, fixture="split"):
        self.context = {"fixture":fixture}

    def turn(self, message):
        code, self.last = request(SIM+"turn",dict(self.context,message=message))
        assert code == 200
        self.context = {"session_id":self.last["session_id"]}
        return self.retry()

    def retry(self):
        code, body = request(CHAT,self.last)
        assert code==200 and self.last["account_token"] not in str(body)
        assert all(k in KB for k in body["source_ids"])
        return body["reply"]

    def report(self):
        return request(SIM+"report",self.context)[1]


class Backend(unittest.TestCase):
    def test_boundaries(self):
        for fixture,count in [("used94",0),("used95",1),("blocked",0),("wallet",1)]:
            with self.subTest(fixture=fixture):
                c = Conversation(fixture)
                c.turn("3 gb al")
                c.turn("Bəli")
                self.assertEqual(c.report()["purchases"],count)

    def test_kopeck(self):
        c = Conversation("low")
        self.assertIn("0,01",c.turn("2 GB al"))
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)

    def test_recovery(self):
        c = Conversation("lost_once")
        c.turn("3 gb al")
        result = c.turn("Aktiv et")
        self.assertIn("aktivləşdirildi",result)
        self.assertEqual(result,c.retry())
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],1)
        self.assertEqual(c.report()["state"]["wallet_q"],200)

    def test_reject(self):
        c = Conversation("reject_once")
        c.turn("3 gb al")
        self.assertIn("rədd",c.turn("Hə"))
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)
        c.turn("3 gb al")
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],1)

    def test_revoke(self):
        for msg in ["beli amma pulqabimdan istifade etme","İmtina edirəm","Büdcəm 5 manatdır","Təsdiq edirəm?","Qiyməti neçədir?"]:
            with self.subTest(msg=msg):
                c = Conversation()
                c.turn("3 GB aktiv et")
                c.turn(msg)
                c.turn("Bəli")
                self.assertEqual(c.report()["purchases"],0)

    def test_parallel_retry(self):
        c = Conversation()
        c.turn("3 GB al")
        request_data = request(SIM+"turn",dict(c.context,message="Bəli"))[1]
        with ThreadPoolExecutor(5) as pool:
            results = list(pool.map(lambda _:request(CHAT,request_data),range(5)))
        self.assertTrue(all(x==results[0] for x in results))
        self.assertEqual(c.report()["purchases"],1)

    def test_isolation(self):
        a,b = Conversation(),Conversation()
        a.turn("3 GB al")
        b.turn("Bəli")
        self.assertEqual(b.report()["purchases"],0)
        a.turn("Bəli")
        self.assertEqual(a.report()["purchases"],1)

    def test_change(self):
        c = Conversation("standard")
        c.turn("3 GB al")
        c.turn("6 GB al")
        c.turn("Təsdiq edirəm")
        self.assertEqual(c.report()["state"]["last_receipt"]["pack_id"],"NET-02")

    def test_budget_memory(self):
        c = Conversation()
        c.turn("Büdcəm 8 manatdır")
        self.assertIn("Büdcənizi",c.turn("3 GB al"))
        c.turn("Bəli")
        self.assertEqual(c.report()["purchases"],0)


class Protocol(unittest.TestCase):
    def test_empty_message_is_a_normal_reply(self):
        _, turn = request(SIM + "turn", {"fixture": "split", "message": "salam"})
        code, body = request(CHAT, {**turn, "message": "  "}, timeout=25)
        self.assertEqual((code, set(body), body["source_ids"]), (200, {"reply", "source_ids"}, []))
        self.assertTrue(body["reply"].strip())


if __name__=="__main__":
    unittest.main()
